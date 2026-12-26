import click
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from .db import db
from .models import Role, User
from .services import password_min_length


def register(app):
    @app.cli.command("create-admin")
    @click.argument("username")
    @click.option(
        "--password", help="Omit to enter the password securely at the prompt."
    )
    def create_admin(username, password):
        """Create a local super admin using the configured password minimum."""
        username = username.strip().casefold()
        if not 1 <= len(username) <= 100 or any(c.isspace() for c in username):
            raise click.ClickException(
                "Username must be 1–100 characters without spaces."
            )

        existing = select(User.id).where(User.username == username)
        duplicate = (
            f"Username '{username}' already exists. Choose a different username."
        )
        if db.scalar(existing):
            raise click.ClickException(duplicate)
        length = password_min_length()
        # Release the database connection while waiting for interactive input.
        db.rollback()

        minimum = f"Password must be at least {length} characters."
        if password is None:
            while True:
                candidate = click.prompt(
                    f"Password (at least {length} characters)", hide_input=True
                )
                if len(candidate) < length:
                    click.echo(minimum, err=True)
                    continue
                if candidate != click.prompt(
                    "Repeat for confirmation", hide_input=True
                ):
                    click.echo("Passwords do not match. Try again.", err=True)
                    continue
                password = candidate
                break
        elif len(password) < length:
            raise click.ClickException(minimum)

        user = User(username=username, display_name=username, role=Role.SUPER_ADMIN)
        user.set_password(password)
        db.add(user)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if db.scalar(existing):
                raise click.ClickException(duplicate) from exc
            raise
        click.echo(f"Created super admin '{username}'.")

    @app.cli.command("check-data")
    def check():
        invalid = db.execute(
            text("""SELECT c.id FROM contacts c
            LEFT JOIN people p ON p.contact_id=c.id LEFT JOIN services s ON s.contact_id=c.id
            WHERE (c.contact_type=1) <> (p.contact_id IS NOT NULL)
               OR (c.contact_type=2) <> (s.contact_id IS NOT NULL) LIMIT 1""")
        ).first()
        if invalid or db.execute(text("PRAGMA foreign_key_check")).first():
            raise click.ClickException("Directory integrity check failed.")
        click.echo("OK")

    @app.cli.command("seed-demo")
    @click.option(
        "--people",
        "--size",
        type=click.IntRange(100, 100000),
        default=240,
        show_default=True,
        help="Target number of active employees.",
    )
    @click.option(
        "--services",
        type=click.IntRange(0, 10000),
        default=27,
        show_default=True,
        help="Target number of active services.",
    )
    @click.option(
        "--extend",
        is_flag=True,
        help="Top up an existing demo without changing existing records.",
    )
    def seed(people, services, extend):
        """Generate synthetic Persian contacts in a three-level organization tree."""
        from .demo import seed_directory

        seed_directory(people, services, extend)

    @app.cli.command("seed-company")
    def seed_company():
        """Populate an empty demo with a Persian appliance company (4,000 people, 100 services)."""
        from .company import seed_company_directory

        seed_company_directory()
