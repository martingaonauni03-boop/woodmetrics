# WoodMetrics

Administración del sistema de planificación de cortes de tableros.

Aplicación: https://woodmetrics.onrender.com/

## Tecnologías

Python 3.12, Flask, PostgreSQL en Supabase, HTML, CSS, JavaScript y Jinja2.

## Funciones

- Inicio de sesión con roles de administrador y operador.
- Administración de usuarios, categorías, tipos de tablero y formatos.
- Registro de clientes, pedidos y piezas.
- Configuración del ancho de sierra y las medidas mínimas de sobrantes.
- Selectores de tipos de tablero filtrados por categoría.
- Validaciones en servidor de medidas, cantidades, contraseñas y relaciones.
- Estados del pedido: Borrador, Listo y Cancelado.

## Estructura MVC

- `woodmetrics/models.py`: consultas a Supabase mediante HTTPS.
- `supabase/schema.sql`: tablas, relaciones, restricciones y reglas de PostgreSQL.
- `woodmetrics/controllers.py`: rutas, sesiones y permisos.
- `woodmetrics/services.py`: validaciones del negocio.
- `woodmetrics/templates/`: vistas.
- `woodmetrics/static/`: estilos y JavaScript.

## Instalación

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:SECRET_KEY = (.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))")
.\.venv\Scripts\python.exe -m flask --app wsgi create-admin
.\.venv\Scripts\python.exe -m flask --app wsgi run
```

Antes de iniciar, ejecutar `supabase/schema.sql` una sola vez en el SQL Editor de un proyecto Supabase vacío y configurar `.env` a partir de `.env.example`. La aplicación carga ese archivo automáticamente. Abrir http://127.0.0.1:5000 e ingresar con la cuenta creada.

La base de datos está en Supabase. Los registros se pueden consultar y editar en su Table Editor. No se cargan datos de ejemplo en la aplicación.

## Validaciones

Flask valida los datos antes de guardarlos en PostgreSQL:

- Ancho de sierra: mayor que 0 y máximo 20 mm.
- Largo, ancho y mínimos reutilizables: mayores que 0 y máximo 10 000 mm.
- Espesor: mayor que 0 y máximo 100 mm.
- Cantidad: entero entre 1 y 1000.
- Piezas: deben caber en un formato habilitado de su tipo, considerando el permiso de giro.
- Contraseñas: entre 10 y 128 caracteres, almacenadas como hash.
- Relaciones: los registros deben existir y el tipo de tablero debe pertenecer a la categoría seleccionada.

Un pedido necesita piezas válidas para pasar a Listo. Al modificar sus piezas vuelve a Borrador y aumenta su versión. Los registros relacionados no se pueden eliminar mientras estén en uso. Las restricciones y triggers de PostgreSQL mantienen estas reglas incluso si se edita desde Supabase.

## Pruebas

Las pruebas usan PostgreSQL temporal con PGlite y datos ficticios, sin modificar Supabase. Requieren Node.js únicamente para el servidor de pruebas.

En una terminal:

```powershell
npm install --prefix tests
node tests/postgres_server.mjs
```

En otra terminal:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Configuración del servidor

Entrada WSGI: `wsgi:app`.

`render.yaml` configura el despliegue de Flask en el plan gratuito de Render. Los datos se almacenan en Supabase. Las variables de conexión se ingresan en el panel del alojamiento.

| Variable | Uso |
| --- | --- |
| `SECRET_KEY` | Clave de sesión estable y aleatoria. |
| `SUPABASE_URL` | Dirección HTTPS del proyecto Supabase. |
| `SUPABASE_SECRET_KEY` | Clave secreta de servidor; nunca se envía al navegador. |
| `COOKIE_SECURE` | `1` para HTTPS; `0` para ejecución local con HTTP. |

```bash
gunicorn --bind 0.0.0.0:8000 --workers 1 wsgi:app
```

Las claves y `.env` no se incluyen en Git. Las tablas tienen RLS habilitado y acceso por API reservado al backend. No se deben crear políticas públicas para usuarios anónimos.

## Migración de la base anterior

Con la conexión de Supabase configurada y las ocho tablas vacías:

```bash
python -m flask --app wsgi migrate-sqlite --source /ruta/woodmetrics.sqlite
```

El comando crea una copia de seguridad de SQLite, importa todos los registros en una transacción y verifica los datos tabla por tabla. Conserva los identificadores, las versiones y los hashes de contraseña. Si falla una comprobación, no se debe cambiar la configuración de la web publicada.
