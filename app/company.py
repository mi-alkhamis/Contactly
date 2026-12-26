"""Curated, fictional Persian company directory, independent of the small test fixture."""

import csv
from itertools import product
from pathlib import Path
from random import Random

import click
from sqlalchemy import select, text

from .db import db
from .demo import FIRST, LAST, demo_audit
from .models import Contact, Person, Service, Setting, Unit

STRUCTURE = Path(__file__).with_name("fixtures") / "company.csv"


def seed_company_directory():
    db.execute(text("BEGIN IMMEDIATE"))
    if db.scalar(select(Unit.id).limit(1)) or db.scalar(select(Contact.id).limit(1)):
        raise click.ClickException(
            "This directory is not empty. Choose a new CONTACTLY_DB and run alembic upgrade head."
        )

    audit = demo_audit()
    rng = Random(1403)
    names = list(product(FIRST, LAST))
    rng.shuffle(names)
    units = {}
    people = services = 0
    extension = 1000

    with STRUCTURE.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            # Dotted codes identify ancestry independently of repeated team names.
            code = row["code"]
            parent = code.rpartition(".")[0]
            unit = Unit(
                name=row["name"],
                parent_id=units[parent] if parent else None,
                **audit,
            )
            db.add(unit)
            db.flush()
            units[code] = unit.id
            common = {"organization_unit_id": unit.id, **audit}

            # Reserve the beginning of each team's number block for public lines.
            extension = (extension + 9) // 10 * 10
            for title in filter(None, row["services"].split("|")):
                db.add(Service(title=title, local_telephone=str(extension), **common))
                services += 1
                extension += 1

            roles = row["roles"].split("|")
            for i in range(int(row["people"])):
                first, last = names.pop()
                db.add(
                    Person(
                        first_name=first,
                        last_name=last,
                        title=row["leader"] if i == 0 else rng.choice(roles),
                        local_telephone=str(extension),
                        **common,
                    )
                )
                people += 1
                extension += 1

    if (people, services) != (4000, 100):
        raise click.ClickException(
            "Unexpected company fixture totals. No changes saved."
        )
    if db.get(Setting, "organization_view") is None:
        db.add(
            Setting(
                key="organization_view",
                value="hierarchical",
                updated_by=audit["created_by"],
            )
        )
    db.commit()
    click.echo(
        f"Created {people} employees and {services} services in {len(units)} units."
    )
