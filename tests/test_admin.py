import json
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from urllib.request import Request, urlopen
from woodmetrics import create_app
from woodmetrics.models import SupabaseDatabase, IntegrityError, count_records, get_record, get_records
from woodmetrics.controllers import ENTITIES
from fixtures import sample_data


TEST_URL = os.environ.get("TEST_DATABASE_URL", "http://127.0.0.1:54329")


class TestDatabase(SupabaseDatabase):
    def __init__(self):
        self.url = TEST_URL + "/rest/v1/"
        self.key = "test-only"


class AdminTest(unittest.TestCase):
    def setUp(self):
        with urlopen(Request(TEST_URL + "/__reset", data=b"{}", method="POST")) as response:
            self.assertEqual(response.status, 200)
        database = TestDatabase()
        self.fixture = sample_data()
        database.request("POST", "rpc/woodmetrics_import", data={"p_data": self.fixture})
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-only",
                "DATABASE_FACTORY": TestDatabase,
            }
        )
        self.client = self.app.test_client()
        self.client.get("/login")
        self.post("/login", {"email": "admin@example.com", "password": "test-password"})

    def post(self, path, data):
        with self.client.session_transaction() as session:
            token = session["csrf"]
        return self.client.post(
            path, data={**data, "csrf": token}, follow_redirects=True
        )

    def count(self, table):
        with self.app.app_context():
            return count_records(table)

    def sql(self, statement):
        request = Request(
            TEST_URL + "/__sql",
            data=json.dumps({"sql": statement}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request) as response:
            return json.load(response)

    def test_import_preserves_all_records(self):
        with self.app.app_context():
            for table, expected in self.fixture.items():
                self.assertEqual(get_records(table), expected)

    def legacy_database(self, path, data):
        with closing(sqlite3.connect(path)) as connection:
            for table, records in data.items():
                columns = list(records[0])
                definitions = []
                for column in columns:
                    value = records[0][column]
                    if isinstance(value, int):
                        kind = "INTEGER"
                    elif isinstance(value, float):
                        kind = "REAL"
                    else:
                        kind = "TEXT"
                    if column == "id":
                        kind = "INTEGER PRIMARY KEY"
                    definitions.append(column + " " + kind)
                connection.execute(f"CREATE TABLE {table} ({','.join(definitions)})")
                placeholders = ','.join('?' for column in columns)
                for record in records:
                    connection.execute(f"INSERT INTO {table} VALUES ({placeholders})", list(record.values()))
            connection.commit()

    def test_sqlite_migration_preserves_records_and_backup(self):
        with urlopen(Request(TEST_URL + "/__reset", data=b"{}", method="POST")):
            pass
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "woodmetrics.sqlite"
            self.legacy_database(source, self.fixture)
            result = self.app.test_cli_runner().invoke(args=["migrate-sqlite", "--source", str(source)])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue(source.with_name(source.name + ".before-supabase").exists())
            with self.app.app_context():
                for table, expected in self.fixture.items():
                    self.assertEqual(get_records(table), expected)

    def test_failed_migration_does_not_leave_partial_records(self):
        with urlopen(Request(TEST_URL + "/__reset", data=b"{}", method="POST")):
            pass
        self.fixture["settings"][0]["kerf"] = 25
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "woodmetrics.sqlite"
            self.legacy_database(source, self.fixture)
            result = self.app.test_cli_runner().invoke(args=["migrate-sqlite", "--source", str(source)])
            self.assertNotEqual(result.exit_code, 0)
            with self.app.app_context():
                for table in self.fixture:
                    self.assertEqual(count_records(table), 0)

    def test_direct_database_changes_invalidate_order(self):
        self.post("/orders/1/status", {"status": "Listo"})
        database = TestDatabase()
        database.request("PATCH", "pieces", {"id": "eq.1"}, {"quantity": 6})
        with self.app.app_context():
            order = get_record("orders", 1)
            self.assertEqual(order["status"], "Borrador")
            self.assertEqual(order["version"], 2)

    def test_database_rejects_invalid_kerf_without_flask(self):
        database = TestDatabase()
        with self.assertRaises(IntegrityError):
            database.request("POST", "settings", data={"name": "Inválida", "kerf": 25, "min_length": 200, "min_width": 100})
        self.assertEqual(self.count("settings"), 1)

    def test_database_protects_last_admin(self):
        with self.assertRaisesRegex(IntegrityError, "al menos un administrador"):
            TestDatabase().request("DELETE", "users", {"id": "eq.1"})

    def test_tables_are_private(self):
        tables = self.sql("SELECT relname, relrowsecurity FROM pg_class JOIN pg_namespace n ON n.oid = relnamespace WHERE n.nspname = 'public' AND relkind = 'r'")
        self.assertEqual(len(tables), 8)
        self.assertTrue(all(table["relrowsecurity"] for table in tables))
        for role in ("anon", "authenticated"):
            result = self.sql(f"SELECT has_table_privilege('{role}', 'public.users', 'SELECT') AS allowed")
            self.assertFalse(result[0]["allowed"])

    def test_records_are_not_limited_to_one_api_page(self):
        self.sql("INSERT INTO public.categories(name) SELECT 'Prueba ' || n FROM generate_series(1, 1005) AS n")
        with self.app.app_context():
            self.assertEqual(len(get_records("categories")), 1007)

    def test_all_pages_and_forms_render(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        for entity in ENTITIES:
            for path in (
                f"/admin/{entity}",
                f"/admin/{entity}/new",
                f"/admin/{entity}/1/edit",
            ):
                self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_server_rejects_invalid_sensitive_numbers(self):
        for kerf in ("0", "-3", "21", "nan", "inf", "not-a-number"):
            response = self.post(
                "/admin/settings/new",
                {
                    "name": "Invalid",
                    "kerf": kerf,
                    "min_length": "200",
                    "min_width": "100",
                },
            )
            self.assertIn("error", response.text)
        self.assertEqual(self.count("settings"), 1)

    def test_relations_rejected_even_with_forged_request(self):
        data = {
            "name": "TEST",
            "category_id": "2",
            "type_id": "1",
            "length": "1000",
            "width": "1000",
            "enabled": "1",
        }
        response = self.post("/admin/formats/new", data)
        self.assertIn("no pertenece", response.text)
        data["type_id"] = "999"
        self.assertIn("no existe", self.post("/admin/formats/new", data).text)
        self.assertEqual(self.count("formats"), 4)

    def test_dependent_options_and_api(self):
        response = self.client.get("/api/board-types?category_id=2")
        self.assertEqual([r["id"] for r in response.json], [3])
        form = self.client.get("/admin/formats/new").text
        self.assertIn('data-category="2"', form)
        self.assertIn('id="category_id"', form)

    def test_piece_dimensions_and_rotation(self):
        data = {
            "order_id": "1",
            "category_id": "1",
            "type_id": "1",
            "name": "Rotación",
            "length": "900",
            "width": "1400",
            "quantity": "1",
        }
        self.assertIn("no cabe", self.post("/admin/pieces/new", data).text)
        self.assertEqual(self.count("pieces"), 1)
        self.post("/admin/pieces/new", {**data, "rotate": "1"})
        self.assertEqual(self.count("pieces"), 2)
        with self.app.app_context():
            self.assertEqual(
                get_record("orders", 1)["version"], 2
            )

    def test_order_state_and_invalidation(self):
        self.post("/orders/1/status", {"status": "Listo"})
        self.post(
            "/admin/pieces/1/edit",
            {
                "order_id": "1",
                "category_id": "1",
                "type_id": "1",
                "name": "Entrepaño",
                "length": "590",
                "width": "490",
                "quantity": "5",
                "rotate": "1",
            },
        )
        with self.app.app_context():
            order = get_record("orders", 1)
            self.assertEqual(order["status"], "Borrador")
            self.assertEqual(order["version"], 2)

    def test_empty_order_cannot_be_ready(self):
        self.post(
            "/admin/orders/new", {"name": "Vacío", "client_id": "1", "setting_id": "1"}
        )
        self.assertIn(
            "al menos una pieza",
            self.post("/orders/2/status", {"status": "Listo"}).text,
        )

    def test_delete_referenced_data_is_blocked(self):
        response = self.post("/admin/categories/1/delete", {})
        self.assertIn("otros registros dependen", response.text)
        self.assertEqual(self.count("categories"), 2)

    def test_csrf_and_permissions(self):
        self.assertEqual(
            self.client.post(
                "/admin/clients/new", data={"name": "Injected"}
            ).status_code,
            400,
        )
        self.post("/logout", {})
        self.client.get("/login")
        self.assertEqual(self.client.get("/admin/clients").status_code, 302)
        self.post("/login", {"email": "op@example.com", "password": "test-password"})
        self.assertEqual(self.client.get("/admin/users").status_code, 403)
        self.assertEqual(self.post("/admin/settings/new", {}).status_code, 403)
        self.assertEqual(self.client.get("/admin/pieces").status_code, 200)

    def test_password_hash_and_unique_email(self):
        self.post(
            "/admin/users/new",
            {
                "name": "Nuevo",
                "email": "new@example.com",
                "role": "operador",
                "active": "1",
                "password": "strong-password",
            },
        )
        with self.app.app_context():
            self.assertNotEqual(
                get_records("users", {"email": "new@example.com"})[0][
                    "password"
                ],
                "strong-password",
            )
        self.post(
            "/admin/users/new",
            {
                "name": "Duplicado",
                "email": "new@example.com",
                "role": "operador",
                "password": "strong-password",
            },
        )
        self.assertEqual(self.count("users"), 3)

    def test_crud_client(self):
        self.post("/admin/clients/new", {"name": "Nuevo", "email": "new@example.com"})
        self.assertEqual(self.count("clients"), 2)
        self.post(
            "/admin/clients/2/edit", {"name": "Editado", "email": "updated@example.com"}
        )
        self.assertIn("Editado", self.client.get("/admin/clients").text)
        self.post("/admin/clients/2/delete", {})
        self.assertEqual(self.count("clients"), 1)

    def test_last_admin_cannot_be_disabled(self):
        result = self.post(
            "/admin/users/1/edit",
            {"name": "Admin", "email": "admin@example.com", "role": "admin"},
        )
        self.assertIn("al menos un administrador", result.text)
        with self.app.app_context():
            self.assertEqual(
                get_record("users", 1)["active"], 1
            )

    def test_disabled_format_cannot_feed_core(self):
        self.post(
            "/admin/formats/1/edit",
            {
                "name": "MDF-1200",
                "type_id": "1",
                "category_id": "1",
                "length": "1200",
                "width": "1000",
            },
        )
        self.post(
            "/admin/formats/2/edit",
            {
                "name": "MDF-1500",
                "type_id": "1",
                "category_id": "1",
                "length": "1500",
                "width": "1000",
            },
        )
        self.assertIn(
            "no cabe",
            self.post(
                "/admin/pieces/new",
                {
                    "order_id": "1",
                    "category_id": "1",
                    "type_id": "1",
                    "name": "Sin formatos",
                    "length": "100",
                    "width": "100",
                    "quantity": "1",
                },
            ).text,
        )


if __name__ == "__main__":
    unittest.main()
