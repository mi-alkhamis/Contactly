import re

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.db import db
from app.models import Contact, Person, Service, Unit, User
from app.services import counts, tree

PASSWORD = "testing-only-password"


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {
            "DATABASE": str(tmp_path / "test.db"),
            "SECRET_KEY": "test",
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
        }
    )
    config = Config("alembic.ini")
    config.attributes["engine"] = app.extensions["engine"]
    command.upgrade(config, "head")
    result = app.test_cli_runner().invoke(
        args=["create-admin", "Root"], input=f"{PASSWORD}\n{PASSWORD}\n"
    )
    assert result.exit_code == 0, result.output
    yield app
    app.extensions["engine"].dispose()


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, user="root"):
    return client.post("/admin/login", data={"username": user, "password": PASSWORD})


@pytest.fixture
def admin(client):
    assert login(client).status_code == 302
    return client


def one(app, cls):
    with app.app_context():
        return db.scalars(select(cls)).one()


@pytest.fixture
def unit(app, admin):
    assert (
        admin.post(
            "/admin/organizations/new", data={"name": "فناوري اطلاعات"}
        ).status_code
        == 302
    )
    return one(app, Unit)


def person(unit, **changes):
    return {
        "first_name": "علی",
        "last_name": "کریمی",
        "title": "مدیر فروش",
        "organization_unit_id": str(unit.id),
        "local_telephone": "۰۲۱",
        "contact_type": "1",
    } | changes


def test_public_and_auth(app, client):
    assert client.get("/").status_code == 200
    assert client.get("/admin/contacts").location == "/admin/login"
    app.config["WTF_CSRF_ENABLED"] = True
    assert login(client).status_code == 400
    form = client.get("/admin/login").text
    token = re.search('name="csrf_token" value="([^"]+)"', form)[1]
    assert (
        client.post(
            "/admin/login",
            data={"username": "ROOT", "password": PASSWORD, "csrf_token": token},
        ).location
        == "/admin/"
    )
    assert (
        client.post("/admin/organizations/new", data={"name": "X"}).status_code == 400
    )


def test_rate_limit(client):
    for _ in range(5):
        assert client.post("/admin/login").status_code == 200
    assert client.post("/admin/login").status_code == 429


@pytest.mark.parametrize("role", [1, 2])
def test_rights(app, admin, role):
    assert (
        admin.post(
            "/admin/users/new",
            data={
                "username": "tester",
                "password": PASSWORD,
                "role": str(role),
                "active": "on",
                "display_name": "آزمایش",
            },
        ).status_code
        == 302
    )
    admin.post("/admin/logout")
    assert login(admin, "tester").status_code == 302
    assert admin.get("/admin/contacts").status_code == (403 if role == 1 else 200)
    assert admin.post("/admin/settings", data={"view": "flat"}).status_code == 403
    assert admin.get("/admin/users").status_code == 403
    with app.app_context():
        user = db.scalar(select(User).where(User.username == "tester"))
        user.is_active = False
        db.commit()
    assert admin.get("/admin/").location == "/admin/login"


def test_protect_superuser(app, admin):
    root = one(app, User)
    resp = admin.post(
        f"/admin/users/{root.id}/edit",
        data={"username": "root", "role": "2", "display_name": "Root", "active": "on"},
    )
    assert "مدیر کل فعال" in resp.text
    assert one(app, User).role == 3


def test_forms(app, admin):
    for section in ["contacts", "organizations", "users", "settings", "recycle-bin"]:
        assert admin.get("/admin/" + section).status_code == 200
        if section not in ("settings", "recycle-bin"):
            assert admin.get("/admin/" + section + "/new").status_code == 200


def test_search_and_subtypes(app, admin, unit):
    assert unit.name == "فناوری اطلاعات"
    for data in [
        person(unit),
        {
            "title": "حراست اداری",
            "local_telephone": "021",
            "organization_unit_id": str(unit.id),
            "contact_type": "2",
        },
    ]:
        assert admin.post("/admin/contacts/new", data=data).status_code == 302
    p = one(app, Person)
    s = one(app, Service)
    assert p.id == p.contact_id and s.id == s.contact_id
    assert p.created_by == p.updated_by == one(app, User).id
    assert p.local_telephone == "021"
    assert "حراست اداری" in admin.get("/search?q=حراست").text
    for q in [
        "علي كريمي",
        "علِی",
        "علی‌کریمی",
        "علیکریم",
        "٠٢١",
        "۰۲۱",
        "0-21",
        "مدیر اطلاعات",
        "علی 021",
    ]:
        assert "علی کریمی" in admin.get("/search", query_string={"q": q}).text
    for q in ["%", "_", "علی حراست"]:
        assert "علی کریمی" not in admin.get("/search", query_string={"q": q}).text
    assert (
        admin.post(
            f"/admin/contacts/{s.id}/edit",
            data={
                "title": "آبدارخانه",
                "local_telephone": "220",
                "organization_unit_id": str(unit.id),
            },
        ).status_code
        == 302
    )
    assert one(app, Service).updated_at > s.updated_at
    assert app.test_cli_runner().invoke(args=["check-data"]).exit_code == 0


def test_duplicate_deletion(app, admin, unit):
    data = person(unit)
    admin.post("/admin/contacts/new", data=data)
    p = one(app, Person)
    assert admin.post(f"/admin/contacts/{p.id}/edit", data=data).status_code == 302
    assert admin.post(f"/admin/contacts/{p.id}/remove").status_code == 302
    assert one(app, Person).deleted_by == p.created_by
    assert "علی کریمی" not in admin.get("/search?q=علی").text
    assert "علی کریمی" in admin.get("/admin/recycle-bin").text
    assert admin.post("/admin/contacts/new", data=data).status_code == 302
    url = f"/admin/recycle-bin/{p.id}/remove"
    review = admin.post(url)
    token = re.search('name="confirm" value="([^"]+)"', review.text)[1]
    assert admin.post(url, data={"confirm": token}).status_code == 302
    review = admin.post("/admin/contacts/new", data=data)
    token = re.search('name="confirm" value="([^"]+)"', review.text)[1]
    assert (
        admin.post("/admin/contacts/new", data=data | {"confirm": token}).status_code
        == 302
    )
    with app.app_context():
        assert counts(tree())[unit.id] == (3, 0, 0)


def test_marketing(app, admin):
    result = app.test_cli_runner().invoke(args=["seed-demo"])
    assert result.exit_code == 0
    with app.app_context():
        units = tree()
        ids = {u.name: u.id for u in units.values()}
        marketing = ids["بازاریابی"]
        sales = ids["فروش داخلی"]
        assert counts(units)[marketing] == (36, 3, 4)
        assert counts(units)[sales] == (19, 1, 2)
    url = f"/organizations/{marketing}"
    assert "۴</span>" in admin.get(url).text
    assert "۳۹</span>" in admin.get(url + "?scope=subtree").text
    assert "صفحه" in admin.get(url + "?scope=subtree&page=2").text
    assert (
        "حلقه"
        in admin.post(
            f"/admin/organizations/{marketing}/edit",
            data={"name": "بازاریابی", "parent_id": str(sales)},
        ).text
    )
    assert (
        admin.post("/admin/organizations/new", data={"name": "بازاریابی"}).status_code
        == 200
    )
    assert (
        admin.post(
            f"/admin/organizations/{ids['تدارکات']}/edit",
            data={"name": "تدارکات", "parent_id": str(ids["امور مالی"])},
        ).status_code
        == 302
    )
    admin.post(f"/admin/organizations/{marketing}/remove")
    with app.app_context():
        assert counts(tree())[marketing] == (29, 3, 3)
    assert (
        admin.post("/admin/settings", data={"view": "hierarchical"}).status_code == 302
    )
    assert "فروش تهران" not in admin.get("/").text
    assert "فروش تهران" in admin.get("/?view=flat").text


def test_database_guards(app, admin, unit):
    admin.post("/admin/contacts/new", data=person(unit))
    with app.app_context():
        assert db.scalar(text("PRAGMA foreign_keys")) == 1
        for sql in [
            "UPDATE contacts SET contact_type=2",
            "UPDATE users SET role=5",
            "UPDATE contacts SET organization_unit_id='bad'",
            "DELETE FROM people",
            "INSERT INTO services SELECT id,'test' FROM contacts",
        ]:
            with pytest.raises(IntegrityError):
                db.execute(text(sql))
            db.rollback()
        db.execute(text("DELETE FROM contacts"))
        assert not db.scalar(select(Person))
        db.rollback()
        assert db.scalar(select(Contact))


def test_admin_cli_retries_and_login(app, client):
    runner = app.test_cli_runner()
    valid = "abcde"
    result = runner.invoke(
        args=["create-admin", "admin1"],
        input=f"tiny\n{valid}\nmismatch\n{valid}\n{valid}\n",
    )
    assert result.exit_code == 0, result.output
    assert "Password must be at least 5 characters" in result.output
    assert "Passwords do not match" in result.output
    assert "Created super admin 'admin1'" in result.output
    assert valid not in result.output
    response = client.post(
        "/admin/login", data={"username": "admin1", "password": valid}
    )
    assert response.location == "/admin/"
    assert client.get("/admin/users").status_code == 200


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        (["ROOT"], "already exists"),
        (["bad name"], "without spaces"),
        (["admin1", "--password", "tiny"], "at least 5 characters"),
    ],
)
def test_admin_cli_rejects_invalid_arguments(app, args, reason):
    result = app.test_cli_runner().invoke(args=["create-admin", *args])
    assert result.exit_code == 1
    assert reason in result.output
    assert "Repeat for confirmation" not in result.output
    assert one(app, User).username == "root"


def test_password_setting(app, admin):
    assert 'minlength="5"' in admin.get("/admin/users/new").text
    data = {
        "username": "five",
        "password": "abcde",
        "active": "on",
        "role": "1",
        "display_name": "Five",
    }
    assert admin.post("/admin/users/new", data=data).status_code == 302
    for value in ("9", "0", "129", "bad"):
        admin.post(
            "/admin/settings", data={"view": "flat", "password_min_length": value}
        )
        assert 'minlength="9"' in admin.get("/admin/users/new").text
    assert (
        "۹ نویسه"
        in admin.post("/admin/users/new", data=data | {"username": "other"}).text
    )
    cli = app.test_cli_runner()
    result = cli.invoke(args=["create-admin", "another", "--password", "abcde"])
    assert result.exit_code == 1 and "at least 9 characters" in result.output
    assert (
        cli.invoke(
            args=["create-admin", "another", "--password", "123456789"]
        ).exit_code
        == 0
    )
    admin.post("/admin/logout")
    assert admin.post("/admin/login", data=data).location == "/"


def test_extend_demo(app):
    runner = app.test_cli_runner()
    args = ["seed-demo", "--people", "4000", "--services", "100", "--extend"]
    assert runner.invoke(args=["seed-demo"]).exit_code == 0
    with app.app_context():
        existing = set(db.scalars(select(Contact.id)))
    result = runner.invoke(args=args)
    assert result.exit_code == 0, result.output
    assert "Added 3760 employees and 73 services" in result.output
    result = runner.invoke(args=args)
    assert result.exit_code == 0 and "Added 0 employees and 0 services" in result.output
    with app.app_context():
        assert existing <= set(db.scalars(select(Contact.id)))
        assert len(set(db.scalars(select(Contact.local_telephone)))) == 4100
        units = tree()
        totals = counts(units)
        roots = [totals[k] for k, u in units.items() if not u.parent_id]
        assert sum(r[0] for r in roots) == 4000
        assert sum(r[1] for r in roots) == 100
        tehran = next(u for u in units.values() if u.name == "فروش تهران")
        assert units[units[tehran.parent_id].parent_id].name == "بازاریابی"
        assert totals[tehran.id][0] > 8 and totals[tehran.id][1] > 1


def test_extend_rejects_unrelated_directory(app, unit):
    result = app.test_cli_runner().invoke(args=["seed-demo", "--extend"])
    assert result.exit_code == 1 and "Demo hierarchy not found" in result.output
    assert one(app, Unit).id == unit.id


def test_company_directory(app, client):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["seed-company"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        units = tree()
        totals = counts(units)
        roots = [totals[k] for k, u in units.items() if u.parent_id is None]
        assert len(units) == 90 and len(roots) == 10
        assert sum(r[0] for r in roots) == 4000
        assert sum(r[1] for r in roots) == 100
        assert len(set(db.scalars(select(Contact.local_telephone)))) == 4100
        assert (
            len(set(db.execute(select(Person.first_name, Person.last_name)).all()))
            == 4000
        )
        shifts = [u for u in units.values() if u.name == "شیفت صبح"]
        assert {units[u.parent_id].name for u in shifts} == {
            "خط تولید یخچال",
            "خط تولید لباسشویی",
        }
        line = next(u for u in shifts if units[u.parent_id].name == "خط تولید یخچال")
        assert totals[line.id] == (186, 1, 0)
        assert (
            units[units[units[line.parent_id].parent_id].parent_id].name
            == "تولید و بهره‌برداری"
        )
    assert 'data-view="hierarchical"' in client.get("/").text
    assert "مرکز عملیات شبکه" in client.get("/search", query_string={"q": "۱۸۱۱"}).text
    assert runner.invoke(args=["check-data"]).exit_code == 0
    again = runner.invoke(args=["seed-company"])
    assert again.exit_code == 1 and "not empty" in again.output
