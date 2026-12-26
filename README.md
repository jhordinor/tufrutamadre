# Tu Fruta Madre — Juguería web

Aplicación original en Python + Flask, HTML, CSS, JavaScript y SQLite. La carta
inicial contiene los 40 productos de las imágenes suministradas. No se inventaron
precios ni un número de WhatsApp: puedes configurarlos en el panel.

## 1. Ejecutar en Windows (PowerShell)

Extrae el ZIP y abre una terminal en la carpeta `tufrutamadre`.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

También puedes usar `INICIAR.bat` (requiere Python instalado y conexión para la primera instalación).

- Tienda: http://127.0.0.1:5000/
- Administración: http://127.0.0.1:5000/admin
- Usuario: **admin**. La contraseña inicial aleatoria sale en la consola al
  arrancar por primera vez. Guárdala en un lugar seguro; no se vuelve a mostrar.

Opcional: copia `.env.example` a `.env` **antes del primer inicio** y configura
`ADMIN_PASSWORD`, `WHATSAPP_NUMBER` y `SECRET_KEY`. No subas `.env` a GitHub.

## 2. Configuración

1. Entra a /admin.
2. Guarda el número real del negocio, con código de país (para Perú, 51 + los 9
   dígitos del celular, sin signo +).
3. Introduce los precios reales. Si dejas un precio en blanco, el cliente verá
   «Por confirmar».
4. Desmarca «Disponible» y guarda cuando se agote un producto. El cliente no
   podrá añadirlo al carrito y el servidor verificará disponibilidad al preparar el pedido.
5. Usa «Agregar producto» para nuevas bebidas o comidas.

Los productos se muestran inicialmente disponibles para facilitar la configuración;
confirma el stock real antes de publicar. Los cambios se conservan en SQLite,
en `instance/tienda.sqlite3` y se actualizan en la vista del cliente cada 30 s
o al volver a la pestaña. Conserva copias de seguridad de esa base de datos.

## 3. Pedido

El cliente elige cantidades, revisa el total, elige recojo o delivery e introduce
observaciones. En delivery puede compartir su GPS con un toque, revisar el punto en
Google Maps, pegar un enlace compartido de Maps o escribir una dirección o referencia.
El número de dirección es opcional si se proporciona una ubicación.

El GPS solo se solicita al pulsar el botón y requiere permiso del navegador.
Funciona en HTTPS y en localhost; una IP de red local servida mediante HTTP
generalmente no permite geolocalizar. No se necesita una clave de Google Maps.
El sitio no obtiene automáticamente el nombre de la calle: comparte las coordenadas
como un enlace de Google Maps y permite añadir referencias. La ubicación se envía
en el mensaje de WhatsApp para el negocio cuando el cliente confirma el pedido.

El carrito tiene desplazamiento interior y un pie fijo con total y botón de envío.
Al presionar el botón, el servidor valida el pedido y abre
WhatsApp con el listado, cantidades, ubicación (si corresponde) y total o precios pendientes. El cliente
debe presionar Enviar en WhatsApp: no es un envío automático ni un pago.
El mensaje está organizado en detalle de productos, subtotal, datos del cliente y
enlace de Maps, con títulos y precios resaltados mediante el formato de WhatsApp.
**El costo del delivery depende de la ubicación y será confirmado por privado.**
El subtotal solo incluye productos; el costo de envío y el total final quedan por
confirmar en delivery. En recojo, se muestra el total de productos sin tarifa de envío.

## 4. Control de ventas y pedidos (V4)

En el administrador abre **Ventas y pedidos**. El inicio del panel presenta
el ranking mensual, y la página de ventas permite elegir Hoy, Últimos 7 días,
Este mes o Todo. Las fechas usan hora de Perú.

- Cada pedido preparado en la web genera un código TFM-000001, etc. y queda
  pendiente en el administrador. Este código se incluye en WhatsApp.
- Cuando el mensaje llegue y hayas realizado la venta, localiza el código,
  pulsa Revisar, comprueba los precios y confirma la venta realizada.
- Solo las ventas confirmadas cuentan para cantidades, ranking e ingresos de
  productos. Un pedido abierto en WhatsApp no equivale a una venta.
- Los precios se guardan por pedido y no cambian cuando modificas la carta.
  Si se acordó otro precio, escribe el precio real al confirmar.
- La tarifa de delivery se registra opcionalmente por separado y no forma parte
  de los ingresos por productos.
- Si un pedido no se concreta, anúlalo. Puedes anular una venta confirmada si
  fue un error; dejará de contabilizarse en el reporte.
- Para ventas del local, usa Registrar venta de mostrador y agrega productos,
  cantidades y precios unitarios. Se registrará como venta ya realizada.
- La aplicación no almacena direcciones, GPS ni referencias para estos reportes;
  consulta los datos de entrega en el chat de WhatsApp.
- El historial comienza con V4: los pedidos de versiones anteriores no se
  guardaban en la base de datos y no se pueden recuperar automáticamente.
  Las ventas anteriores se pueden incorporar manualmente como nuevas ventas
  registradas, cuya fecha de confirmación será la fecha actual.

Al arrancar, Flask crea las nuevas tablas de ventas automáticamente en la base
SQLite existente. No es necesario reinstalar dependencias ni modificar productos,
contraseña, número de WhatsApp o configuración. Haz un respaldo de instance y
.env antes de actualizar.

## 5. Contraseña olvidada

Desde la carpeta del proyecto:

```powershell
.\.venv\Scripts\python.exe -m flask --app app:create_app cambiar-clave
```

## 6. Publicación futura

No se necesita MySQL para la primera versión. Para producción en Linux puede
usarse `gunicorn 'app:create_app()'`, HTTPS y variables de entorno. Configura
`SECRET_KEY`, `ADMIN_PASSWORD` antes del primer inicio, `COOKIE_SECURE=1` y
`DATABASE_PATH` a un disco persistente. No alojar SQLite en un almacenamiento
efímero. El número y precios se editan desde el panel. Para empezar a recibir
pedidos de clientes desde otros dispositivos, hay que publicar la aplicación
en un hosting o servidor accesible por Internet; este ZIP no publica la web.

## 7. Pruebas

```
python -m unittest discover -s tests -v
```

## 8. Logo y vista previa al compartir (V5)

La tienda publica metadatos Open Graph con una imagen JPEG de 1200 × 630,
el logo original, nombre y descripción. El favicon se distribuye en tamaños
32 y 192, más un icono para dispositivos Apple. En Render la URL pública se
obtiene automáticamente de RENDER_EXTERNAL_URL; para un dominio propio,
define PUBLIC_URL con la URL HTTPS completa sin rutas adicionales.

Después de desplegar, visita /static/images/compartir-v5.jpg y comparte la
página nuevamente. La aplicación de mensajería puede conservar una vista
previa en caché, por lo que el cambio no siempre es inmediato.
