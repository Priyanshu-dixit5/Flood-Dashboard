import io
import os
import re
import shutil
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Band definitions
bands_s2 = [f"B{str(i).zfill(2)}" for i in range(1, 13)] + ["B8A"]
bands_s1 = ["VV", "VH"]


def get_token():
    user = os.getenv("COPERNICUS_USER")
    password = os.getenv("COPERNICUS_PASSWORD")
    if not user or not password:
        raise ValueError(
            "Copernicus credentials (COPERNICUS_USER / COPERNICUS_PASSWORD) are not configured."
        )

    r = requests.post(
        "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",
        data={
            "client_id": "cdse-public",
            "username": user,
            "password": password,
            "grant_type": "password",
        },
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def fetch_and_extract(footprint, start_date, end_date):
    session = requests.Session()
    token = get_token()
    session.headers.update({"Authorization": f"Bearer {token}"})

    products_found = 0
    downloaded_files = 0
    skipped_existing = 0

    for collection in ["SENTINEL-2", "SENTINEL-1"]:
        print(f"🔍 Querying {collection}...")

        query_url = (
            f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
            f"?$filter=Collection/Name eq '{collection}' and "
            f"OData.CSC.Intersects(area=geography'SRID=4326;{footprint}') and "
            f"ContentDate/Start gt {start_date}T00:00:00.000Z and "
            f"ContentDate/Start lt {end_date}T00:00:00.000Z"
            f"&$count=True&$top=10"
        )

        response = session.get(query_url, timeout=30)
        response.raise_for_status()
        products = response.json().get("value", [])
        products_found += len(products)
        print(f"📦 Found {len(products)} products.\n")

        for feat in products:
            name = feat.get("Name", "unknown")
            try:
                identifier = name.split(".")[0]
                product_id = feat["Id"]

                date_match = re.search(r"\d{8}T\d{6}", name)
                if not date_match:
                    continue
                date_obj = datetime.strptime(date_match.group(0)[:8], "%Y%m%d")
                date_folder = date_obj.strftime("%Y-%m-%d")

                sensor_type = "SENTINEL-2" if "S2" in identifier else "SENTINEL-1"
                bands = bands_s2 if sensor_type == "SENTINEL-2" else bands_s1

                base_path = BASE_DIR / "downloads" / "Copernicus" / date_folder / sensor_type
                safe_output_dir = base_path / f"{identifier}.SAFE"
                bands_dir = base_path / "bands"
                bands_dir.mkdir(parents=True, exist_ok=True)

                if safe_output_dir.exists():
                    print(f"📁 Already extracted: {safe_output_dir}")
                    skipped_existing += 1
                    continue

                print(f"⬇ Downloading: {name}")
                url = f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({product_id})/$value"
                r = session.get(url, allow_redirects=False, timeout=30)
                while r.status_code in (301, 302, 303, 307):
                    url = r.headers["Location"]
                    r = session.get(url, allow_redirects=False, timeout=30)
                file_resp = session.get(url, allow_redirects=True, timeout=180)
                file_resp.raise_for_status()

                try:
                    file_bytes = io.BytesIO(file_resp.content)
                    with zipfile.ZipFile(file_bytes, "r") as z:
                        print(f"🧪 Extracting ZIP to: {safe_output_dir}")
                        z.extractall(path=safe_output_dir)

                        for file_name in z.namelist():
                            for band in bands:
                                upper_name = file_name.upper()
                                if band in upper_name and (upper_name.endswith(".TIF") or upper_name.endswith(".JP2")):
                                    band_output_path = bands_dir / f"{identifier}_{band}.tif"
                                    if band_output_path.exists():
                                        continue
                                    with z.open(file_name) as src, open(band_output_path, "wb") as dst:
                                        shutil.copyfileobj(src, dst)
                                    downloaded_files += 1
                                    print(f"   ↪️ {band} extracted → {band_output_path}")

                except zipfile.BadZipFile:
                    safe_output_dir.mkdir(parents=True, exist_ok=True)
                    raw_path = safe_output_dir / f"{identifier}.SAFE.download"
                    with open(raw_path, "wb") as f:
                        f.write(file_resp.content)
                    downloaded_files += 1
                    print(f"⚠️ Not a ZIP file; saved raw SAFE content → {raw_path}")

            except Exception as e:
                print(f"❌ Error processing {name}: {e}")

    message = (
        f"Copernicus sync complete ({start_date} to {end_date}): "
        f"{products_found} products matched, {downloaded_files} new band files extracted, "
        f"{skipped_existing} existing skipped."
    )
    return {
        "status": "ok",
        "message": message,
        "products_found": products_found,
        "downloaded_files": downloaded_files,
        "skipped_existing": skipped_existing,
    }


if __name__ == "__main__":
    ft = "POLYGON((77.0 30.5, 77.0 23.8, 84.5 23.8, 84.5 30.5, 77.0 30.5))"
    start = (date.today() - timedelta(days=10)).strftime("%Y-%m-%d")
    end = date.today().strftime("%Y-%m-%d")
    print(fetch_and_extract(ft, start, end))
