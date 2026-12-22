import click
from flask import Flask
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

from config import Config

# =========================================================
# FLASK EXTENSIONS
# =========================================================

db = SQLAlchemy()

login_manager = LoginManager()

csrf = CSRFProtect()


# =========================================================
# LOGIN CONFIGURATION
# =========================================================

login_manager.login_view = "main.login"
login_manager.login_message_category = "info"


@login_manager.user_loader
def load_user(user_id):

    from app.models import User

    try:

        user = db.session.get(User, int(user_id))

        if user is None:
            return None

        # Prevent deactivated customers from continuing
        # to use an existing authenticated session.
        if user.role == "customer" and not user.is_active:
            return None

        return user

    except (TypeError, ValueError):

        return None


# =========================================================
# APPLICATION FACTORY
# =========================================================

def create_app():

    app = Flask(__name__)

    # Load application configuration.
    app.config.from_object(Config)

    # Initialize extensions.
    db.init_app(app)

    login_manager.init_app(app)

    csrf.init_app(app)

    # Register application routes.
    from app.routes import main

    app.register_blueprint(main)

    # =====================================================
    # DATABASE INITIALIZATION
    # =====================================================

    with app.app_context():

        # Import models so SQLAlchemy registers all tables.
        from app import models as _models  # noqa: F401

        database_uri = app.config["SQLALCHEMY_DATABASE_URI"]

        is_sqlite = database_uri.startswith("sqlite:")

        auto_create_db = app.config.get(
            "AUTO_CREATE_DB",
            False
        )

        # Automatic table creation is permitted only when
        # explicitly enabled for SQLite development.
        #
        # TiDB production tables are already managed and
        # must not be automatically created or modified.
        if auto_create_db and is_sqlite:

            db.create_all()

            app.logger.info(
                "SQLite database initialization completed."
            )

        else:

            app.logger.info(
                "Automatic database table creation disabled."
            )

        app.logger.info(
    "Application database configured: %s",
    app.config.get("DATABASE_TYPE", "Unknown")
)

    # =====================================================
    # ADMINISTRATOR ACCOUNT CREATION COMMAND
    # =====================================================

    @app.cli.command("create-admin")
    def create_admin():

        from sqlalchemy import select

        from app.models import User

        click.echo("\n====================================")
        click.echo("     MARTOQUINZ BANK ADMIN SETUP")
        click.echo("====================================\n")

        username = click.prompt(
            "Administrator username"
        ).strip()

        email = click.prompt(
            "Administrator email"
        ).strip().lower()

        if not username or not email:

            click.echo(
                "\nUsername and email are required."
            )

            return

        existing_user = db.session.scalar(
            select(User).where(
                (User.username == username) |
                (User.email == email)
            )
        )

        if existing_user:

            click.echo(
                "\nUsername or email already exists."
            )

            return

        password = click.prompt(
            "Create administrator password",
            hide_input=True,
            confirmation_prompt=True
        )

        if len(password) < 12:

            click.echo(
                "\nPassword must contain at least 12 characters."
            )

            return

        admin = User(
            username=username,
            email=email,
            role="admin",
            is_active=True
        )

        admin.set_password(password)

        try:

            db.session.add(admin)

            db.session.commit()

            click.echo(
                "\nAdministrator account created successfully!"
            )

            click.echo(f"Username: {username}")
            click.echo(f"Email: {email}")
            click.echo("Role: ADMIN")

        except Exception:

            db.session.rollback()

            app.logger.exception(
                "Administrator account creation failed."
            )

            click.echo(
                "\nAdministrator creation failed. "
                "Check the application logs."
            )

    return app