import click
from werkzeug.security import generate_password_hash
from .models import save_record


def register_commands(app):
    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin(email, password):
        if not 10 <= len(password) <= 128:
            raise click.ClickException("Usa entre 10 y 128 caracteres.")
        from .services import email as validate_email

        try:
            email = validate_email({"email": email})
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
        try:
            save_record("users", {
                "name": "Administrador",
                "email": email,
                "password": generate_password_hash(password),
                "role": "admin",
            })
        except Exception as exc:
            raise click.ClickException(
                "No se pudo crear el usuario; revisa si el correo ya existe."
            ) from exc
        click.echo("Administrador creado.")

    from .migration import migrate_sqlite
    app.cli.add_command(migrate_sqlite)
