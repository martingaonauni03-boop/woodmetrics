import secrets
import re
from datetime import datetime, date, timezone, timedelta
from functools import wraps
from flask import (
    Blueprint,
    render_template,
    request,
    session,
    redirect,
    url_for,
    flash,
    abort,
    jsonify,
    g,
)
from werkzeug.security import check_password_hash
from .models import (
    get_record, get_records, count_records, get_recent_orders,
    save_record, delete_record, IntegrityError,
    db,
)
from .services import validate, validate_user, is_last_admin, PRODUCT_KINDS
from .cutting import calculate_plan, totals
from .presentation import number_label
from .planning import plan_source, live_plan, weekly_statistics, waste_trend

bp = Blueprint("web", __name__)
ENTITIES = {
    "categories": ("Categorías", [("name", "Nombre", "text")]),
    "board_types": (
        "Materiales",
        [
            ("category_id", "Categoría", "categories"),
            ("name", "Nombre del material", "text"),
            ("thickness", "Grosor (mm)", "number"),
            ("finish", "Acabado", "text"),
        ],
    ),
    "formats": (
        "Formatos de plancha",
        [
            ("name", "Nombre o código de plancha", "text"),
            ("category_id", "Categoría", "categories"),
            ("type_id", "Tipo de tablero", "board_types"),
            ("length", "Largo (mm)", "number"),
            ("width", "Ancho (mm)", "number"),
            ("enabled", "Habilitado", "checkbox"),
        ],
    ),
    "clients": ("Clientes", [("name", "Nombre", "text"), ("email", "Correo", "email")]),
    "settings": (
        "Ajustes de corte",
        [
            ("name", "Nombre", "text"),
            ("kerf", "Madera que consume cada corte (mm)", "number"),
            ("min_length", "Largo mínimo reutilizable (mm)", "number"),
            ("min_width", "Ancho mínimo reutilizable (mm)", "number"),
        ],
    ),
    "orders": (
        "Pedidos",
        [
            ("name", "Referencia del pedido", "text"),
            ("client_id", "Cliente", "clients"),
            ("setting_id", "Ajustes de corte", "settings"),
        ],
    ),
    "products": (
        "Productos",
        [('order_id', 'Pedido', 'orders'), ('name', 'Nombre del producto', 'text'),
         ('kind', 'Tipo de producto', 'product_kind')],
    ),
    "pieces": (
        "Piezas",
        [
            ("order_id", "Pedido", "orders"),
            ('product_id', 'Producto', 'products'),
            ("name", "Parte del mueble (tapa, pata, lateral…)", "text"),
            ("category_id", "Categoría", "categories"),
            ("type_id", "Tipo de tablero", "board_types"),
            ("length", "Largo (mm)", "number"),
            ("width", "Ancho (mm)", "number"),
            ("quantity", "Cantidad", "number"),
            ("rotate", "Permitir giro de 90°", "checkbox"),
        ],
    ),
    "users": (
        "Usuarios",
        [
            ("name", "Nombre", "text"),
            ("email", "Correo", "email"),
            ("role", "Rol", "role"),
            ("active", "Usuario activo", "checkbox"),
            ("password", "Contraseña (mínimo 10 caracteres)", "password"),
        ],
    ),
}
ADMIN_ONLY = {"categories", "board_types", "formats", "settings", "users"}
FORM_DESCRIPTIONS = {
    'board_types': 'Elige la madera o tablero e indica su grosor y acabado.',
    'formats': 'Registra las medidas de la plancha completa de la que saldrán las piezas.',
    'settings': 'Define lo que consume la sierra y el tamaño mínimo de los sobrantes que guardarás.',
    'orders': 'Identifica el trabajo y el cliente. Después podrás agregar productos y sus piezas.',
    'products': 'Indica qué vas a fabricar: una mesa, una puerta, un cajón u otro producto.',
    'pieces': 'Cada pieza es una parte del producto. Las medidas se ingresan en milímetros: 1000 mm = 1 metro.',
}
FIELD_HINTS = {
    'rotate': 'Permite girar la pieza para acomodarla mejor. Desmárcalo si debe respetar el sentido de la madera.',
    'min_length': 'Junto con el ancho mínimo, determina qué sobrantes se pueden volver a usar.',
    'kerf': 'Es el grosor de la ranura que deja la sierra; se descuenta al distribuir las piezas.',
}


@bp.before_request
def security():
    g.user = None
    if session.get("user_id"):
        user = get_record("users", session["user_id"])
        if user and user["active"]:
            g.user = user
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(32)
    if request.method == "POST" and not secrets.compare_digest(
        session["csrf"], request.form.get("csrf", "")
    ):
        abort(400, description="Formulario vencido o inválido. Recarga la página.")


@bp.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'"
    )
    return response


@bp.context_processor
def context():
    menu = [(key, info[0]) for key, info in ENTITIES.items()]
    menu.append(('residuos', 'Residuos'))
    menu.sort(key=lambda item: item[1].casefold())
    return {"entities": ENTITIES, "admin_only": ADMIN_ONLY, "menu": menu}


def login_required(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        if not g.user:
            return redirect(url_for("web.login"))
        return fn(*args, **kwargs)

    return inner


def check_entity(entity):
    if entity not in ENTITIES:
        abort(404)
    if entity in ADMIN_ONLY and g.user["role"] != "admin":
        abort(403)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = get_records("users", {"email": request.form.get("email", "").strip().lower()}, limit=1)
        if (
            user
            and user[0]["active"]
            and check_password_hash(
                user[0]["password"], request.form.get("password", "")
            )
        ):
            session.clear()
            session["user_id"] = user[0]["id"]
            session["csrf"] = secrets.token_hex(32)
            return redirect(url_for("web.dashboard"))
        flash("Correo o contraseña incorrectos.", "error")
    return render_template("login.html")


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("web.login"))


@bp.get("/")
@login_required
def dashboard():
    week = selected_week()
    counts = {}
    for table in ('clients', 'orders', 'board_types', 'formats', 'pieces'):
        counts[table] = count_records(table)
    return render_template('dashboard.html', counts=counts, recent=get_recent_orders(),
                           week=week, trend=waste_trend(week))


def selected_week():
    if 'date' in request.args:
        try:
            selected = date.fromisoformat(request.args['date'])
        except ValueError:
            abort(400, description='Selecciona una fecha válida.')
        year, week, _ = selected.isocalendar()
        return f'{year}-W{week:02d}'
    today = datetime.now(timezone(timedelta(hours=-5))).isocalendar()
    week = request.args.get('week', f'{today.year}-W{today.week:02d}')
    if not re.fullmatch(r'\d{4}-W\d{2}', week):
        abort(400, description='Selecciona una semana válida.')
    try:
        date.fromisocalendar(int(week[:4]), int(week[6:]), 1)
    except ValueError:
        abort(400, description='Selecciona una semana válida.')
    return week


@bp.get('/residuos')
@login_required
def waste_report():
    week = selected_week()
    comparison = weekly_statistics(week)
    selected_date = request.args.get('date', comparison['start_date'])
    return render_template('waste.html', title='Residuos', selected_date=selected_date,
                           statistics=comparison['current'], comparison=comparison)


@bp.route('/orders/<int:record_id>/plan', methods=['GET', 'POST'])
@login_required
def order_plan(record_id):
    order = get_record('orders', record_id)
    if order is None:
        abort(404)
    source = plan_source(order)
    if request.method == 'POST':
        try:
            if order['status'] == 'Cancelado':
                raise ValueError('No se puede calcular un pedido cancelado.')
            if any(not p.get('product_id') for p in source['pieces']):
                raise ValueError('Asigna cada pieza a un producto antes de calcular.')
            result = calculate_plan(source['pieces'], source['formats'], source['settings'])
            result['source'] = source
            db().request('POST', 'rpc/woodmetrics_save_plan', data={
                'p_order_id': record_id, 'p_version': order['version'], 'p_result': result,
            })
            flash('Plan calculado y guardado.', 'success')
            return redirect(url_for('web.order_plan', record_id=record_id))
        except (ValueError, IntegrityError) as error:
            flash(str(error), 'error')
    saved = get_records('cutting_plans', {'order_id': record_id}, limit=1)
    plan = saved[0] if saved else None
    result = live_plan(order, plan, source)
    return render_template('plan.html', title='Plan de corte', entity='orders', order=order, source=source,
                           result=result,
                           products={p['id']: p for p in source['products']},
                           materials={t['id']: t for t in source['materials']})


@bp.get("/admin/<entity>")
@login_required
def listing(entity):
    check_entity(entity)
    records = get_records(entity, order="id.desc")
    fields = []
    for field in ENTITIES[entity][1]:
        key = field[0]
        if key == "password":
            continue
        if key == "category_id" and entity != "board_types":
            continue
        fields.append(field)

    lookups = {}
    for key, label, kind in fields:
        if kind in ENTITIES:
            names = {}
            for record in get_records(kind, columns="id,name"):
                names[record["id"]] = record["name"]
            lookups[kind] = names
    return render_template(
        "listing.html",
        entity=entity,
        title=ENTITIES[entity][0],
        fields=fields,
        records=records,
        lookups=lookups,
    )


@bp.route("/admin/<entity>/new", methods=["GET", "POST"])
@bp.route("/admin/<entity>/<int:record_id>/edit", methods=["GET", "POST"])
@login_required
def edit(entity, record_id=None):
    check_entity(entity)
    record = {"active": 1, "enabled": 1}
    if entity in ('products', 'pieces') and request.method == 'GET':
        record['order_id'] = request.args.get('order_id', '')
    if record_id:
        record = get_record(entity, record_id)
        if record is None:
            abort(404)
    if request.method == "POST":
        try:
            if entity == "users":
                if record_id:
                    values = validate_user(request.form, record)
                else:
                    values = validate_user(request.form)
            else:
                values = validate(entity, request.form)
            if entity == "orders" and not record_id:
                values["user_id"] = g.user["id"]
            if entity in ('pieces', 'products') and record_id:
                original_order = get_record("orders", record["order_id"])
                if original_order["status"] == "Cancelado":
                    raise ValueError(
                        "No se puede modificar un pedido cancelado. Primero vuelve el pedido a Borrador."
                    )
            if entity in ("formats", "pieces"):
                category = request.form.get("category_id", "")
                if not get_records("board_types", {"id": values["type_id"], "category_id": category}, limit=1):
                    raise ValueError(
                        "El tipo de tablero no pertenece a la categoría seleccionada."
                    )
            if entity == "orders" and record_id:
                values["status"] = "Borrador"
                values["version"] = record["version"] + 1
            save_record(entity, values, record_id)
            flash("Registro guardado correctamente.", "success")
            if entity in ('products', 'pieces'):
                return redirect(url_for('web.order_plan', record_id=values['order_id']))
            return redirect(url_for("web.listing", entity=entity))
        except (ValueError, IntegrityError) as exc:
            flash(str(exc), "error")
            record = dict(request.form)
            for key in ("active", "enabled", "rotate"):
                record.setdefault(key, 0)
    if entity == 'products' and record_id:
        record['order_id'] = get_record('products', record_id)['order_id']
    if (
        entity in ("formats", "pieces")
        and record.get("type_id")
        and not record.get("category_id")
    ):
        match = get_record("board_types", record["type_id"])
        if match:
            record["category_id"] = match["category_id"]
    options = {}
    for key, label, kind in ENTITIES[entity][1]:
        if kind in ENTITIES:
            options[kind] = get_records(kind, order="name.asc")
    return render_template(
        "form.html",
        entity=entity,
        title=ENTITIES[entity][0],
        fields=ENTITIES[entity][1],
        record=record,
        options=options,
        editing=bool(record_id),
        product_kinds=PRODUCT_KINDS,
        description=FORM_DESCRIPTIONS.get(entity, ''),
        field_hints=FIELD_HINTS,
    )


@bp.post("/admin/<entity>/<int:record_id>/delete")
@login_required
def delete(entity, record_id):
    check_entity(entity)
    record = get_record(entity, record_id)
    if record is None:
        abort(404)
    if entity == "users" and record_id == g.user["id"]:
        flash("No puedes eliminar tu propia cuenta.", "error")
    elif entity == "users" and is_last_admin(record):
        flash("Debe existir al menos un administrador.", "error")
    elif (
        entity in ('pieces', 'products')
        and get_record("orders", record["order_id"])["status"]
        == "Cancelado"
    ):
        flash("No se puede modificar un pedido cancelado.", "error")
    else:
        try:
            delete_record(entity, record_id)
            flash("Registro eliminado.", "success")
        except IntegrityError as exc:
            flash(str(exc), "error")
    return redirect(url_for("web.listing", entity=entity))


@bp.post("/orders/<int:record_id>/status")
@login_required
def status(record_id):
    found = get_record("orders", record_id)
    if found is None:
        abort(404)
    state = request.form.get("status")
    try:
        if state not in ("Borrador", "Listo", "Cancelado"):
            raise ValueError("Estado inválido.")
        if state == "Listo":
            pieces = get_records("pieces", {"order_id": record_id})
            if not pieces:
                raise ValueError("Agrega al menos una pieza antes de marcar Listo.")
            for piece in pieces:
                data = {}
                for key in piece.keys():
                    data[key] = str(piece[key])
                validate("pieces", data)
        save_record("orders", {"status": state}, record_id)
        flash("Estado actualizado.", "success")
    except (ValueError, IntegrityError) as exc:
        flash(str(exc), "error")
    return redirect(url_for("web.listing", entity="orders"))


@bp.get("/api/board-types")
@login_required
def board_types():
    category_id = request.args.get("category_id")
    types = get_records("board_types", {"category_id": category_id}, order="name.asc")
    result = []
    for board_type in types:
        name = f"{board_type['name']} · {number_label(board_type['thickness'])} mm · {board_type['finish']}"
        result.append({"id": board_type["id"], "name": name})
    return jsonify(result)


@bp.get("/health")
def health():
    count_records("categories")
    return {"status": "ok"}


@bp.app_errorhandler(400)
@bp.app_errorhandler(403)
@bp.app_errorhandler(404)
@bp.app_errorhandler(503)
def error_page(error):
    return render_template("error.html", error=error), error.code
