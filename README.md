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
- Productos por pedido: mesas, mesas esquineras, puertas, cajones, marcos y otros.
- Despiece por producto y distribución rectangular por cortes guillotina.
- Comparación entre orden de ingreso y distribución mejorada.
- Residuos estimados por semana y tipo de producto, en m² y porcentaje ponderado.
- Gráfica de evolución de seis semanas en el inicio, con acceso al informe de residuos y los pedidos con mayor desperdicio.

## Estructura MVC

- `woodmetrics/models.py`: consultas a Supabase mediante HTTPS.
- `supabase/schema.sql`: tablas, relaciones, restricciones y reglas de PostgreSQL.
- `woodmetrics/controllers.py`: rutas, sesiones y permisos.
- `woodmetrics/services.py`: validaciones del negocio.
- `woodmetrics/cutting.py`: distribución de piezas y balance de áreas.
- `woodmetrics/planning.py`: datos del plan, vigencia y estadísticas semanales.
- `woodmetrics/presentation.py`: formato de números y fechas en las pantallas.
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

Antes de iniciar, ejecutar `supabase/schema.sql` y después `supabase/upgrade_cutting.sql` una sola vez en el SQL Editor de un proyecto Supabase vacío y configurar `.env` a partir de `.env.example`. Para una instalación anterior, ejecutar solo `upgrade_cutting.sql`. La aplicación carga `.env` automáticamente. Abrir http://127.0.0.1:5000 e ingresar con la cuenta creada.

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

## Plan de corte

En Pedidos, abrir «Despiece y cortes», agregar los productos y registrar cada componente con sus medidas en milímetros, material, cantidad y permiso de giro. El nombre del componente permite distinguir tapas, patas, laterales o marcos. Las piezas de registros anteriores necesitan asignarse a un producto antes de calcular.

El cálculo agrupa por producto y material. Compara el orden de ingreso con ordenaciones por área y dimensiones, separa espacios mediante cortes guillotina y considera el ancho de sierra. Selecciona una distribución con menor área de planchas; en caso de empate, menor desperdicio. Es una heurística y no garantiza el óptimo global. No genera automáticamente las dimensiones constructivas de un mueble.

Área de entrada = área de piezas + sobrante reutilizable + recortes + pérdida de sierra. Desperdicio = recortes + pérdida de sierra. El porcentaje semanal usa la suma del desperdicio dividida por la suma del área de entrada, no el promedio de porcentajes. Los resultados son estimaciones de planificación y no mediciones de producción. Se agrupan por semana de creación del pedido (lunes a domingo, hora de Ecuador) y solo cuentan pedidos no cancelados con un plan calculable. Si cambia el despiece de un pedido que ya tenía plan, la consulta recalcula la estimación con sus datos actuales; no modifica registros al consultar. La gráfica y el informe reflejan estos cambios al recargar.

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
