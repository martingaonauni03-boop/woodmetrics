"""Reglas de negocio ejecutadas en servidor; nunca confía en el formulario."""

import math
from werkzeug.security import generate_password_hash
from .models import rows, db


def required(data, key):
    value = data.get(key, "").strip()
    if not value or len(value) > 150:
        raise ValueError("Completa los campos de texto (máximo 150 caracteres).")
    return value


def number(data, key, maximum=10000, integer=False):
    try:
        value = float(data.get(key, ""))
    except (TypeError, ValueError):
        raise ValueError("Las medidas y cantidades deben ser numéricas.")
    if not math.isfinite(value) or value <= 0 or value > maximum:
        raise ValueError(
            f"{key}: debe ser positivo y no superar {maximum}"
            + ("; usa un entero." if integer else ".")
        )
    if integer:
        if value != int(value):
            raise ValueError(
                f"{key}: debe ser positivo y no superar {maximum}; usa un entero."
            )
        return int(value)
    return value


def reference(data, key, table):
    value = number(data, key, 2147483647, True)
    if not rows(f"SELECT id FROM {table} WHERE id=?", (value,)):
        raise ValueError("La referencia seleccionada no existe.")
    return value


def email(data):
    value = required(data, "email").lower()
    if (
        value.count("@") != 1
        or "." not in value.split("@")[-1]
        or any(c.isspace() for c in value)
    ):
        raise ValueError("Ingresa un correo válido.")
    return value


def is_last_admin(user):
    if user["role"] != "admin" or not user["active"]:
        return False
    admins = rows("SELECT COUNT(*) n FROM users WHERE role='admin' AND active=1")
    return admins[0]["n"] == 1


def validate_user(data, record=None):
    values = {
        "name": required(data, "name"),
        "email": email(data),
        "role": required(data, "role"),
        "active": int(data.get("active") == "1"),
    }
    if values["role"] not in ("admin", "operador"):
        raise ValueError("Rol inválido.")
    password = data.get("password", "")
    if password or record is None:
        if len(password) < 10 or len(password) > 128:
            raise ValueError("La contraseña debe tener entre 10 y 128 caracteres.")
        values["password"] = generate_password_hash(password)
    if record is not None and is_last_admin(record):
        if values["role"] != "admin" or not values["active"]:
            raise ValueError("Debe existir al menos un administrador.")
    return values


def piece_fits(piece, board_format):
    original = (
        piece["length"] <= board_format["length"]
        and piece["width"] <= board_format["width"]
    )
    rotated = (
        piece["rotate"]
        and piece["width"] <= board_format["length"]
        and piece["length"] <= board_format["width"]
    )
    return original or rotated


def validate(entity, data):
    values = {"name": required(data, "name")}
    if entity == "clients":
        values["email"] = email(data)
    elif entity == "board_types":
        values["category_id"] = reference(data, "category_id", "categories")
        values["thickness"] = number(data, "thickness", maximum=100)
        values["finish"] = required(data, "finish")
    elif entity == "formats":
        values["type_id"] = reference(data, "type_id", "board_types")
        values["length"] = number(data, "length")
        values["width"] = number(data, "width")
        values["enabled"] = int(data.get("enabled") == "1")
    elif entity == "settings":
        values["kerf"] = number(data, "kerf", maximum=20)
        values["min_length"] = number(data, "min_length")
        values["min_width"] = number(data, "min_width")
    elif entity == "orders":
        values["client_id"] = reference(data, "client_id", "clients")
        values["setting_id"] = reference(data, "setting_id", "settings")
    elif entity == "pieces":
        values["order_id"] = reference(data, "order_id", "orders")
        values["type_id"] = reference(data, "type_id", "board_types")
        values["length"] = number(data, "length")
        values["width"] = number(data, "width")
        values["quantity"] = number(data, "quantity", maximum=1000, integer=True)
        values["rotate"] = int(data.get("rotate") == "1")
        order = rows("SELECT * FROM orders WHERE id=?", (values["order_id"],))[0]
        if order["status"] == "Cancelado":
            raise ValueError("No se puede modificar un pedido cancelado.")
        formats = rows(
            "SELECT * FROM formats WHERE type_id=? AND enabled=1", (values["type_id"],)
        )
        compatible = False
        for board_format in formats:
            if piece_fits(values, board_format):
                compatible = True
                break
        if not compatible:
            raise ValueError(
                "La pieza no cabe en ningún formato compatible. Revisa las dimensiones y el permiso de giro."
            )
    return values


def invalidate(order_id):
    db().execute(
        "UPDATE orders SET version=version+1,status='Borrador' WHERE id=?", (order_id,)
    )
