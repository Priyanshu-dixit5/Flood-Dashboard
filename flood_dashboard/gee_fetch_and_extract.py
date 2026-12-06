import os
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DOWNLOADS_DIR = BASE_DIR / "downloads" / "Cloud Platforms"


def initialize_earth_engine():
    """Initialize Earth Engine lazily using service account or user credentials."""
    import ee

    if not ee.data._credentials:
        service_account = os.getenv("GEE_SERVICE_ACCOUNT")
        private_key_path = os.getenv("GEE_PRIVATE_KEY_JSON")
        project_id = os.getenv("GEE_PROJECT", "gee-project-464120")

        if service_account and private_key_path and os.path.exists(private_key_path):
            print("🔐 Using service account")
            credentials = ee.ServiceAccountCredentials(service_account, private_key_path)
            ee.Initialize(credentials)
        else:
            print("🌐 Using user credentials")
            ee.Initialize(project=project_id)


def export_gee_image(image, region, date_folder, sensor, identifier, tile_label):
    import geemap

    image = image.clip(region)
    out_dir = DOWNLOADS_DIR / date_folder / sensor / "bands"
    out_dir.mkdir(parents=True, exist_ok=True)

    safe_id = "".join(c if c.isalnum() or c in "-_." else "_" for c in identifier)
    out_path = out_dir / f"{tile_label}_{safe_id}.tif"

    if out_path.exists():
        print(f"✅ [Skip] Already exists: {out_path}")
        return str(out_path)

    print(f"⬇ Exporting to: {out_path}")
    geemap.ee_export_image(
        image,
        filename=str(out_path),
        region=region,
        scale=10 if sensor == "SENTINEL-2" else 30,
        file_per_band=False,
    )
    print(f"✅ Downloaded: {out_path}")
    return str(out_path)


def gee_fetch_and_extract(start_date, end_date, footprint=None):
    import ee

    initialize_earth_engine()
    print("✅ Earth Engine initialized")

    if footprint and isinstance(footprint, list) and len(footprint) >= 3:
        tiles = {"aoi": ee.Geometry.Polygon([footprint])}
    else:
        tiles = {
            "tile1": ee.Geometry.Rectangle([77, 25, 80, 27]),
            "tile2": ee.Geometry.Rectangle([80, 25, 83, 27]),
        }

    date_folder = datetime.now().strftime("%Y-%m-%d")
    exported = []

    for tile_name, tile_geom in tiles.items():
        print(f"\n🧭 Processing {tile_name}")

        s2_col = (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(tile_geom)
            .filterDate(start_date, end_date)
            .sort("CLOUDY_PIXEL_PERCENTAGE")
        )

        s2_image = s2_col.first()
        if s2_image:
            try:
                id_s2 = s2_image.get("PRODUCT_ID").getInfo() or "S2_image"
            except Exception:
                id_s2 = "S2_image"
            exported.append(
                export_gee_image(s2_image, tile_geom, date_folder, "SENTINEL-2", id_s2, tile_name)
            )

        s1_col = (
            ee.ImageCollection("COPERNICUS/S1_GRD")
            .filterBounds(tile_geom)
            .filterDate(start_date, end_date)
            .filter(ee.Filter.eq("instrumentMode", "IW"))
            .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
        )

        s1_image = s1_col.first()
        if s1_image:
            try:
                id_s1 = s1_image.get("system:index").getInfo().replace("/", "_")
            except Exception:
                id_s1 = "S1_image"
            exported.append(
                export_gee_image(s1_image, tile_geom, date_folder, "SENTINEL-1", id_s1, tile_name)
            )

    return {"status": "Done", "folder": date_folder, "exported_files": exported}
