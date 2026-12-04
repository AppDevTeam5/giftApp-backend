"""
Entry point of the backend: creates the Flask app, connects the database
and registers the route files in routes/.

Run locally:  python app.py   (then open http://localhost:8000/)
Tables come from `flask db upgrade`, which this factory also runs on startup.
"""

import logging
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, g, request
from flask_migrate import Migrate, upgrade
from werkzeug.exceptions import HTTPException

from db import db
from routes.auth import auth_bp

# gunicorn starts with src as the working directory, so this cannot be relative.
MIGRATIONS_DIR = str(Path(__file__).resolve().parent.parent / "migrations")
ACCESS_LOGGER = "giftapp.access"


class _StdoutHandler(logging.Handler):
    """
    Writes log lines to the current sys.stdout.

    Holding onto stdout at startup would miss a later redirect, including
    the one pytest uses to capture output.
    """

    def __init__(self):
        """
        Marks this handler so the app only installs one
        """
        super().__init__()
        self._giftapp_access = True

    def emit(self, record):
        """
        Writes one formatted line to stdout
        """
        try:
            sys.stdout.write(self.format(record) + "\n")
            sys.stdout.flush()
        except Exception:
            self.handleError(record)
from routes.budget import budget_bp
from routes.dates import dates_bp
from routes.days import days_bp
from routes.events import events_bp
from routes.plans import plans_bp
from routes.friends import friends_bp
from routes.people import people_bp
from routes.profile import profile_bp
from routes.suggestions import suggestions_bp
from routes.wishlist import wishlist_bp
from utils import failure_response, success_response

load_dotenv()


def database_ready():
    """
    Runs a tiny query so the health check can tell a dead database from a live one
    """
    db.session.execute(db.text("SELECT 1"))


def install_request_logging(app):
    """
    Logs method, path, status and duration to stdout.

    The path has no query string, so a token in the query is not written out.
    The handler is added once per process, even though tests build many apps.
    """
    logger = logging.getLogger(ACCESS_LOGGER)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    # flask db upgrade loads alembic's logging config, which disables loggers
    # it does not know about. Turn this one back on for every app.
    logger.disabled = False
    if not any(getattr(handler, "_giftapp_access", False) for handler in logger.handlers):
        handler = _StdoutHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)

    @app.before_request
    def start_timer():
        """
        Remembers when this request began
        """
        g.started_at = time.perf_counter()

    @app.after_request
    def log_request(response):
        """
        Writes one access line after the response is ready
        """
        started = getattr(g, "started_at", None)
        duration_ms = 0.0 if started is None else (time.perf_counter() - started) * 1000
        logger.info(
            "%s %s %s %.1fms",
            request.method,
            request.path,
            response.status_code,
            duration_ms,
        )
        return response


def create_app(config=None):
    """
    Builds the Flask app, connects the database and registers the routes.

    `config` overrides settings. Tests pass an in-memory database here.
    The schema comes from the Alembic migrations, applied on startup.
    """
    app = Flask(__name__)
    db_filename = os.environ.get("DATABASE_FILE", "giftapp.db")
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///%s" % db_filename
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SQLALCHEMY_ECHO"] = os.environ.get("SQL_ECHO") == "1"
    if config is not None:
        app.config.update(config)

    db.init_app(app)
    Migrate(app, db, directory=MIGRATIONS_DIR)
    # `flask db init` builds this folder before any revision exists.
    versions = Path(MIGRATIONS_DIR) / "versions"
    if versions.is_dir() and any(versions.glob("*.py")):
        with app.app_context():
            upgrade(directory=MIGRATIONS_DIR)

    # Each file in routes/ is a "blueprint": a group of related routes
    for blueprint in [
        auth_bp,
        profile_bp,
        friends_bp,
        wishlist_bp,
        people_bp,
        dates_bp,
        days_bp,
        budget_bp,
        events_bp,
        plans_bp,
        suggestions_bp,
    ]:
        app.register_blueprint(blueprint)

    install_request_logging(app)

    @app.route("/")
    def health_check():
        """
        Quick check that the server is running and the database answers.

        The success body stays {"status": "ok"}. A database failure is a 500.
        """
        try:
            database_ready()
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
            return failure_response("Database unavailable", 500)
        return success_response({"status": "ok"})

    @app.errorhandler(404)
    def not_found(_error):
        """
        An unknown URL, as JSON instead of Flask's HTML page
        """
        return failure_response("Not found", 404)

    @app.errorhandler(405)
    def method_not_allowed(_error):
        """
        A method the route does not allow, as JSON instead of Flask's HTML page
        """
        return failure_response("Method not allowed", 405)

    @app.errorhandler(Exception)
    def internal_error(error):
        """
        Any unexpected crash, as JSON. HTTP errors keep their own status code.
        """
        if isinstance(error, HTTPException):
            return failure_response(error.name, error.code or 500)
        db.session.rollback()
        return failure_response("Internal server error", 500)

    return app


# gunicorn app:app and `python app.py` both use this object
app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
