# 🌊 Flood Dashboard — Project Analysis & How to Run

## Project Overview

This is a **Django-based Flood Mapping Dashboard** that integrates satellite data (Sentinel-1 & Sentinel-2) for flood monitoring and geospatial analysis. It provides an interactive web interface with Leaflet maps, raster/vector layer management, spectral index calculation, and satellite data downloading from **Copernicus** and **Google Earth Engine (GEE)**.

---

## 🏗️ Architecture

```mermaid
graph TD
    A["Browser (Leaflet Map UI)"] --> B["Django Backend"]
    B --> C["Dashboard App (views.py)"]
    B --> D["API App (DRF)"]
    B --> E["flood_dashboard Config"]
    C --> F["Raster Processing (rasterio)"]
    C --> G["Vector Processing (geopandas)"]
    E --> H["Copernicus Sentinel Downloader"]
    E --> I["Google Earth Engine Fetcher"]
    E --> J["APScheduler (Daily Auto-Download)"]
    F --> K["downloads/ directory"]
    G --> K
    H --> K
    I --> K
```

---

## 📁 Project Structure

| Path | Purpose |
|------|---------|
| [manage.py](file:///f:/GUI/flood_dashboard/manage.py) | Django entry point |
| [flood_dashboard/settings.py](file:///f:/GUI/flood_dashboard/flood_dashboard/settings.py) | Django settings (SQLite, REST framework, templates) |
| [flood_dashboard/urls.py](file:///f:/GUI/flood_dashboard/flood_dashboard/urls.py) | Root URL routing → `dashboard` + `api` |
| [flood_dashboard/apps.py](file:///f:/GUI/flood_dashboard/flood_dashboard/apps.py) | App config — starts APScheduler on boot |
| [flood_dashboard/scheduler.py](file:///f:/GUI/flood_dashboard/flood_dashboard/scheduler.py) | APScheduler cron job (downloads data daily at 10 AM) |
| [flood_dashboard/sentinel_downloader.py](file:///f:/GUI/flood_dashboard/flood_dashboard/sentinel_downloader.py) | Copernicus DataSpace API downloader |
| [flood_dashboard/gee_fetch_and_extract.py](file:///f:/GUI/flood_dashboard/flood_dashboard/gee_fetch_and_extract.py) | Google Earth Engine data fetcher |
| [dashboard/views.py](file:///f:/GUI/flood_dashboard/dashboard/views.py) | Main view logic (16 KB — raster loading, vector loading, index calc, uploads, etc.) |
| [dashboard/urls.py](file:///f:/GUI/flood_dashboard/dashboard/urls.py) | 12 URL endpoints for the dashboard |
| [dashboard/utils/file_tree.py](file:///f:/GUI/flood_dashboard/dashboard/utils/file_tree.py) | Recursive file tree builder for sidebar |
| [api/views.py](file:///f:/GUI/flood_dashboard/api/views.py) | DRF endpoints for NDVI/NDWI (stub) |
| [templates/index.html](file:///f:/GUI/flood_dashboard/templates/index.html) | **Main UI** — 1058 lines (Leaflet map, modals, file explorer, taskbar) |
| [templates/dashboard.html](file:///f:/GUI/flood_dashboard/templates/dashboard.html) | Temporal satellite image viewer with timeline slider |
| [templates/recursive_tree.html](file:///f:/GUI/flood_dashboard/templates/recursive_tree.html) | Django template partial for folder/file tree |
| [requirements.txt](file:///f:/GUI/flood_dashboard/requirements.txt) | 102 Python dependencies |
| [.env](file:///f:/GUI/flood_dashboard/.env) | Copernicus credentials |
| `downloads/` | Satellite data storage (Copernicus, Cloud Platforms, Third-party Tools) |

---

## 🔑 Key Features

### 1. Interactive Map (Leaflet.js)
- OpenStreetMap base layer
- Raster overlay (`.tif` files rendered as PNG via rasterio)
- Vector overlay (`.shp`, `.geojson`, `.gpkg` via geopandas → GeoJSON)
- Layer Manager (toggle visibility)

### 2. Spectral Index Calculator
- **NDVI** (Normalized Difference Vegetation Index)
- **NDWI** (Normalized Difference Water Index)
- **MNDWI** (Modified NDWI)
- **SAVI** (Soil Adjusted Vegetation Index)
- Help panel with PDF documentation per index

### 3. Satellite Data Download
- **Copernicus DataSpace** — Downloads Sentinel-1/2 products via OData API
- **Google Earth Engine** — Downloads via `geemap` (requires GEE authentication)
- **Date range selection** with Flatpickr date picker

### 4. Auto-Scheduler
- APScheduler runs daily at 10:00 AM to auto-download latest Sentinel data

### 5. File Explorer Sidebar
- Recursive tree view of `downloads/` folder
- Click `.tif` files → renders on map
- Click `.geojson`/`.shp` → renders vector on map

### 6. Export/Convert
- Save layers as TIFF, PNG, JPG, or JSON
- Upload custom raster/vector layers

---

## 📌 URL Endpoints

| URL | Method | Purpose |
|-----|--------|---------|
| `/` | GET | Main dashboard with map |
| `/dashboard/` | GET | Temporal image viewer |
| `/action/` | GET | Handle index actions |
| `/calculate_index/` | POST | Calculate NDVI/NDWI/MNDWI/SAVI |
| `/download_copernicus/` | GET | Download latest Copernicus data |
| `/download_copernicus_range/` | GET | Download by date range |
| `/download_gee/` | POST | Download from Google Earth Engine |
| `/load_raster_bounds/` | GET | Load & render raster file |
| `/load_vector_layer/` | GET | Load & render vector file |
| `/upload_layer/` | POST | Upload raster/vector layer |
| `/load_map/<layer_name>/` | GET | Load named map layer |
| `/convert_layer/` | POST | Convert & download layer format |
| `/api/ndvi/` | GET | DRF NDVI endpoint (stub) |
| `/api/ndwi/` | GET | DRF NDWI endpoint (stub) |

---

## 🚀 How to Run

### Prerequisites
- Python 3.10+ installed
- Google Earth Engine account (optional, for GEE features)
- Copernicus DataSpace account (credentials in `.env`)

### Step-by-Step Commands

```powershell
# 1. Navigate to the project
cd f:\GUI\flood_dashboard

# 2. Activate the virtual environment
.venv\Scripts\activate

# 3. Install dependencies (if not already installed)
pip install -r requirements.txt

# 4. Run database migrations
python manage.py migrate

# 5. Start the development server
python manage.py runserver
```

### Access the App
- **Main Dashboard**: http://127.0.0.1:8000/
- **Temporal Viewer**: http://127.0.0.1:8000/dashboard/
- **Admin Panel**: http://127.0.0.1:8000/admin/

---

## ⚠️ Notes

> [!IMPORTANT]
> The `.env` file contains Copernicus credentials. The GEE features require Google Earth Engine authentication (`ee.Authenticate()`).

> [!NOTE]
> The APScheduler auto-starts when Django boots (via `apps.py → ready()`). It runs the Copernicus download job daily at 10 AM.

> [!WARNING]
> The `dashboard.html` temporal viewer references a placeholder GeoServer WMS URL (`http://your-geoserver-domain/geoserver/wms`) — this needs to be configured with an actual GeoServer instance to work.

---

## 🔧 Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Django 5.2 + Django REST Framework |
| Frontend | HTML/CSS/JS + Leaflet.js + Flatpickr |
| Database | SQLite3 |
| Geospatial | rasterio, geopandas, pyproj, shapely |
| Satellite APIs | Copernicus DataSpace, Google Earth Engine |
| Scheduler | APScheduler |
| Visualization | Matplotlib (raster previews), Plotly |
