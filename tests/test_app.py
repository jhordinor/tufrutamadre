import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from app import create_app, MENU

class StoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING":True,"DATABASE":str(Path(self.temp.name)/"test.sqlite3"),
                               "SECRET_KEY":"test-only","ADMIN_PASSWORD":"clave-test123",
                               "WHATSAPP_NUMBER":"51900000000"})
        self.client = self.app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as sess:
            self.csrf = sess["_csrf"]

    def tearDown(self):
        self.temp.cleanup()

    def login(self):
        response=self.client.post("/admin/login",data={"_csrf":self.csrf,"username":"admin","password":"clave-test123"},follow_redirects=True)
        self.assertEqual(response.status_code,200)
        with self.client.session_transaction() as sess:
            self.csrf=sess["_csrf"]

    def order(self,items,**kwargs):
        return self.client.post("/api/pedido",json={"items":items,"mode":"retiro",**kwargs},headers={"X-CSRF-Token":self.csrf})

    def test_catalog(self):
        self.assertEqual(self.client.get("/").status_code,200)
        response=self.client.get("/api/menu").json
        self.assertEqual(len(response["products"]),40)
        self.assertTrue(all(p["price_cents"] is None for p in response["products"]))
        self.assertEqual(len(MENU),7)

    def test_order_whatsapp(self):
        result=self.order([{"id":1,"quantity":2}])
        self.assertEqual(result.status_code,200)
        url=urlparse(result.json["url"])
        self.assertEqual(url.netloc,"wa.me")
        self.assertEqual(url.path,"/51900000000")
        self.assertIn("2 x Jugo de papaya",parse_qs(url.query)["text"][0])
        self.assertIn("*Total final: Por confirmar*",result.json["message"])

    def test_update_stock_and_price(self):
        self.login()
        self.client.post("/admin/productos/1",data={"_csrf":self.csrf,"price":"6.50","available":"1"})
        result=self.order([{"id":1,"quantity":2}])
        self.assertIn("S/ 13.00",result.json["message"])
        self.client.post("/admin/productos/1",data={"_csrf":self.csrf,"price":"6.50"})
        self.assertEqual(self.order([{"id":1,"quantity":1}]).status_code,409)
        self.assertFalse(self.client.get("/api/menu").json["products"][0]["available"])

    def test_admin_protection_and_csrf(self):
        self.assertEqual(self.client.get("/admin").status_code,302)
        self.assertEqual(self.client.post("/api/pedido",json={}).status_code,403)
        self.assertEqual(self.client.post("/admin/productos/1",data={"_csrf":self.csrf,"price":"0"}).status_code,302)

    def test_invalid_and_delivery(self):
        self.assertEqual(self.order([{"id":1,"quantity":0}]).status_code,400)
        self.assertEqual(self.order([{"id":1,"quantity":1}],mode="delivery").status_code,400)
        result=self.order([{"id":1,"quantity":1}],mode="delivery",address="Av. Ejemplo 123",notes="Sin azúcar")
        self.assertEqual(result.status_code,200)
        self.assertIn("Av. Ejemplo 123",result.json["message"])
        self.assertIn("Sin azúcar",result.json["message"])

    def test_delivery_gps_without_address(self):
        result=self.order([{"id":1,"quantity":2}],mode="delivery",location={"lat":-8.123456,"lng":-74.123456})
        self.assertEqual(result.status_code,200)
        message=parse_qs(urlparse(result.json["url"]).query)["text"][0]
        self.assertIn("2 x Jugo de papaya",message)
        self.assertIn("https://www.google.com/maps/search/?api=1&query=-8.123456,-74.123456",message)

    def test_delivery_manual_maps_link(self):
        for url in ("https://maps.app.goo.gl/Example123", "https://www.google.com/maps/place/Example",
                    "https://maps.google.com/?q=-8.1,-74.1", "https://goo.gl/maps/Example123"):
            with self.subTest(url=url):
                result=self.order([{"id":1,"quantity":1}],mode="delivery",map_link=url)
                self.assertEqual(result.status_code,200)
                self.assertIn(url,result.json["message"])

    def test_delivery_reject_invalid_coords_and_links(self):
        for location in ({"lat":91,"lng":0},{"lat":0,"lng":181},{"lat":True,"lng":0},{"lat":"-8","lng":0},{"lat":float("nan"),"lng":0}):
            with self.subTest(location=location):
                self.assertEqual(self.order([{"id":1,"quantity":1}],mode="delivery",location=location).status_code,400)
        for url in ("https://example.com/maps","https://www.google.com.evil.test/maps","http://maps.app.goo.gl/Example",
                    "https://www.google.com@evil.test/maps","https://www.google.com/url?q=https://evil.test"):
            with self.subTest(url=url):
                self.assertEqual(self.order([{"id":1,"quantity":1}],mode="delivery",map_link=url).status_code,400)
        self.assertEqual(self.order([{"id":1,"quantity":1}],mode="delivery",location={"lat":0,"lng":0},
                                    map_link="https://maps.app.goo.gl/Example").status_code,400)

    def test_pickup_does_not_include_location(self):
        result=self.order([{"id":1,"quantity":1}],mode="retiro",address="Dirección privada",
                          location={"lat":-8.1,"lng":-74.1},map_link="https://maps.app.goo.gl/Example")
        self.assertEqual(result.status_code,200)
        self.assertNotIn("Dirección privada",result.json["message"])
        self.assertNotIn("Google Maps",result.json["message"])

    def test_formatted_delivery_cost_and_subtotal(self):
        self.login()
        self.client.post("/admin/productos/1",data={"_csrf":self.csrf,"price":"5.00","available":"1"})
        self.client.post("/admin/productos/2",data={"_csrf":self.csrf,"price":"6.50","available":"1"})
        result=self.order([{"id":1,"quantity":2},{"id":2,"quantity":1}],mode="delivery",name="Cliente de prueba",
                          address="Casa de prueba",map_link="https://maps.app.goo.gl/Example123",notes="Sin azúcar")
        self.assertEqual(result.status_code,200)
        message=result.json["message"]
        self.assertEqual(message,parse_qs(urlparse(result.json["url"]).query)["text"][0])
        for value in ("*TU FRUTA MADRE*","*DETALLE DEL PEDIDO*","- 2 x Jugo de papaya — *S/ 10.00*",
                      "S/ 5.00 por unidad","- 1 x Jugo surtido — *S/ 6.50*","Cantidad total: 3 unidades",
                      "*Subtotal de productos: S/ 16.50*","Delivery: *Por confirmar*",
                      "El costo del delivery depende de la ubicación y será confirmado por privado.",
                      "*Total final: Por confirmar*","Modalidad: Delivery a domicilio","Nombre: Cliente de prueba",
                      "Dirección / referencia: Casa de prueba","Observaciones: Sin azúcar",
                      "*UBICACIÓN EN GOOGLE MAPS*","https://maps.app.goo.gl/Example123"):
            self.assertIn(value,message)
        self.assertNotIn("�",message)
        self.assertLess(message.index("*RESUMEN DEL PEDIDO*"),message.index("*DATOS DEL CLIENTE*"))

    def test_formatted_pickup_no_delivery_fee(self):
        self.login()
        self.client.post("/admin/productos/1",data={"_csrf":self.csrf,"price":"5.00","available":"1"})
        message=self.order([{"id":1,"quantity":1}]).json["message"]
        self.assertIn("*Total del pedido: S/ 5.00*",message)
        self.assertIn("Modalidad: Recojo en tienda",message)
        self.assertNotIn("costo del delivery",message)
        self.assertNotIn("Total final: Por confirmar",message)

    def test_partial_product_prices(self):
        self.login()
        self.client.post("/admin/productos/1",data={"_csrf":self.csrf,"price":"5.00","available":"1"})
        message=self.order([{"id":1,"quantity":1},{"id":2,"quantity":1}],mode="delivery",address="Casa de prueba").json["message"]
        self.assertIn("Subtotal con precio definido: S/ 5.00",message)
        self.assertIn("*Subtotal de productos: Por confirmar*",message)
        self.assertIn("*Total final: Por confirmar*",message)

    def test_admin_configuration_and_new_product(self):
        self.login()
        self.client.post("/admin/productos/nuevo",data={"_csrf":self.csrf,"name":"Cremolada de mango","category":"especiales","price":"7.50","available":"1"})
        self.assertEqual(len(self.client.get("/api/menu").json["products"]),41)
        self.client.post("/admin/configuracion",data={"_csrf":self.csrf,"whatsapp":""})
        self.assertEqual(self.order([{"id":1,"quantity":1}]).status_code,503)
        self.client.post("/admin/configuracion",data={"_csrf":self.csrf,"whatsapp":"51900000001"})
        self.assertIn("51900000001",self.order([{"id":1,"quantity":1}]).json["url"])

    def test_persistence(self):
        self.login()
        self.client.post("/admin/productos/1",data={"_csrf":self.csrf,"price":"5.00"})
        second=create_app({"TESTING":True,"DATABASE":self.app.config["DATABASE"],"ADMIN_PASSWORD":"ignored-in-existing-db"})
        self.assertEqual(second.test_client().get("/api/menu").json["products"][0]["price_cents"],500)
        self.assertFalse(second.test_client().get("/api/menu").json["products"][0]["available"])

if __name__=="__main__":
    unittest.main()
