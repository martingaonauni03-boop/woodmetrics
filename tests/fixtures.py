from werkzeug.security import generate_password_hash


def sample_data():
    return {
        "users": [
            {"id": 1, "name": "Admin", "email": "admin@example.com", "password": generate_password_hash("test-password"), "role": "admin", "active": 1},
            {"id": 2, "name": "Operador", "email": "op@example.com", "password": generate_password_hash("test-password"), "role": "operador", "active": 1},
        ],
        "categories": [{"id": 1, "name": "Melamínicos"}, {"id": 2, "name": "Contrachapados"}],
        "board_types": [
            {"id": 1, "category_id": 1, "name": "MDF", "thickness": 18, "finish": "Roble natural"},
            {"id": 2, "category_id": 1, "name": "Aglomerado", "thickness": 15, "finish": "Blanco mate"},
            {"id": 3, "category_id": 2, "name": "Plywood", "thickness": 12, "finish": "Natural"},
        ],
        "formats": [
            {"id": 1, "type_id": 1, "name": "MDF-1200", "length": 1200, "width": 1000, "enabled": 1},
            {"id": 2, "type_id": 1, "name": "MDF-1500", "length": 1500, "width": 1000, "enabled": 1},
            {"id": 3, "type_id": 2, "name": "AGL-2440", "length": 2440, "width": 1830, "enabled": 1},
            {"id": 4, "type_id": 3, "name": "PLY-2440", "length": 2440, "width": 1220, "enabled": 1},
        ],
        "clients": [{"id": 1, "name": "Carpintería Bosque · Demo", "email": "bosque@example.com"}],
        "settings": [{"id": 1, "name": "Sierra estándar", "kerf": 3, "min_length": 200, "min_width": 100}],
        "orders": [{"id": 1, "client_id": 1, "setting_id": 1, "user_id": None, "created_at": "2026-11-05 12:00:00", "name": "Estantería de roble · Demo", "status": "Borrador", "version": 1}],
        "pieces": [{"id": 1, "order_id": 1, "type_id": 1, "name": "Entrepaño", "length": 590, "width": 490, "quantity": 4, "rotate": 1}],
    }
