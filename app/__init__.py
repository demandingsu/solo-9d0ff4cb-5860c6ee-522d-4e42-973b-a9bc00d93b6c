"""Flask 应用工厂。"""
from __future__ import annotations

import os

from flask import Flask

from . import db


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or os.environ.get(
        "TYPESET_DB", os.path.join(os.getcwd(), "data", "typeset.db"))
    os.makedirs(os.path.dirname(app.config["DB_PATH"]), exist_ok=True)
    db.init_db(app.config["DB_PATH"])

    from .routes import bp
    app.register_blueprint(bp)
    return app
