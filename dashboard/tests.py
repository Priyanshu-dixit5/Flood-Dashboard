import json
from io import BytesIO
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase


class FloodDashboardTests(TestCase):
    def setUp(self):
        self.client = Client()

    def tearDown(self):
        from pathlib import Path
        test_file = Path(__file__).resolve().parent.parent / 'downloads' / 'Uploaded' / 'test_gauge.geojson'
        if test_file.exists():
            test_file.unlink()

    def test_pages_render_ok(self):
        res_home = self.client.get('/')
        self.assertEqual(res_home.status_code, 200)
        self.assertContains(res_home, 'Flood Mapping Dashboard')

        res_dash = self.client.get('/dashboard/')
        self.assertEqual(res_dash.status_code, 200)
        self.assertContains(res_dash, 'Temporal Flood Progression Viewer')

    def test_refresh_tree_and_temporal_layers(self):
        res_tree = self.client.get('/refresh_tree/')
        self.assertEqual(res_tree.status_code, 200)
        data = res_tree.json()
        self.assertIn('tree', data)
        self.assertGreater(len(data.get('raster_files', [])), 0)

        res_temp = self.client.get('/temporal_layers/')
        self.assertEqual(res_temp.status_code, 200)
        temp_data = res_temp.json()
        self.assertIn('2025-07-10', temp_data['dates'])

    def test_load_sample_raster_and_vector(self):
        res_r = self.client.get('/load_raster_bounds/', {'file_path': 'sample_data/2025-07-10/Flood_Peak_NDWI.tif'})
        self.assertEqual(res_r.status_code, 200)
        rdata = res_r.json()
        self.assertIn('image_data', rdata)
        self.assertEqual(len(rdata['bounds']), 2)

        res_v = self.client.get('/load_vector_layer/', {'file_path': 'sample_data/2025-07-10/Flood_Risk_Zones.geojson'})
        self.assertEqual(res_v.status_code, 200)
        vdata = res_v.json()
        self.assertEqual(vdata['feature_count'], 2)

    def test_path_traversal_blocked(self):
        res = self.client.get('/load_raster_bounds/', {'file_path': '../../manage.py'})
        self.assertEqual(res.status_code, 400)

    def test_calculate_index_scalar_and_raster(self):
        res_scalar = self.client.post('/calculate_index/', {
            'index_type': 'ndwi',
            'band1': '0.35',
            'band2': '0.10',
        })
        self.assertEqual(res_scalar.status_code, 200)
        self.assertEqual(res_scalar.json()['status'], 'ok')

        res_zero = self.client.post('/calculate_index/', {
            'index_type': 'ndvi',
            'band1': '0',
            'band2': '0',
        })
        self.assertEqual(res_zero.status_code, 400)

        res_raster = self.client.post('/calculate_index/', {
            'index_type': 'ndwi',
            'band1_path': 'sample_data/2025-07-01/Sentinel2_B03_Green.tif',
            'band2_path': 'sample_data/2025-07-01/Sentinel2_B08_NIR.tif',
        })
        self.assertEqual(res_raster.status_code, 200)
        rdata = res_raster.json()
        self.assertEqual(rdata['mode'], 'raster')
        self.assertIn('image_data', rdata)

    def test_convert_layer_formats(self):
        for fmt, ctype in [('png', 'image/png'), ('save_jpg', 'image/jpeg'), ('tiff', 'image/tiff')]:
            res = self.client.post(
                '/convert_layer/',
                data=json.dumps({'path': 'sample_data/2025-07-10/Flood_Peak_NDWI.tif', 'format': fmt}),
                content_type='application/json',
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res['Content-Type'], ctype)

        res_json = self.client.post(
            '/convert_layer/',
            data=json.dumps({'path': 'sample_data/2025-07-10/Flood_Risk_Zones.geojson', 'format': 'save_json'}),
            content_type='application/json',
        )
        self.assertEqual(res_json.status_code, 200)
        self.assertEqual(res_json['Content-Type'], 'application/json')

    def test_upload_geojson_layer(self):
        gj = json.dumps({
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "properties": {"name": "Test Gauge"},
                "geometry": {"type": "Point", "coordinates": [80.8, 27.6]}
            }]
        }).encode('utf-8')
        upload = SimpleUploadedFile('test_gauge.geojson', gj, content_type='application/json')
        res = self.client.post('/upload_layer/', {'file': upload, 'layer_type': 'vector'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['status'], 'success')

    def test_api_endpoints(self):
        self.assertEqual(self.client.get('/api/health/').status_code, 200)
        res_ndvi = self.client.get('/api/ndvi/', {'nir': '0.6', 'red': '0.2'})
        self.assertEqual(res_ndvi.status_code, 200)
        self.assertEqual(res_ndvi.json()['ndvi'], 0.5)

        res_ndwi = self.client.get('/api/ndwi/', {'green': '0.4', 'nir': '0.1'})
        self.assertEqual(res_ndwi.status_code, 200)
        self.assertEqual(res_ndwi.json()['ndwi'], 0.6)
