"""
Entry point of the backend: creates the Flask app, connects the database
and registers the route files in routes/.

Run locally:  python app.py   (then open http://localhost:8000/)
"""

import os

from dotenv import load_dotenv
from flask import Flask
from werkzeug.exceptions import HTTPException

from db import db
from routes.auth import auth_bp
from routes.budget import budget_bp
from routes.dates import dates_bp
from routes.events import events_bp
from routes.friends import friends_bp
from routes.people import people_bp
from routes.profile import profile_bp
from routes.suggestions import suggestions_bp
from routes.wishlist import wishlist_bp
from utils import failure_response, success_response

load_dotenv()


def create_app(config=None):
    """
    Builds the Flask app, connects the database and registers the routes.

    `config` overrides settings. Tests pass an in-memory database here.
    """
    app = Flask(__name__)
    db_filename = os.environ.get("DATABASE_FILE", "giftapp.db")
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///%s" % db_filename
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SQLALCHEMY_ECHO"] = os.environ.get("SQL_ECHO") == "1"
    if config is not None:
        app.config.update(config)

    db.init_app(app)
    with app.app_context():
        db.create_all()

    # Each file in routes/ is a "blueprint": a group of related routes
    for blueprint in [
        auth_bp,
        profile_bp,
        friends_bp,
        wishlist_bp,
        people_bp,
        dates_bp,
        budget_bp,
        events_bp,
        suggestions_bp,
    ]:
        app.register_blueprint(blueprint)

    @app.route("/")
    def health_check():
        """
        Quick check that the server is running
        """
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
