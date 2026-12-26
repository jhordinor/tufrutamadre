import tempfile
import unittest
from pathlib import Path
from app import create_app

class BrandTest(unittest.TestCase):
    def test_public_share_metadata_and_icon_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app({"TESTING":True,"DATABASE":str(Path(tmp)/"db.sqlite3"),
                           "SECRET_KEY":"test-only","ADMIN_PASSWORD":"test-admin123",
                           "PUBLIC_URL":"https://tufrutamadre.onrender.com"})
            client=app.test_client()
            page=client.get("/").get_data(as_text=True)
            self.assertIn('property="og:title" content="Tu Fruta Madre · Juguería"',page)
            self.assertIn('property="og:url" content="https://tufrutamadre.onrender.com/"',page)
            self.assertIn('property="og:image" content="https://tufrutamadre.onrender.com/static/images/compartir-v5.jpg"',page)
            self.assertIn('property="og:image:secure_url"',page)
            self.assertIn('property="og:image:width" content="1200"',page)
            self.assertIn('property="og:image:height" content="630"',page)
            self.assertIn('sizes="32x32" href="/static/images/logo-v5-32.png"',page)
            self.assertIn('sizes="192x192" href="/static/images/logo-v5-192.png"',page)
            self.assertIn('rel="apple-touch-icon"',page)
            for name,mime in (("compartir-v5.jpg","image/jpeg"),("logo-v5-32.png","image/png"),
                              ("logo-v5-192.png","image/png"),("apple-touch-v5.png","image/png")):
                asset=client.get("/static/images/"+name)
                self.assertEqual(asset.status_code,200)
                self.assertEqual(asset.mimetype,mime)
                self.assertGreater(len(asset.data),100)
                asset.close()
            icon=client.get("/favicon.ico",follow_redirects=True)
            self.assertEqual(icon.status_code,200)
            self.assertEqual(icon.mimetype,"image/png")
            icon.close()
            admin=client.get("/admin/login").get_data(as_text=True)
            self.assertIn('rel="icon"',admin)
            self.assertNotIn('property="og:image"',admin)

if __name__=="__main__":
    unittest.main()
