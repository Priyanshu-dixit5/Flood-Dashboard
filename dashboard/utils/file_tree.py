import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DOWNLOADS_DIR = BASE_DIR / 'downloads'
SAMPLE_DATA_DIR = BASE_DIR / 'sample_data'

SUPPORTED_EXTENSIONS = ('.tif', '.tiff', '.shp', '.geojson', '.gpkg')
RASTER_EXTENSIONS = ('.tif', '.tiff')


def resolve_data_path(rel_path: str) -> Path:
    """Safely resolve a relative layer path inside downloads/ or sample_data/."""
    if not rel_path:
        raise ValueError("Empty file path")

    normalized = rel_path.replace("\\", "/").lstrip("/")
    if normalized.startswith("sample_data/"):
        root = SAMPLE_DATA_DIR.resolve()
        sub = normalized[len("sample_data/"):]
        candidate = (root / sub).resolve()
        if not candidate.is_relative_to(root):
            raise ValueError("Invalid path traversal")
        return candidate

    if normalized.startswith("downloads/"):
        normalized = normalized[len("downloads/"):]

    dl_root = DOWNLOADS_DIR.resolve()
    candidate = (dl_root / normalized).resolve()
    if not candidate.is_relative_to(dl_root):
        raise ValueError("Invalid path traversal")

    if candidate.exists():
        return candidate

    # Fallback check in sample_data if not prefixed
    sample_root = SAMPLE_DATA_DIR.resolve()
    sample_candidate = (sample_root / normalized).resolve()
    if sample_candidate.is_relative_to(sample_root) and sample_candidate.exists():
        return sample_candidate

    return candidate


def _is_valid_raster_or_vector(file_path: Path) -> bool:
    """Skip tiny placeholder files (< 64 bytes) for rasters while keeping valid files."""
    if not file_path.name.lower().endswith(SUPPORTED_EXTENSIONS):
        return False
    try:
        if file_path.name.lower().endswith(RASTER_EXTENSIONS) and file_path.stat().st_size < 64:
            return False
    except OSError:
        return False
    return True


def build_tree(path, root_dir=None, prefix=""):
    tree = []
    path = Path(path)
    root_dir = Path(root_dir) if root_dir else path

    if not path.exists():
        return tree

    try:
        for name in sorted(os.listdir(path)):
            full_path = path / name
            rel = os.path.relpath(full_path, root_dir).replace("\\", "/")
            node_path = f"{prefix}{rel}" if prefix else rel

            if full_path.is_dir():
                node = {'name': name, 'children': []}
                if name.endswith('.SAFE'):
                    bands_path = full_path / 'bands'
                    if bands_path.exists():
                        node['children'].append({
                            'name': 'bands',
                            'children': build_tree(bands_path, root_dir, prefix=prefix)
                        })
                else:
                    node['children'] = build_tree(full_path, root_dir, prefix=prefix)
                tree.append(node)
            else:
                if _is_valid_raster_or_vector(full_path):
                    tree.append({'name': name, 'path': node_path})
    except Exception as e:
        tree.append({'name': f'Error: {e}'})

    return tree


def get_layer_tree():
    """Return the combined sidebar tree from sample_data and downloads."""
    tree = []

    if SAMPLE_DATA_DIR.exists():
        sample_children = build_tree(SAMPLE_DATA_DIR, SAMPLE_DATA_DIR, prefix="sample_data/")
        if sample_children:
            tree.append({
                'name': 'Sample Flood Data',
                'children': sample_children,
            })

    sources = ['Copernicus', 'Cloud Platforms', 'Third-party Tools', 'Uploaded']
    for source in sources:
        source_path = DOWNLOADS_DIR / source
        if source_path.exists():
            tree.append({
                'name': source,
                'children': build_tree(source_path, DOWNLOADS_DIR, prefix="downloads/"),
            })

    return tree


def get_raster_files():
    """Return flat list of valid raster files for band index calculation."""
    rasters = []
    for base, prefix in ((SAMPLE_DATA_DIR, "sample_data/"), (DOWNLOADS_DIR, "downloads/")):
        if not base.exists():
            continue
        for root, _, files in os.walk(base):
            for fname in sorted(files):
                fpath = Path(root) / fname
                if fpath.name.lower().endswith(RASTER_EXTENSIONS) and _is_valid_raster_or_vector(fpath):
                    rel = os.path.relpath(fpath, base).replace("\\", "/")
                    rasters.append({
                        'name': fname,
                        'path': f"{prefix}{rel}",
                    })
    return rasters
