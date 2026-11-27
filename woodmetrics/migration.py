"""Importación única de la base anterior; la aplicación usa solo Supabase."""

from pathlib import Path
from contextlib import closing
import sqlite3

import click
from flask.cli import with_appcontext

from .models import TABLES, db, get_records, IntegrityError, DatabaseUnavailable


@click.command("migrate-sqlite")
@click.option("--source", type=click.Path(exists=True, dir_okay=False, path_type=Path), required=True)
@with_appcontext
def migrate_sqlite(source):
    source = source.resolve()
    data = {}
    backup_path = source.with_name(source.name + ".before-supabase")
    if backup_path.exists():
        raise click.ClickException("Ya existe una copia de seguridad. Comprueba la migración anterior antes de repetirla.")

    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise click.ClickException("La base de origen tiene errores de integridad.")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise click.ClickException("La base de origen contiene relaciones inválidas.")
        for table in TABLES:
            records = connection.execute(f'SELECT * FROM "{table}" ORDER BY id').fetchall()
            data[table] = [dict(record) for record in records]
        with closing(sqlite3.connect(backup_path)) as backup:
            connection.backup(backup)

    try:
        result, _ = db().request("POST", "rpc/woodmetrics_import", data={"p_data": data})
    except (IntegrityError, DatabaseUnavailable) as error:
        raise click.ClickException(str(error)) from None
    for table in TABLES:
        migrated = get_records(table)
        if migrated != data[table] or result.get(table) != len(data[table]):
            raise click.ClickException(f"La comprobación de {table} no coincide. No cambies todavía la web publicada.")
        click.echo(f"{table}: {len(migrated)} registros verificados.")
    click.echo("Migración verificada. La base de origen y su copia se conservaron.")
