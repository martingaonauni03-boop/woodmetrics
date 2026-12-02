"""Acceso a PostgreSQL mediante la API HTTPS de Supabase."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from flask import current_app, g
from werkzeug.exceptions import ServiceUnavailable

TABLES = (
    "users", "categories", "board_types", "formats",
    "clients", "settings", "orders", "pieces", "products", "cutting_plans",
)
DECIMAL_FIELDS = {
    "board_types": ("thickness",),
    "formats": ("length", "width"),
    "settings": ("kerf", "min_length", "min_width"),
    "pieces": ("length", "width"),
}


class IntegrityError(Exception):
    """La base de datos rechazó un registro o una relación."""


class DatabaseUnavailable(ServiceUnavailable):
    description = "No se pudo conectar con la base de datos. Intenta nuevamente."


class SupabaseDatabase:
    def __init__(self, url, key):
        address = urlsplit(url)
        if address.scheme != "https" or not address.hostname or not address.hostname.endswith(".supabase.co"):
            raise RuntimeError("Configura una SUPABASE_URL válida con HTTPS.")
        if not key or not (key.startswith("sb_secret_") or key.startswith("eyJ")):
            raise RuntimeError("Configura SUPABASE_SECRET_KEY con una clave de servidor.")
        self.url = url.rstrip("/") + "/rest/v1/"
        self.key = key

    def request(self, method, path, parameters=None, data=None, headers=None):
        query = urlencode(parameters or {})
        address = self.url + path
        if query:
            address += "?" + query
        request_headers = {"apikey": self.key, "Accept": "application/json"}
        if self.key.startswith("eyJ"):
            request_headers["Authorization"] = "Bearer " + self.key
        if headers:
            request_headers.update(headers)
        body = None
        if data is not None:
            body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        request = Request(address, data=body, headers=request_headers, method=method)
        try:
            with urlopen(request, timeout=20) as response:
                content = response.read()
                result = json.loads(content) if content else []
                return result, response.headers
        except HTTPError as error:
            try:
                details = json.loads(error.read())
            except (ValueError, UnicodeDecodeError):
                details = {}
            code = details.get("code", "")
            if code == "23503":
                raise IntegrityError("No se puede eliminar: otros registros dependen de este dato.") from None
            if code == "23505":
                raise IntegrityError("No se pudo guardar: hay un valor duplicado o una relación inválida.") from None
            if code in ("23514", "23502", "22P02", "22003"):
                raise IntegrityError("No se pudo guardar: revisa los valores del registro.") from None
            if code == "P0001":
                messages = {
                    "last_admin": "Debe existir al menos un administrador.",
                    "cancelled_order": "No se puede modificar un pedido cancelado.",
                    "piece_does_not_fit": "La pieza no cabe en ningún formato compatible. Revisa las dimensiones y el permiso de giro.",
                    "empty_order": "Agrega al menos una pieza antes de marcar Listo.",
                    "database_not_empty": "La base de destino no está vacía. No se modificó ningún registro.",
                    "missing_table": "La importación no contiene todas las tablas requeridas.",
                    'stale_plan': 'El pedido cambió. Vuelve a calcular el plan.',
                    'product_order_changed': 'No se puede trasladar un producto a otro pedido.',
                }
                message = messages.get(details.get("message"), "No se pudo guardar: revisa los datos relacionados.")
                raise IntegrityError(message) from None
            current_app.logger.error("Supabase respondió con estado %s y código %s", error.code, code)
            raise DatabaseUnavailable() from None
        except (URLError, TimeoutError, OSError, ValueError):
            raise DatabaseUnavailable() from None


def db():
    if "db" not in g:
        factory = current_app.config.get("DATABASE_FACTORY")
        if factory:
            g.db = factory()
        else:
            g.db = SupabaseDatabase(
                current_app.config["SUPABASE_URL"],
                current_app.config["SUPABASE_SECRET_KEY"],
            )
    return g.db


def check_table(table):
    if table not in TABLES:
        raise ValueError("Tabla no permitida.")


def query_parameters(filters=None):
    parameters = {}
    for column, value in (filters or {}).items():
        if not re.fullmatch(r"[a-z_]+", column):
            raise ValueError("Campo no permitido.")
        parameters[column] = "eq." + str(value)
    return parameters


def get_records(table, filters=None, order="id.asc", limit=None, columns="*"):
    check_table(table)
    parameters = query_parameters(filters)
    parameters["select"] = columns
    parameters["order"] = order
    records = []
    offset = 0
    while True:
        page_size = min(limit - len(records), 1000) if limit else 1000
        parameters["limit"] = page_size
        parameters["offset"] = offset
        page, _ = db().request("GET", table, parameters)
        for record in page:
            for field in DECIMAL_FIELDS.get(table, ()):
                if field in record:
                    record[field] = float(record[field])
        records.extend(page)
        if len(page) < page_size or (limit and len(records) >= limit):
            return records
        offset += len(page)


def get_record(table, record_id):
    records = get_records(table, {"id": record_id}, limit=1)
    return records[0] if records else None


def count_records(table, filters=None):
    check_table(table)
    parameters = query_parameters(filters)
    parameters["select"] = "id"
    _, headers = db().request("HEAD", table, parameters, headers={"Prefer": "count=exact"})
    return int(headers["Content-Range"].split("/")[-1])


def save_record(table, values, record_id=None):
    check_table(table)
    parameters = {}
    method = "POST"
    if record_id is not None:
        method = "PATCH"
        parameters = query_parameters({"id": record_id})
        if table == "orders" and "version" in values:
            parameters["version"] = "eq." + str(values["version"] - 1)
    result, _ = db().request(
        method, table, parameters, values, {"Prefer": "return=representation"}
    )
    if not result:
        raise IntegrityError("El registro ya no existe. Actualiza la página.")
    return result[0]


def delete_record(table, record_id):
    check_table(table)
    db().request("DELETE", table, query_parameters({"id": record_id}))


def get_recent_orders():
    records = get_records("orders", order="id.desc", limit=5, columns="*,client_data:clients(name)")
    for record in records:
        record["client"] = record.pop("client_data")["name"]
    return records
