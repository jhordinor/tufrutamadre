import os
import re
import secrets
import sqlite3
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import quote, urlsplit

from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE = Path(__file__).resolve().parent
# Perú mantiene UTC-5; evita requerir tzdata adicional en Windows.
PERU_TZ = timezone(timedelta(hours=-5))
PERIODS = {"today": "Hoy", "week": "Últimos 7 días", "month": "Este mes", "all": "Todo"}
STATUSES = {"pending": "Pendiente", "confirmed": "Venta confirmada", "cancelled": "Anulado"}
CATEGORIES = {
    "naturales": ("Jugos naturales", "🍊"),
    "especiales": ("Jugos especiales", "🍓"),
    "sandwiches": ("Panes y sándwiches", "🥪"),
    "infusiones": ("Infusiones", "🍵"),
    "calientes": ("Calientes", "☕"),
    "postres": ("Postres", "🍰"),
    "bebidas": ("Bebidas", "🥤"),
}
MENU = {
    "naturales": ["Jugo de papaya", "Jugo surtido", "Jugo de manzana", "Jugo de piña", "Jugo de naranja"],
    "especiales": ["Manzana con leche", "Papaya con leche", "Fresa con leche", "Plátano con leche", "Malta especial"],
    "sandwiches": ["Pan con pollo", "Pan con palta", "Pan con queso", "Pan con omelette", "Pan con salchicha",
                  "Pan con tortilla", "Pan con carne", "Pan con lomo", "Pan con aceituna", "Pan con jamonada",
                  "Pan con chicharrón", "Pan con papas arrebozadas", "Triple"],
    "infusiones": ["Té de anís", "Té de manzanilla", "Té frío mix"],
    "calientes": ["Avena", "Café", "Quinua", "Café con leche", "Maca", "Chapó"],
    "postres": ["Queque", "Flan", "Gelatina"],
    "bebidas": ["Inca Kola", "Coca-Cola", "Sporade", "Agua mineral", "Guaranita"],
}

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(DATABASE=os.getenv("DATABASE_PATH") or str(BASE / "instance" / "tienda.sqlite3"),
                      SECRET_KEY=os.getenv("SECRET_KEY"),
                      PUBLIC_URL=(os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/"),
                      SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
                      MAX_CONTENT_LENGTH=256 * 1024,
                      ADMIN_PASSWORD=os.getenv("ADMIN_PASSWORD"),
                      WHATSAPP_NUMBER=os.getenv("WHATSAPP_NUMBER", ""))
    if test_config:
        app.config.update(test_config)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"], timeout=10)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys=ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_error=None):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    def setting(key, default=""):
        row = db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(key, value):
        db().execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def valid_phone(value):
        return bool(re.fullmatch(r"[1-9][0-9]{7,14}", value))

    def init_db():
        conn = db()
        conn.executescript("""
          CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL, name TEXT NOT NULL,
            price_cents INTEGER CHECK(price_cents IS NULL OR price_cents >= 0),
            available INTEGER NOT NULL DEFAULT 1 CHECK(available IN (0,1)),
            UNIQUE(category, name)
          );
          CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS sales_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','confirmed','cancelled')),
            source TEXT NOT NULL DEFAULT 'web' CHECK(source IN ('web','counter')),
            mode TEXT NOT NULL CHECK(mode IN ('retiro','delivery')),
            customer TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            confirmed_at TEXT,
            cancelled_at TEXT,
            delivery_cents INTEGER CHECK(delivery_cents IS NULL OR delivery_cents >= 0)
          );
          CREATE TABLE IF NOT EXISTS sales_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL REFERENCES sales_orders(id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES products(id),
            product_name TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 99),
            quoted_price_cents INTEGER CHECK(quoted_price_cents IS NULL OR quoted_price_cents >= 0),
            sold_price_cents INTEGER CHECK(sold_price_cents IS NULL OR sold_price_cents >= 0),
            UNIQUE(order_id,product_id)
          );
          CREATE INDEX IF NOT EXISTS idx_sales_status_date ON sales_orders(status,confirmed_at);
          CREATE INDEX IF NOT EXISTS idx_sales_status_created ON sales_orders(status,created_at);
          CREATE INDEX IF NOT EXISTS idx_sales_items_order ON sales_items(order_id);
        """)
        conn.execute("BEGIN IMMEDIATE")
        if not setting("initialized"):
            conn.executemany("INSERT OR IGNORE INTO products(category,name) VALUES(?,?)",
                             [(category, name) for category, names in MENU.items() for name in names])
            conn.execute("INSERT INTO settings VALUES('initialized','1')")
        if not setting("session_secret"):
            set_setting("session_secret", secrets.token_hex(32))
        if not setting("admin_hash"):
            password = app.config["ADMIN_PASSWORD"] or secrets.token_urlsafe(12)
            if len(password) < 8:
                raise RuntimeError("ADMIN_PASSWORD debe tener mínimo 8 caracteres.")
            set_setting("admin_hash", generate_password_hash(password))
            if not app.config["ADMIN_PASSWORD"]:
                print("\nADMINISTRADOR: usuario admin | contraseña inicial:", password,
                      "\nGuárdala para ingresar a /admin. Puedes cambiarla con flask --app app cambiar-clave.\n", flush=True)
        if app.config["WHATSAPP_NUMBER"] and not setting("whatsapp"):
            phone = re.sub(r"[+\s()-]", "", app.config["WHATSAPP_NUMBER"])
            if valid_phone(phone):
                set_setting("whatsapp", phone)
        conn.commit()
        if not app.config["SECRET_KEY"]:
            app.config["SECRET_KEY"] = setting("session_secret")

    with app.app_context():
        init_db()

    def csrf():
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_urlsafe(32)
        return session["_csrf"]

    @app.context_processor
    def global_vars():
        return dict(csrf_token=csrf(), categories=CATEGORIES, money=format_money, order_code=order_code, local_date=local_date, statuses=STATUSES, periods=PERIODS)

    @app.before_request
    def protect_csrf():
        if request.method == "POST":
            expected = session.get("_csrf", "")
            token = request.headers.get("X-CSRF-Token") or request.form.get("_csrf", "")
            if not expected or not secrets.compare_digest(expected, token):
                if request.path.startswith("/api/"):
                    return jsonify(error="Sesión vencida. Recarga la página e inténtalo otra vez."), 403
                abort(403)

    def admin_required(view):
        @wraps(view)
        def decorated(*args, **kwargs):
            if not session.get("admin"):
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return decorated

    def products():
        return [dict(row) for row in db().execute("SELECT id,category,name,price_cents,available FROM products ORDER BY id")]

    @app.get("/")
    def home():
        public_url = app.config["PUBLIC_URL"] or request.url_root.rstrip("/")
        share_image_url = public_url + url_for("static", filename="images/compartir-v5.jpg")
        return render_template("index.html", products=products(), whatsapp=bool(setting("whatsapp")),
                               public_url=public_url, share_image_url=share_image_url)

    @app.get("/favicon.ico")
    def favicon():
        return redirect(url_for("static", filename="images/logo-v5-32.png"), code=302)

    @app.get("/api/menu")
    def menu():
        response = jsonify(products=products(), whatsapp=bool(setting("whatsapp")))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/pedido")
    def order():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Pedido inválido."), 400
        items = data.get("items")
        if not isinstance(items, list) or not items or len(items) > 100:
            return jsonify(error="Agrega al menos un producto."), 400
        phone = setting("whatsapp")
        if not valid_phone(phone):
            return jsonify(error="El negocio aún no ha configurado su WhatsApp. Intenta más tarde."), 503
        catalog = {p["id"]: p for p in products()}
        lines = ["*TU FRUTA MADRE*", "_Juguería | Pedido desde la carta digital_", "",
                 "¡Hola! Me gustaría realizar el siguiente pedido.", "", "*DETALLE DEL PEDIDO*"]
        total = 0
        item_count = 0
        unknown = False
        seen = set()
        sale_items = []
        for item in items:
            if not isinstance(item, dict):
                return jsonify(error="Producto inválido."), 400
            pid, qty = item.get("id"), item.get("quantity")
            if type(pid) is not int or type(qty) is not int or not 1 <= qty <= 99 or pid in seen:
                return jsonify(error="Cantidad o producto inválido."), 400
            seen.add(pid)
            product = catalog.get(pid)
            if not product or not product["available"]:
                return jsonify(error="Hay productos que ya no están disponibles. Revisa tu carrito."), 409
            price = product["price_cents"]
            item_count += qty
            name = " ".join(product["name"].split())
            sale_items.append((pid,name,qty,price))
            if price is None:
                unknown = True
                lines.append(f"- {qty} x {name} — _Precio por confirmar_")
            else:
                total += price * qty
                lines.append(f"- {qty} x {name} — *{format_money(price * qty)}*")
                if qty > 1:
                    lines.append(f"  {format_money(price)} por unidad")
        def clean(field, max_len):
            value = data.get(field, "")
            return " ".join(value.split())[:max_len] if isinstance(value, str) else ""
        customer, address, notes = clean("name", 100), clean("address", 250), clean("notes", 350)
        mode = data.get("mode")
        if mode not in ("retiro", "delivery"):
            return jsonify(error="Elige cómo recibirás tu pedido."), 400
        maps_url = ""
        if mode == "delivery":
            location = data.get("location")
            manual_link = data.get("map_link", "")
            if location is not None:
                if not isinstance(location, dict):
                    return jsonify(error="Ubicación GPS inválida. Vuelve a capturarla."), 400
                lat, lng = location.get("lat"), location.get("lng")
                if (type(lat) not in (int, float) or type(lng) not in (int, float)
                        or not -90 <= lat <= 90 or not -180 <= lng <= 180):
                    return jsonify(error="Ubicación GPS inválida. Vuelve a capturarla."), 400
                maps_url = f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lng:.6f}"
            if manual_link:
                if not valid_maps_link(manual_link):
                    return jsonify(error="Pega un enlace válido de Google Maps."), 400
                if maps_url:
                    return jsonify(error="Elige una sola ubicación: GPS o enlace de Google Maps."), 400
                maps_url = manual_link.strip()
            if not address and not maps_url:
                return jsonify(error="Escribe una dirección o comparte tu ubicación para el delivery."), 400
        lines.extend(["", "*RESUMEN DEL PEDIDO*", f"Cantidad total: {item_count} {'unidad' if item_count == 1 else 'unidades'}"])
        if unknown:
            if total:
                lines.append(f"Subtotal con precio definido: {format_money(total)}")
            lines.append("*Subtotal de productos: Por confirmar*")
        else:
            lines.append(f"*Subtotal de productos: {format_money(total)}*")
        if mode == "delivery":
            lines.extend(["Delivery: *Por confirmar*",
                          "_El costo del delivery depende de la ubicación y será confirmado por privado._",
                          "*Total final: Por confirmar*"])
        elif unknown:
            lines.append("*Total final: Por confirmar*")
        else:
            lines.append(f"*Total del pedido: {format_money(total)}*")

        lines.extend(["", "*DATOS DEL CLIENTE*", f"Modalidad: {'Delivery a domicilio' if mode == 'delivery' else 'Recojo en tienda'}"])
        if customer:
            lines.append("Nombre: " + customer)
        if mode == "delivery" and address:
            lines.append("Dirección / referencia: " + address)
        if notes:
            lines.append("Observaciones: " + notes)
        if mode == "delivery" and maps_url:
            lines.extend(["", "*UBICACIÓN EN GOOGLE MAPS*", maps_url])
        lines.extend(["", "¡Gracias! Quedo a la espera de la confirmación de mi pedido."])
        # Preparar WhatsApp no prueba que el mensaje se haya enviado ni que haya una venta.
        # Guarda una solicitud pendiente y solo suma a ventas cuando el administrador confirma.
        order_id = save_sale(sale_items, mode, customer)
        code = order_code(order_id)
        lines.insert(2, f"*Pedido: {code}*")
        message = "\n".join(lines)
        return jsonify(url=f"https://wa.me/{phone}?text={quote(message, safe='')}", message=message, order_code=code)

    def save_sale(items, mode, customer="", source="web", confirmed=False):
        when = utc_now()
        conn = db()
        with conn:
            cursor = conn.execute(
                "INSERT INTO sales_orders(status,source,mode,customer,created_at,confirmed_at) VALUES(?,?,?,?,?,?)",
                ("confirmed" if confirmed else "pending", source, mode, customer, when, when if confirmed else None))
            order_id = cursor.lastrowid
            conn.executemany(
                """INSERT INTO sales_items(order_id,product_id,product_name,quantity,quoted_price_cents,sold_price_cents)
                   VALUES(?,?,?,?,?,?)""",
                [(order_id, pid, name, qty, price, price if confirmed else None) for pid,name,qty,price in items])
        return order_id

    def sales_summary(period):
        since, until = period_bounds(period)
        condition = "o.status='confirmed'"
        params = []
        if since:
            condition += " AND o.confirmed_at >= ? AND o.confirmed_at < ?"
            params.extend((since, until))
        summary = dict(db().execute(
            f"""SELECT COUNT(DISTINCT o.id) AS sales, COALESCE(SUM(i.quantity),0) AS units,
                       COALESCE(SUM(i.quantity*i.sold_price_cents),0) AS revenue
                FROM sales_orders o JOIN sales_items i ON i.order_id=o.id WHERE {condition}""", params).fetchone())
        ranks = [dict(r) for r in db().execute(
            f"""SELECT i.product_id, MAX(i.product_name) AS name, SUM(i.quantity) AS units,
                       SUM(i.quantity*i.sold_price_cents) AS revenue
                FROM sales_orders o JOIN sales_items i ON i.order_id=o.id WHERE {condition}
                GROUP BY i.product_id ORDER BY units DESC, revenue DESC, name ASC LIMIT 10""", params)]
        maximum = ranks[0]["units"] if ranks else 1
        for product in ranks:
            product["bar"] = round(100 * product["units"] / maximum, 1)
        summary["rank"] = ranks
        summary["pending"] = db().execute("SELECT COUNT(*) FROM sales_orders WHERE status='pending'").fetchone()[0]
        return summary

    def sale_detail(order_id):
        order = db().execute("SELECT * FROM sales_orders WHERE id=?", (order_id,)).fetchone()
        if not order:
            abort(404)
        items = [dict(row) for row in db().execute(
            "SELECT * FROM sales_items WHERE order_id=? ORDER BY id", (order_id,))]
        key = "sold_price_cents" if order["confirmed_at"] else "quoted_price_cents"
        total = sum(item["quantity"] * item[key] for item in items if item[key] is not None)
        unknown = any(item[key] is None for item in items)
        return order, items, total, unknown

    @app.get("/admin/ventas")
    @admin_required
    def sales():
        period = request.args.get("period", "month")
        if period not in PERIODS:
            period = "month"
        state = request.args.get("status", "all")
        if state not in (*STATUSES, "all"):
            state = "all"
        query = request.args.get("q", "").strip()[:100]
        page = max(1, request.args.get("page", 1, type=int) or 1)
        clauses, params = [], []
        if state != "all":
            clauses.append("o.status=?")
            params.append(state)
        if query:
            code = re.fullmatch(r"(?:TFM-)?(\d+)", query, re.IGNORECASE)
            if code and len(code.group(1)) <= 18:
                clauses.append("(o.id=? OR o.customer LIKE ?)")
                params.extend((int(code.group(1)), f"%{query}%"))
            else:
                clauses.append("o.customer LIKE ?")
                params.append(f"%{query}%")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        count = db().execute("SELECT COUNT(*) FROM sales_orders o" + where, params).fetchone()[0]
        pages = max(1, (count + 24) // 25)
        page = min(page, pages)
        orders = [dict(row) for row in db().execute(
            """SELECT o.*, COALESCE(SUM(i.quantity),0) AS units,
                 SUM(CASE WHEN o.confirmed_at IS NOT NULL THEN i.sold_price_cents*i.quantity
                      ELSE i.quoted_price_cents*i.quantity END) AS total,
                 SUM(CASE WHEN (CASE WHEN o.confirmed_at IS NOT NULL THEN i.sold_price_cents
                                   ELSE i.quoted_price_cents END) IS NULL THEN 1 ELSE 0 END) AS unknown
                 FROM sales_orders o JOIN sales_items i ON i.order_id=o.id""" + where +
                 " GROUP BY o.id ORDER BY o.id DESC LIMIT 25 OFFSET ?", [*params, (page-1)*25])]
        return render_template("sales.html", summary=sales_summary(period), period=period, state=state,
                               query=query, orders=orders, page=page, pages=pages, count=count)

    @app.get("/admin/ventas/<int:order_id>")
    @admin_required
    def sales_detail(order_id):
        sale, items, total, unknown = sale_detail(order_id)
        return render_template("sales_detail.html", sale=sale, items=items, total=total, unknown=unknown)

    @app.post("/admin/ventas/<int:order_id>/confirmar")
    @admin_required
    def confirm_sale(order_id):
        conn = db()
        try:
            # Bloquea la transición para evitar confirmaciones simultáneas.
            conn.execute("BEGIN IMMEDIATE")
            sale, items, _, _ = sale_detail(order_id)
            if sale["status"] != "pending":
                raise ValueError("Este pedido ya fue procesado.")
            if not items:
                raise ValueError("No hay productos para confirmar.")
            # No aceptar un importe desconocido como cero: registrar el precio real.
            for item in items:
                price = parse_price(request.form.get(f"price_{item['id']}", ""))
                if price is None:
                    raise ValueError(f"Indica el precio real de {item['product_name']} antes de confirmar.")
                conn.execute("UPDATE sales_items SET sold_price_cents=? WHERE id=?", (price, item["id"]))
            shipping = parse_price(request.form.get("delivery_fee", "")) if sale["mode"] == "delivery" else None
            conn.execute("UPDATE sales_orders SET status='confirmed',confirmed_at=?,delivery_cents=? WHERE id=?",
                         (utc_now(), shipping, order_id))
            conn.commit()
            flash("Venta confirmada. El ranking se ha actualizado.", "success")
        except ValueError as error:
            conn.rollback()
            flash(str(error), "error")
        return redirect(url_for("sales_detail", order_id=order_id))

    @app.post("/admin/ventas/<int:order_id>/anular")
    @admin_required
    def cancel_sale(order_id):
        conn = db()
        with conn:
            cursor = conn.execute("UPDATE sales_orders SET status='cancelled',cancelled_at=? WHERE id=? AND status IN ('pending','confirmed')",
                                  (utc_now(), order_id))
            if cursor.rowcount == 0:
                flash("El pedido no existe o ya está anulado.", "error")
            else:
                flash("Pedido anulado. No se contabiliza en el ranking.", "success")
        return redirect(url_for("sales_detail", order_id=order_id))

    @app.route("/admin/ventas/mostrador", methods=["GET","POST"])
    @admin_required
    def counter_sale():
        if request.method == "POST":
            ids = request.form.getlist("product_id")
            quantities = request.form.getlist("quantity")
            prices = request.form.getlist("price")
            try:
                if not 1 <= len(ids) <= 40 or len(ids) != len(quantities) or len(ids) != len(prices):
                    raise ValueError("Agrega entre 1 y 40 productos válidos.")
                catalog = {p["id"]:p for p in products()}
                items, seen = [], set()
                for raw_id, raw_qty, raw_price in zip(ids, quantities, prices):
                    if not re.fullmatch(r"\d{1,10}", raw_id) or not re.fullmatch(r"\d{1,2}", raw_qty):
                        raise ValueError("Selecciona un producto y una cantidad válida.")
                    pid, qty = int(raw_id), int(raw_qty)
                    if pid not in catalog or not 1 <= qty <= 99 or pid in seen:
                        raise ValueError("Cada producto debe aparecer una sola vez; suma su cantidad.")
                    seen.add(pid)
                    price = parse_price(raw_price)
                    if price is None:
                        raise ValueError("Indica el precio unitario de todos los productos.")
                    items.append((pid, catalog[pid]["name"], qty, price))
                customer = " ".join(request.form.get("customer", "").split())[:100]
                order_id = save_sale(items, "retiro", customer, source="counter", confirmed=True)
                flash("Venta de mostrador registrada.", "success")
                return redirect(url_for("sales_detail", order_id=order_id))
            except ValueError as error:
                flash(str(error), "error")
        return render_template("counter_sale.html", products=products())

    @app.route("/admin/login", methods=["GET", "POST"])
    def login():
        if session.get("admin"):
            return redirect(url_for("admin"))
        if request.method == "POST":
            if request.form.get("username", "").strip() == "admin" and check_password_hash(setting("admin_hash"), request.form.get("password", "")):
                session.clear()
                session["admin"] = True
                return redirect(url_for("admin"))
            flash("Usuario o contraseña incorrectos.", "error")
        return render_template("login.html")

    @app.get("/admin")
    @admin_required
    def admin():
        return render_template("admin.html", products=products(), whatsapp=setting("whatsapp"), summary=sales_summary("month"))

    @app.post("/admin/productos/<int:pid>")
    @admin_required
    def update_product(pid):
        product = db().execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        if not product:
            abort(404)
        try:
            price = parse_price(request.form.get("price", ""))
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("admin") + f"#product-{pid}")
        db().execute("UPDATE products SET price_cents=?, available=? WHERE id=?", (price, int(request.form.get("available") == "1"), pid))
        db().commit()
        flash(f"{product['name']} actualizado.", "success")
        return redirect(url_for("admin") + f"#product-{pid}")

    @app.post("/admin/productos/nuevo")
    @admin_required
    def new_product():
        name = request.form.get("name", "").strip()[:120]
        category = request.form.get("category", "")
        try:
            price = parse_price(request.form.get("price", ""))
            if not name or category not in CATEGORIES:
                raise ValueError("Ingresa un nombre y categoría válidos.")
            db().execute("INSERT INTO products(category,name,price_cents,available) VALUES(?,?,?,?)",
                        (category, name, price, int(request.form.get("available") == "1")))
            db().commit()
            flash("Producto agregado.", "success")
        except (ValueError, sqlite3.IntegrityError) as error:
            flash("El producto ya existe." if isinstance(error, sqlite3.IntegrityError) else str(error), "error")
        return redirect(url_for("admin") + "#nuevo")

    @app.post("/admin/configuracion")
    @admin_required
    def config():
        phone = re.sub(r"[+\s()-]", "", request.form.get("whatsapp", ""))
        if phone and not valid_phone(phone):
            flash("Ingresa el número completo con código de país, por ejemplo 51 seguido de 9 dígitos para Perú.", "error")
        else:
            set_setting("whatsapp", phone)
            db().commit()
            flash("WhatsApp configurado." if phone else "WhatsApp desactivado.", "success")
        return redirect(url_for("admin") + "#config")

    @app.post("/admin/salir")
    @admin_required
    def logout():
        session.clear()
        return redirect(url_for("home"))

    @app.cli.command("cambiar-clave")
    def change_password():
        import click
        password = click.prompt("Nueva contraseña de administrador", hide_input=True, confirmation_prompt=True)
        if len(password) < 8:
            raise click.ClickException("Usa al menos 8 caracteres.")
        set_setting("admin_hash", generate_password_hash(password))
        db().commit()
        click.echo("Contraseña actualizada.")

    return app


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def period_bounds(period):
    if period == "all":
        return None, None
    now = datetime.now(PERU_TZ)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "today":
        start = today
    elif period == "week":
        start = today - timedelta(days=6)
    else:
        start = today.replace(day=1)
    end = today + timedelta(days=1)
    return tuple(value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ") for value in (start,end))


def order_code(order_id):
    return f"TFM-{order_id:06d}"


def local_date(value):
    if not value:
        return "—"
    return datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(PERU_TZ).strftime("%d/%m/%Y %H:%M")


def format_money(cents):
    return f"S/ {cents // 100}.{cents % 100:02d}"


def valid_maps_link(value):
    if not isinstance(value, str):
        return False
    value = value.strip()
    if not value or len(value) > 1500 or any(ch.isspace() or ord(ch) < 32 for ch in value):
        return False
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        if (parsed.scheme != "https" or not host or parsed.username is not None
                or parsed.password is not None or parsed.port not in (None, 443)
                or "\\" in value):
            return False
        if host == "maps.app.goo.gl":
            return bool(re.fullmatch(r"/[A-Za-z0-9_-]+/?", parsed.path))
        if host == "goo.gl":
            return bool(re.fullmatch(r"/maps/[A-Za-z0-9_-]+/?", parsed.path))
        if host in ("maps.google.com", "maps.google.com.pe"):
            return parsed.path in ("", "/") and bool(parsed.query) or parsed.path.startswith("/maps")
        if host in ("www.google.com", "google.com", "www.google.com.pe", "google.com.pe"):
            return parsed.path == "/maps" or parsed.path.startswith("/maps/")
    except ValueError:
        return False
    return False


def parse_price(raw):
    raw = raw.strip().replace(",", ".")
    if not raw:
        return None
    if not re.fullmatch(r"\d{1,5}(?:\.\d{1,2})?", raw):
        raise ValueError("Precio inválido. Escribe un importe con máximo dos decimales.")
    try:
        value = Decimal(raw)
        return int(value * 100)
    except InvalidOperation:
        raise ValueError("Precio inválido.")


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
