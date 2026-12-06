from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

from dashboard.utils.file_tree import get_raster_files


@api_view(['GET'])
def health_check(request):
    return Response({
        "status": "ok",
        "service": "flood_dashboard",
        "available_rasters": len(get_raster_files()),
    })


@api_view(['GET', 'POST'])
def get_ndvi(request):
    """Compute NDVI = (NIR - Red) / (NIR + Red) when band values are supplied, else return API metadata."""
    params = request.data if request.method == 'POST' else request.query_params
    nir = params.get('nir')
    red = params.get('red')

    if nir is not None and red is not None:
        try:
            nir_val = float(nir)
            red_val = float(red)
        except ValueError:
            return Response(
                {"status": "error", "message": "nir and red must be numeric"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        denom = nir_val + red_val
        if abs(denom) < 1e-9:
            return Response(
                {"status": "error", "message": "nir + red cannot be zero"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ndvi = round((nir_val - red_val) / denom, 4)
        return Response({
            "status": "success",
            "index": "NDVI",
            "ndvi": ndvi,
            "classification": (
                "Dense Vegetation" if ndvi > 0.5 else
                "Moderate Vegetation" if ndvi > 0.2 else
                "Sparse / Bare Soil" if ndvi > 0.0 else
                "Water / Non-vegetated"
            ),
        })

    return Response({
        "status": "success",
        "index": "NDVI",
        "formula": "(NIR - Red) / (NIR + Red)",
        "usage": "Pass ?nir=<val>&red=<val> (GET or POST) to evaluate NDVI.",
        "available_rasters": get_raster_files(),
    })


@api_view(['GET', 'POST'])
def get_ndwi(request):
    """Compute NDWI = (Green - NIR) / (Green + NIR) when band values are supplied, else return API metadata."""
    params = request.data if request.method == 'POST' else request.query_params
    green = params.get('green')
    nir = params.get('nir')

    if green is not None and nir is not None:
        try:
            green_val = float(green)
            nir_val = float(nir)
        except ValueError:
            return Response(
                {"status": "error", "message": "green and nir must be numeric"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        denom = green_val + nir_val
        if abs(denom) < 1e-9:
            return Response(
                {"status": "error", "message": "green + nir cannot be zero"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ndwi = round((green_val - nir_val) / denom, 4)
        return Response({
            "status": "success",
            "index": "NDWI",
            "ndwi": ndwi,
            "classification": (
                "Open Water / Flooded" if ndwi > 0.2 else
                "Moist / Shallow Water" if ndwi > 0.0 else
                "Dry Land / Vegetation"
            ),
        })

    return Response({
        "status": "success",
        "index": "NDWI",
        "formula": "(Green - NIR) / (Green + NIR)",
        "usage": "Pass ?green=<val>&nir=<val> (GET or POST) to evaluate NDWI.",
        "available_rasters": get_raster_files(),
    })
