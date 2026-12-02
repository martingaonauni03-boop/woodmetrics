import os
from pathlib import Path
import secrets
from flask import Flask
from dotenv import load_dotenv


def create_app(test_config=None):
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        SUPABASE_URL=os.environ.get("SUPABASE_URL", ""),
        SUPABASE_SECRET_KEY=os.environ.get("SUPABASE_SECRET_KEY", ""),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
        MAX_CONTENT_LENGTH=65536,
    )
    if test_config:
        app.config.update(test_config)
    from .controllers import bp

    app.register_blueprint(bp)
    from .presentation import number_label, input_number, date_label
    app.add_template_filter(number_label, 'num')
    app.add_template_filter(input_number, 'input_num')
    app.add_template_filter(date_label, 'short_date')
    from .seed import register_commands

    register_commands(app)
    return app
