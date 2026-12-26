import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from app import create_app, period_bounds

class SalesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name)/"tienda.sqlite3")
        self.app = create_app({"TESTING":True,"DATABASE":self.path,"SECRET_KEY":"test-sales-only",
                               "ADMIN_PASSWORD":"prueba12345","WHATSAPP_NUMBER":"51900000000"})
        self.customer = self.app.test_client()
        self.customer.get("/")
        with self.customer.session_transaction() as sess:
            self.customer_csrf = sess["_csrf"]
        self.admin = self.app.test_client()
        self.admin.get("/admin/login")
        with self.admin.session_transaction() as sess:
            token = sess["_csrf"]
        self.admin.post("/admin/login",data={"_csrf":token,"username":"admin","password":"prueba12345"},follow_redirects=True)
        with self.admin.session_transaction() as sess:
            self.admin_csrf = sess["_csrf"]
        self.admin.post("/admin/productos/1",data={"_csrf":self.admin_csrf,"price":"5.00","available":"1"})
        self.admin.post("/admin/productos/2",data={"_csrf":self.admin_csrf,"price":"4.50","available":"1"})

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self, items, **kwargs):
        r=self.customer.post("/api/pedido",json={"items":items,"mode":"retiro","name":"Prueba",**kwargs},
                             headers={"X-CSRF-Token":self.customer_csrf})
        self.assertEqual(r.status_code,200)
        code=r.json["order_code"]
        self.assertIn(code,parse_qs(urlparse(r.json["url"]).query)["text"][0])
        return int(code.split("-")[1])

    def confirm(self,order_id,prices=None):
        with sqlite3.connect(self.path) as conn:
            items=conn.execute("SELECT id,quoted_price_cents FROM sales_items WHERE order_id=? ORDER BY id",(order_id,)).fetchall()
        fields={"_csrf":self.admin_csrf}
        for index,(iid,cents) in enumerate(items):
            fields[f"price_{iid}"]=prices[index] if prices is not None else (f"{cents/100:.2f}" if cents is not None else "")
        return self.admin.post(f"/admin/ventas/{order_id}/confirmar",data=fields,follow_redirects=True)

    def stat_page(self,period="all"):
        response=self.admin.get(f"/admin/ventas?period={period}")
        self.assertEqual(response.status_code,200)
        return response.get_data(as_text=True)

    def test_pending_not_counted_then_rank_and_revenue(self):
        a=self.prepare([{"id":1,"quantity":3},{"id":2,"quantity":1}])
        b=self.prepare([{"id":2,"quantity":5}])
        pending=self.stat_page()
        self.assertIn('data-stat="sales">0<',pending)
        self.assertIn('data-stat="pending">2<',pending)
        self.assertNotIn('data-product="Jugo de papaya"',pending)
        self.assertEqual(self.confirm(a).status_code,200)
        self.assertEqual(self.confirm(b).status_code,200)
        confirmed=self.stat_page()
        self.assertIn('data-stat="sales">2<',confirmed)
        self.assertIn('data-stat="units">9<',confirmed)
        self.assertIn('data-stat="revenue">S/ 42.00<',confirmed)
        self.assertIn('data-stat="pending">0<',confirmed)
        self.assertLess(confirmed.index('data-product="Jugo surtido"'),confirmed.index('data-product="Jugo de papaya"'))
        self.assertIn('data-product="Jugo surtido" data-units="6"',confirmed)

    def test_price_snapshot_and_double_confirmation(self):
        order_id=self.prepare([{"id":1,"quantity":2}])
        self.admin.post("/admin/productos/1",data={"_csrf":self.admin_csrf,"price":"9.00","available":"1"})
        self.confirm(order_id)
        self.confirm(order_id,["99.00"])
        self.assertIn('data-stat="revenue">S/ 10.00<',self.stat_page())
        self.assertIn('data-stat="sales">1<',self.stat_page())

    def test_annul_confirmed_and_pending(self):
        a=self.prepare([{"id":1,"quantity":2}])
        b=self.prepare([{"id":2,"quantity":3}])
        self.confirm(a)
        for order_id in (a,b):
            r=self.admin.post(f"/admin/ventas/{order_id}/anular",data={"_csrf":self.admin_csrf},follow_redirects=True)
            self.assertIn("Anulado",r.get_data(as_text=True))
        self.assertIn('data-stat="sales">0<',self.stat_page())
        self.assertIn('data-stat="pending">0<',self.stat_page())

    def test_unknown_price_requires_actual_amount_and_privacy(self):
        order_id=self.prepare([{"id":3,"quantity":2}],mode="delivery",address="dirección de prueba",
                              location={"lat":1.25,"lng":2.23},notes="sin hielo")
        response=self.confirm(order_id,[""])
        self.assertIn("Indica el precio real",response.get_data(as_text=True))
        self.assertIn('data-stat="pending">1<',self.stat_page())
        self.confirm(order_id,["3.75"])
        self.assertIn('data-stat="revenue">S/ 7.50<',self.stat_page())
        with sqlite3.connect(self.path) as conn:
            row=conn.execute("SELECT * FROM sales_orders WHERE id=?",(order_id,)).fetchone()
        self.assertNotIn("1.25",str(row))
        self.assertNotIn("dirección de prueba",str(row))

    def test_counter_sale_and_filters(self):
        result=self.admin.post("/admin/ventas/mostrador",data={"_csrf":self.admin_csrf,
                       "product_id":["1","2"],"quantity":["2","1"],"price":["6.00","4.50"],"customer":"Mostrador"},follow_redirects=True)
        self.assertEqual(result.status_code,200)
        self.assertIn("Venta de mostrador registrada",result.get_data(as_text=True))
        self.assertIn('data-stat="revenue">S/ 16.50<',self.stat_page("today"))
        self.assertIn('data-stat="revenue">S/ 16.50<',self.stat_page("week"))
        self.assertIn('data-stat="revenue">S/ 16.50<',self.stat_page("month"))
        result=self.admin.get("/admin/ventas?status=confirmed&q=TFM-000001")
        self.assertIn("TFM-000001",result.get_data(as_text=True))
        result=self.admin.get("/admin/ventas?status=pending")
        self.assertNotIn("TFM-000001</strong>",result.get_data(as_text=True))

    def test_date_filter_excludes_old_sales(self):
        order_id=self.prepare([{"id":1,"quantity":2}])
        self.confirm(order_id)
        with sqlite3.connect(self.path) as conn:
            conn.execute("UPDATE sales_orders SET confirmed_at='2020-01-01T00:00:00.000000Z' WHERE id=?",(order_id,))
        self.assertIn('data-stat="sales">0<',self.stat_page("today"))
        self.assertIn('data-stat="sales">0<',self.stat_page("month"))
        self.assertIn('data-stat="sales">1<',self.stat_page("all"))

    def test_protected_sales_routes_and_unauthorized_confirm(self):
        order_id=self.prepare([{"id":1,"quantity":1}])
        self.assertEqual(self.customer.get("/admin/ventas").status_code,302)
        self.assertEqual(self.customer.get(f"/admin/ventas/{order_id}").status_code,302)
        response=self.customer.post(f"/admin/ventas/{order_id}/confirmar",data={"_csrf":self.customer_csrf})
        self.assertEqual(response.status_code,302)
        self.assertIn('data-stat="pending">1<',self.stat_page())
        self.assertEqual(self.admin.post(f"/admin/ventas/{order_id}/confirmar").status_code,403)

    def test_additive_migration_preserves_catalog_and_settings(self):
        # Simular una base anterior quitando solo las tablas nuevas de una copia de prueba.
        with sqlite3.connect(self.path) as conn:
            conn.execute("DROP TABLE sales_items")
            conn.execute("DROP TABLE sales_orders")
        migrated=create_app({"TESTING":True,"DATABASE":self.path,"SECRET_KEY":"test-sales-only","ADMIN_PASSWORD":"different123"})
        self.assertEqual(migrated.test_client().get("/api/menu").json["products"][0]["price_cents"],500)
        self.assertTrue(migrated.test_client().get("/api/menu").json["whatsapp"])
        with sqlite3.connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sales_orders").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM products").fetchone()[0],40)

if __name__=="__main__":
    unittest.main()
