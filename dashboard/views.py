import base64
import io
import json
import os
import re
import tempfile
import traceback
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote

import geopandas as gpd
import numpy as np
import rasterio
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils.datastructures import MultiValueDictKeyError
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from PIL import Image
from rasterio.enums import Resampling
from rasterio.warp import reproject, transform_bounds

from flood_dashboard.sentinel_downloader import fetch_and_extract
from .utils.file_tree import (
    BASE_DIR,
    DOWNLOADS_DIR,
    SAMPLE_DATA_DIR,
    get_layer_tree,
    get_raster_files,
    resolve_data_path,
)

MAX_PREVIEW_DIM = 1400


def _apply_colormap(norm_arr: np.ndarray, valid_mask: np.ndarray, cmap: str = "gray") -> Image.Image:
    """Convert normalized [0, 1] array + validity mask into an RGBA PIL Image."""
    h, w = norm_arr.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)

    if cmap == "water":
        # Water/Flood ramp: brown/dry -> light cyan -> deep flood blue
        r = np.interp(norm_arr, [0.0, 0.45, 0.65, 1.0], [190, 235, 70, 12])
        g = np.interp(norm_arr, [0.0, 0.45, 0.65, 1.0], [160, 235, 180, 75])
        b = np.interp(norm_arr, [0.0, 0.45, 0.65, 1.0], [120, 210, 245, 220])
    elif cmap == "ndvi":
        # Vegetation ramp: barren/water red-tan -> yellow -> lush green
        r = np.interp(norm_arr, [0.0, 0.45, 0.7, 1.0], [175, 235, 120, 20])
        g = np.interp(norm_arr, [0.0, 0.45, 0.7, 1.0], [75, 215, 200, 140])
        b = np.interp(norm_arr, [0.0, 0.45, 0.7, 1.0], [60, 110, 70, 40])
    elif cmap == "flood":
        # Flood intensity ramp: transparent dry -> bright cyan -> deep navy
        r = np.interp(norm_arr, [0.0, 0.5, 1.0], [220, 30, 8])
        g = np.interp(norm_arr, [0.0, 0.5, 1.0], [230, 160, 65])
        b = np.interp(norm_arr, [0.0, 0.5, 1.0], [210, 250, 210])
    else:
        val = norm_arr * 255.0
        r = g = b = val

    rgba[..., 0] = np.clip(r, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(g, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(b, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.where(valid_mask, 225, 0).astype(np.uint8)
    return Image.fromarray(rgba, mode="RGBA")


def _read_raster_preview(raster_path: Path, cmap: str = "auto"):
    """Open a GeoTIFF safely, downsample if huge, reproject bounds to EPSG:4326, and render PNG."""
    with rasterio.open(raster_path) as src:
        if src.count < 1:
            raise ValueError("Raster has no bands.")

        if src.crs and src.crs.to_string() != "EPSG:4326":
            bounds = transform_bounds(src.crs, "EPSG:4326", *src.bounds)
        else:
            bounds = src.bounds

        scale = min(1.0, MAX_PREVIEW_DIM / max(src.width, src.height, 1))
        out_h = max(1, int(src.height * scale))
        out_w = max(1, int(src.width * scale))

        raw = src.read(1, out_shape=(out_h, out_w), resampling=Resampling.bilinear).astype(np.float32)

        valid_mask = np.isfinite(raw)
        if src.nodata is not None and not np.isnan(src.nodata):
            valid_mask &= (raw != src.nodata)

        if not valid_mask.any():
            raise ValueError("Raster contains only NoData/NaN values.")

        valid_vals = raw[valid_mask]
        vmin = float(np.percentile(valid_vals, 2))
        vmax = float(np.percentile(valid_vals, 98))
        if vmax <= vmin:
            vmin = float(valid_vals.min())
            vmax = float(valid_vals.max())

        if vmax > vmin:
            norm = np.clip((raw - vmin) / (vmax - vmin), 0.0, 1.0)
        else:
            norm = np.zeros_like(raw, dtype=np.float32)
        norm = np.where(valid_mask, norm, 0.0)

        chosen_cmap = cmap
        if chosen_cmap == "auto":
            lower_name = raster_path.name.lower()
            if "ndwi" in lower_name or "mndwi" in lower_name or "water" in lower_name:
                chosen_cmap = "water"
            elif "ndvi" in lower_name or "savi" in lower_name:
                chosen_cmap = "ndvi"
            elif "flood" in lower_name:
                chosen_cmap = "flood"
            else:
                chosen_cmap = "gray"

        img = _apply_colormap(norm, valid_mask, cmap=chosen_cmap)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        encoded = base64.b64encode(buf.getvalue()).decode("utf-8")

        return {
            "image_data": encoded,
            "bounds": [[float(bounds[1]), float(bounds[0])], [float(bounds[3]), float(bounds[2])]],
            "stats": {
                "min": round(float(valid_vals.min()), 4),
                "max": round(float(valid_vals.max()), 4),
                "mean": round(float(valid_vals.mean()), 4),
                "width": src.width,
                "height": src.height,
                "crs": src.crs.to_string() if src.crs else "Unknown",
            },
        }


def home(request):
    return render(
        request,
        'index.html',
        {
            'tree': get_layer_tree(),
            'raster_files': get_raster_files(),
        },
    )


@require_GET
def refresh_tree(request):
    return JsonResponse({
        'tree': get_layer_tree(),
        'raster_files': get_raster_files(),
    })


def handle_action(request):
    action = request.GET.get('action', '').lower()
    if action in ['ndvi', 'ndwi', 'mndwi', 'savi']:
        return JsonResponse({
            'status': 'ok',
            'action': action,
            'message': f'{action.upper()} calculator ready',
        })
    return JsonResponse({'status': 'ok', 'message': f"{action} executed"})


def _interpret_index(index_type: str, value: float) -> str:
    if index_type in ('ndwi', 'mndwi'):
        if value > 0.2:
            return "High likelihood of open water / flooded area"
        if value > 0.0:
            return "Moist soil / shallow or mixed water"
        return "Non-water / dry land or vegetation"
    if index_type in ('ndvi', 'savi'):
        if value > 0.5:
            return "Dense healthy vegetation"
        if value > 0.2:
            return "Moderate vegetation / crops"
        if value > 0.0:
            return "Sparse vegetation / bare soil"
        return "Water, clouds, or barren surface"
    return ""


@csrf_exempt
@require_POST
def calculate_index_view(request):
    try:
        index_type = request.POST.get('index_type', '').strip().lower()
        if index_type not in ('ndvi', 'ndwi', 'mndwi', 'savi'):
            return JsonResponse({'status': 'error', 'message': 'Invalid index type.'}, status=400)

        l_factor = float(request.POST.get('l', 0.5))
        band1_path = request.POST.get('band1_path', '').strip()
        band2_path = request.POST.get('band2_path', '').strip()

        # Mode 1: Raster Band Computation
        if band1_path and band2_path:
            p1 = resolve_data_path(unquote(band1_path))
            p2 = resolve_data_path(unquote(band2_path))
            if not p1.exists() or not p2.exists():
                return JsonResponse({'status': 'error', 'message': 'One or both selected raster files were not found.'}, status=404)

            with rasterio.open(p1) as s1, rasterio.open(p2) as s2:
                scale = min(1.0, MAX_PREVIEW_DIM / max(s1.width, s1.height, 1))
                out_h = max(1, int(s1.height * scale))
                out_w = max(1, int(s1.width * scale))

                b1 = s1.read(1, out_shape=(out_h, out_w), resampling=Resampling.bilinear).astype(np.float32)

                if s2.shape == s1.shape and s2.crs == s1.crs and s2.transform == s1.transform:
                    b2 = s2.read(1, out_shape=(out_h, out_w), resampling=Resampling.bilinear).astype(np.float32)
                else:
                    b2 = np.empty((out_h, out_w), dtype=np.float32)
                    dst_transform = s1.transform * s1.transform.scale(s1.width / out_w, s1.height / out_h)
                    reproject(
                        source=rasterio.band(s2, 1),
                        destination=b2,
                        src_transform=s2.transform,
                        src_crs=s2.crs or "EPSG:4326",
                        dst_transform=dst_transform,
                        dst_crs=s1.crs or "EPSG:4326",
                        resampling=Resampling.bilinear,
                    )

                if s1.crs and s1.crs.to_string() != "EPSG:4326":
                    bounds = transform_bounds(s1.crs, "EPSG:4326", *s1.bounds)
                else:
                    bounds = s1.bounds

            if index_type == 'savi':
                denom = b1 + b2 + l_factor
                idx_arr = np.where(np.abs(denom) > 1e-6, ((b1 - b2) / denom) * (1.0 + l_factor), np.nan)
            else:
                denom = b1 + b2
                idx_arr = np.where(np.abs(denom) > 1e-6, (b1 - b2) / denom, np.nan)

            idx_arr = np.clip(idx_arr, -1.0, 1.0)
            valid_mask = np.isfinite(idx_arr)
            if not valid_mask.any():
                return JsonResponse({'status': 'error', 'message': 'Computed raster index has no valid pixels.'}, status=400)

            valid_vals = idx_arr[valid_mask]
            norm = (np.where(valid_mask, idx_arr, 0.0) + 1.0) / 2.0
            cmap = "water" if index_type in ('ndwi', 'mndwi') else "ndvi"
            img = _apply_colormap(norm, valid_mask, cmap=cmap)

            buf = io.BytesIO()
            img.save(buf, format="PNG")
            encoded = base64.b64encode(buf.getvalue()).decode("utf-8")

            water_or_veg_pct = (
                float((valid_vals > 0.1).sum() / valid_vals.size * 100.0)
                if index_type in ('ndwi', 'mndwi')
                else float((valid_vals > 0.2).sum() / valid_vals.size * 100.0)
            )
            label = "Water/Flooded Area" if index_type in ('ndwi', 'mndwi') else "Vegetated Area"

            return JsonResponse({
                'status': 'ok',
                'mode': 'raster',
                'index_type': index_type.upper(),
                'message': (
                    f"{index_type.upper()} computed — Mean: {valid_vals.mean():.3f}, "
                    f"Min: {valid_vals.min():.3f}, Max: {valid_vals.max():.3f} | "
                    f"{label}: {water_or_veg_pct:.1f}%"
                ),
                'image_data': encoded,
                'bounds': [[float(bounds[1]), float(bounds[0])], [float(bounds[3]), float(bounds[2])]],
                'stats': {
                    'min': round(float(valid_vals.min()), 4),
                    'max': round(float(valid_vals.max()), 4),
                    'mean': round(float(valid_vals.mean()), 4),
                    'coverage_pct': round(water_or_veg_pct, 2),
                    'coverage_label': label,
                },
            })

        # Mode 2: Scalar Formula Calculation
        band1 = request.POST['band1']
        band2 = request.POST['band2']
        b1_val = float(band1)
        b2_val = float(band2)

        if index_type == 'savi':
            denom = b1_val + b2_val + l_factor
            if abs(denom) < 1e-9:
                return JsonResponse({'status': 'error', 'message': 'Denominator (Band1 + Band2 + L) cannot be zero.'}, status=400)
            result = ((b1_val - b2_val) / denom) * (1.0 + l_factor)
            formula = f"SAVI = (({b1_val} - {b2_val}) / ({b1_val} + {b2_val} + {l_factor})) * (1 + {l_factor}) = {round(result, 4)}"
        else:
            denom = b1_val + b2_val
            if abs(denom) < 1e-9:
                return JsonResponse({'status': 'error', 'message': 'Denominator (Band1 + Band2) cannot be zero.'}, status=400)
            result = (b1_val - b2_val) / denom
            formula = f"{index_type.upper()} = ({b1_val} - {b2_val}) / ({b1_val} + {b2_val}) = {round(result, 4)}"

        interpretation = _interpret_index(index_type, result)
        return JsonResponse({
            'status': 'ok',
            'mode': 'scalar',
            'value': round(result, 4),
            'interpretation': interpretation,
            'message': f"{formula} — {interpretation}",
        })
    except MultiValueDictKeyError as e:
        return JsonResponse({'status': 'error', 'message': f'Missing field: {str(e)}'}, status=400)
    except ValueError as e:
        return JsonResponse({'status': 'error', 'message': f'Invalid numeric input: {str(e)}'}, status=400)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': f'Error: {str(e)}'}, status=500)


@require_GET
def download_copernicus(request):
    try:
        footprint = request.GET.get(
            "footprint",
            "POLYGON((77.0 23.8, 77.0 29.5, 84.0 29.5, 84.0 23.8, 77.0 23.8))",
        )
        today = date.today()
        week_ago = today - timedelta(days=10)

        result = fetch_and_extract(
            footprint,
            start_date=week_ago.strftime("%Y-%m-%d"),
            end_date=today.strftime("%Y-%m-%d"),
        )
        return JsonResponse({'status': 'ok', 'message': result['message'], 'details': result})
    except ValueError as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


@require_GET
def download_copernicus_range(request):
    try:
        start = request.GET.get("start")
        end = request.GET.get("end")
        if not start or not end:
            return JsonResponse({"status": "error", "message": "Missing start or end date"}, status=400)

        # Validate date format
        start_dt = datetime.strptime(start, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end, "%Y-%m-%d").date()
        if end_dt < start_dt:
            return JsonResponse({"status": "error", "message": "End date must be on or after start date"}, status=400)

        footprint = request.GET.get(
            "footprint",
            "POLYGON((77.0 30.5, 77.0 23.8, 84.5 23.8, 84.5 30.5, 77.0 30.5))",
        )
        result = fetch_and_extract(footprint, start, end)
        return JsonResponse({"status": "ok", "message": result["message"], "details": result})
    except ValueError as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=400)
    except Exception as e:
        return JsonResponse({"status": "error", "message": f"Server error: {str(e)}"}, status=500)


@csrf_exempt
@require_POST
def download_gee_data(request):
    try:
        data = json.loads(request.body or "{}")
        footprint = data.get("footprint")
        start = data.get("start_date")
        end = data.get("end_date")

        if not all([start, end]):
            return JsonResponse({"status": "error", "error": "Missing start_date or end_date"}, status=400)

        from flood_dashboard.gee_fetch_and_extract import gee_fetch_and_extract
        result = gee_fetch_and_extract(start, end, footprint=footprint)
        return JsonResponse({"status": "success", "details": result, "message": "Google Earth Engine download complete."})
    except Exception as e:
        traceback.print_exc()
        return JsonResponse({"status": "error", "error": str(e), "message": str(e)}, status=500)


@require_GET
def load_raster_bounds(request):
    file_path = request.GET.get("file_path")
    cmap = request.GET.get("cmap", "auto")
    if not file_path:
        return JsonResponse({"error": "No file path provided"}, status=400)

    try:
        full_path = resolve_data_path(unquote(file_path))
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)

    if not full_path.exists():
        return JsonResponse({"error": f"File not found: {file_path}"}, status=404)

    try:
        payload = _read_raster_preview(full_path, cmap=cmap)
        return JsonResponse(payload)
    except rasterio.errors.RasterioIOError:
        return JsonResponse(
            {"error": "File is not a valid GeoTIFF raster (possibly placeholder or corrupted)."},
            status=400,
        )
    except Exception as e:
        return JsonResponse({"error": f"Raster processing error: {str(e)}"}, status=500)


@require_GET
def load_vector_layer(request):
    file_path = request.GET.get("file_path")
    if not file_path:
        return JsonResponse({"error": "No file path provided"}, status=400)

    try:
        full_path = resolve_data_path(unquote(file_path))
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)

    if not full_path.exists():
        return JsonResponse({"error": f"File not found: {file_path}"}, status=404)

    try:
        gdf = gpd.read_file(full_path)
        if gdf.crs is not None:
            gdf = gdf.to_crs(epsg=4326)
        geojson = gdf.to_json()
        return JsonResponse({
            "geojson": geojson,
            "feature_count": len(gdf),
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@csrf_exempt
@require_POST
def upload_layer(request):
    uploaded_file = request.FILES.get("file")
    layer_type = request.POST.get("layer_type", "").lower()

    if not uploaded_file:
        return JsonResponse({"status": "error", "message": "No file uploaded"}, status=400)

    safe_name = os.path.basename(uploaded_file.name)
    lower_name = safe_name.lower()
    upload_dir = DOWNLOADS_DIR / "Uploaded"
    upload_dir.mkdir(parents=True, exist_ok=True)
    saved_file_path = upload_dir / safe_name

    try:
        with open(saved_file_path, "wb+") as dst:
            for chunk in uploaded_file.chunks():
                dst.write(chunk)

        rel_saved_path = f"downloads/Uploaded/{safe_name}"

        if layer_type == "raster" and lower_name.endswith((".tif", ".tiff")):
            preview = _read_raster_preview(saved_file_path)
            return JsonResponse({
                "status": "success",
                "layer_name": safe_name,
                "saved_path": rel_saved_path,
                **preview,
            })

        if layer_type == "vector":
            if lower_name.endswith(".zip"):
                with tempfile.TemporaryDirectory() as temp_dir:
                    extract_dir = Path(temp_dir) / "extracted"
                    extract_dir.mkdir(parents=True, exist_ok=True)
                    with zipfile.ZipFile(saved_file_path, "r") as zip_ref:
                        zip_ref.extractall(extract_dir)

                    shp_path = None
                    for root, _, files in os.walk(extract_dir):
                        for file in files:
                            if file.lower().endswith(".shp"):
                                shp_path = Path(root) / file
                                break
                        if shp_path:
                            break

                    if not shp_path:
                        return JsonResponse({"status": "error", "message": "No .shp file found in ZIP"}, status=400)

                    gdf = gpd.read_file(shp_path)
                    if gdf.crs is None:
                        return JsonResponse({"status": "error", "message": "Missing .prj file or projection info"}, status=400)

                    geojson = gdf.to_crs(epsg=4326).to_json()
                    # Save normalized geojson alongside so Export/Convert works cleanly
                    out_geojson = upload_dir / f"{Path(safe_name).stem}.geojson"
                    out_geojson.write_text(geojson, encoding="utf-8")
                    rel_saved_path = f"downloads/Uploaded/{out_geojson.name}"

                    return JsonResponse({
                        "status": "success",
                        "layer_name": safe_name,
                        "saved_path": rel_saved_path,
                        "geojson": geojson,
                    })

            if lower_name.endswith((".geojson", ".json", ".gpkg")):
                gdf = gpd.read_file(saved_file_path)
                if gdf.crs is not None:
                    gdf = gdf.to_crs(epsg=4326)
                geojson = gdf.to_json()
                return JsonResponse({
                    "status": "success",
                    "layer_name": safe_name,
                    "saved_path": rel_saved_path,
                    "geojson": geojson,
                })

        return JsonResponse(
            {"status": "error", "message": "Unsupported file type for selected layer type."},
            status=400,
        )
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)


@require_GET
def load_map(request, layer_name):
    try:
        candidates = [
            DOWNLOADS_DIR / "CustomLayers" / f"{layer_name}.tif",
            SAMPLE_DATA_DIR / f"{layer_name}.tif",
        ]
        file_path = next((p for p in candidates if p.exists()), None)
        if not file_path:
            return JsonResponse({'error': f'Layer not found: {layer_name}'}, status=404)

        preview = _read_raster_preview(file_path)
        return JsonResponse(preview)
    except Exception as e:
        return JsonResponse({'error': f'Error loading map layer: {str(e)}'}, status=500)


def dashboard_view(request):
    return render(request, 'dashboard.html')


@require_GET
def temporal_layers(request):
    """Discover dated raster and vector layers across sample_data and downloads."""
    start = request.GET.get("start")
    end = request.GET.get("end")
    date_pattern = re.compile(r"(\d{4}-\d{2}-\d{2})")
    layers_by_date = {}

    for base, prefix in ((SAMPLE_DATA_DIR, "sample_data/"), (DOWNLOADS_DIR, "downloads/")):
        if not base.exists():
            continue
        for root, _, files in os.walk(base):
            for fname in sorted(files):
                fpath = Path(root) / fname
                lower = fname.lower()
                if not lower.endswith(('.tif', '.tiff', '.geojson', '.gpkg', '.shp')):
                    continue
                if lower.endswith(('.tif', '.tiff')) and fpath.stat().st_size < 64:
                    continue

                rel = os.path.relpath(fpath, base).replace("\\", "/")
                full_rel = f"{prefix}{rel}"
                match = date_pattern.search(full_rel)
                if not match:
                    continue
                layer_date = match.group(1)
                if start and layer_date < start:
                    continue
                if end and layer_date > end:
                    continue

                layer_type = "raster" if lower.endswith(('.tif', '.tiff')) else "vector"
                layers_by_date.setdefault(layer_date, []).append({
                    "name": fname,
                    "path": full_rel,
                    "type": layer_type,
                    "date": layer_date,
                })

    dates = sorted(layers_by_date.keys())
    return JsonResponse({
        "status": "ok",
        "dates": dates,
        "layers_by_date": layers_by_date,
    })


@csrf_exempt
@require_POST
def convert_layer(request):
    try:
        data = json.loads(request.body or "{}")
        raw_path = data.get("path", "")
        fmt = data.get("format", "").lower().strip()
        if fmt.startswith("save_"):
            fmt = fmt[len("save_"):]

        if not raw_path:
            return JsonResponse({"status": "error", "message": "Missing file path"}, status=400)

        file_path = resolve_data_path(unquote(raw_path))
        if not file_path.exists():
            return JsonResponse({"status": "error", "message": f"File not found: {raw_path}"}, status=404)

        ext = file_path.suffix.lower()
        name_wo_ext = file_path.stem

        if ext in (".tif", ".tiff"):
            if fmt in ("tif", "tiff"):
                with open(file_path, "rb") as f:
                    response = HttpResponse(f.read(), content_type="image/tiff")
                response["Content-Disposition"] = f'attachment; filename="{name_wo_ext}.tif"'
                return response

            preview = _read_raster_preview(file_path)
            raw_png = base64.b64decode(preview["image_data"])

            if fmt == "png":
                response = HttpResponse(raw_png, content_type="image/png")
                response["Content-Disposition"] = f'attachment; filename="{name_wo_ext}.png"'
                return response

            if fmt in ("jpg", "jpeg"):
                img = Image.open(io.BytesIO(raw_png)).convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=92)
                buf.seek(0)
                response = HttpResponse(buf.read(), content_type="image/jpeg")
                response["Content-Disposition"] = f'attachment; filename="{name_wo_ext}.jpg"'
                return response

            return JsonResponse({"status": "error", "message": f"Unsupported raster export format: {fmt}"}, status=400)

        if ext in (".geojson", ".json", ".shp", ".gpkg"):
            if fmt in ("json", "geojson"):
                gdf = gpd.read_file(file_path)
                if gdf.crs is not None:
                    gdf = gdf.to_crs(epsg=4326)
                geojson_str = gdf.to_json()
                response = HttpResponse(geojson_str, content_type="application/json")
                response["Content-Disposition"] = f'attachment; filename="{name_wo_ext}.geojson"'
                return response
            return JsonResponse({"status": "error", "message": "Unsupported vector export format. Use JSON."}, status=400)

        return JsonResponse({"status": "error", "message": "Unsupported file type"}, status=400)
    except ValueError as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=400)
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)
