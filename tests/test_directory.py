import re
from io import BytesIO

import pytest
from alembic import command
from alembic.config import Config
from openpyxl import load_workbook
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.db import db, engine_for
from app.models import DEFAULT_LEVEL_ID, Contact, JobLevel, Person, Service, Unit, User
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
    for page in ("import", "import/template/csv", "levels"):
        assert admin.get("/admin/" + page).status_code == (403 if role == 1 else 200)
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
    for section in [
        "contacts",
        "organizations",
        "levels",
        "users",
        "settings",
        "recycle-bin",
    ]:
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
            "UPDATE people SET level_id='bad'",
            "UPDATE people SET level_id=NULL",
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


def test_level_migration_preserves_title_and_guards(tmp_path):
    engine = engine_for(tmp_path / "legacy.sqlite3")
    config = Config("alembic.ini")
    config.attributes["engine"] = engine
    try:
        command.upgrade(config, "0002")
        with engine.begin() as conn:
            actor = conn.execute(
                User.__table__.insert().values(
                    username="admin", display_name="Admin", password_hash="!", role=3
                )
            ).inserted_primary_key[0]
            unit_id = conn.execute(
                Unit.__table__.insert().values(
                    name="فروش", created_by=actor, updated_by=actor
                )
            ).inserted_primary_key[0]
            key = conn.execute(
                Contact.__table__.insert().values(
                    contact_type=1,
                    organization_unit_id=unit_id,
                    local_telephone="025",
                    created_by=actor,
                    updated_by=actor,
                )
            ).inserted_primary_key[0]
            conn.execute(
                text(
                    "INSERT INTO people (contact_id,first_name,last_name,title) VALUES (:id,'علی','کریمی','مدیر فروش')"
                ),
                {"id": key.hex},
            )
        command.upgrade(config, "head")
        with engine.connect() as conn:
            assert conn.execute(
                text("SELECT contact_id,title,level_id FROM people")
            ).one() == (key.hex, "مدیر فروش", DEFAULT_LEVEL_ID.hex)
            assert (
                conn.scalar(
                    text(
                        "SELECT count(*) FROM sqlite_master WHERE type='trigger' AND tbl_name='people'"
                    )
                )
                == 3
            )
            assert not conn.execute(text("PRAGMA foreign_key_check")).all()
    finally:
        engine.dispose()


def test_manual_optional_title_and_levels(app, admin, unit):
    assert (
        admin.post("/admin/contacts/new", data=person(unit, title="")).status_code
        == 302
    )
    p = one(app, Person)
    assert p.title is None and p.level_id == DEFAULT_LEVEL_ID
    assert "علی کریمی" in admin.get("/search", query_string={"q": "کارشناس"}).text
    admin.post("/admin/levels/new", data={"name": "مشاور", "sort_order": "1"})
    with app.app_context():
        level = db.scalar(select(JobLevel.id).where(JobLevel.name == "مشاور"))
    assert level
    assert (
        admin.post(
            f"/admin/contacts/{p.id}/edit", data=person(unit, level_id=str(level))
        ).status_code
        == 302
    )
    assert one(app, Person).level_id == level
    for protected in [DEFAULT_LEVEL_ID, level]:
        admin.post(f"/admin/levels/{protected}/remove")
        with app.app_context():
            assert db.get(JobLevel, protected) is not None


def import_file(admin, unit, payload, filename="contacts.csv", kind="1"):
    response = admin.post(
        "/admin/import",
        data={
            "contact_type": kind,
            "organization_unit_id": str(unit.id),
            "file": (BytesIO(payload), filename),
        },
    )
    assert response.status_code == 200
    return response.text


def hidden_value(html, name):
    return re.search(rf'name="{name}" value="([^"]+)"', html)[1]


def test_map_csv_confirm_levels_and_duplicates(app, admin, unit):
    assert (
        admin.get("/admin/import/template/csv").data.decode("utf-8-sig").strip()
        == "نام,نام خانوادگی,شماره داخلی"
    )
    payload = "خط,فامیل,اسم,شغل,بخش\n۰۲۱,کریمی,علی,,دیگر\n021,محمدی,سارا,مدیر فروش,دیگر\n022,كريمي,علي,,دیگر".encode()
    html = import_file(admin, unit, payload)
    assert "فامیل" in html
    source = hidden_value(html, "source")
    mapping = {
        "source": source,
        "map_first_name": "2",
        "map_last_name": "1",
        "map_extension": "0",
        "map_title": "3",
    }
    invalid = admin.post("/admin/import", data=mapping | {"map_extension": "1"})
    assert "ستون متفاوت" in invalid.text
    review = admin.post("/admin/import", data=mapping)
    assert review.text.count("مخاطب مشابه") == 1
    assert re.search('name="include" value="4" [^>]*checked', review.text) is None
    with app.app_context():
        assert db.scalar(select(Contact)) is None
        manager = db.scalar(select(JobLevel.id).where(JobLevel.name == "مدیر"))
    form = {
        "preview": hidden_value(review.text, "preview"),
        "include": ["2", "3"],
        "level_2": str(DEFAULT_LEVEL_ID),
        "level_3": str(manager),
    }
    confirm = "/admin/import/confirm"
    assert (
        admin.post(confirm, data=form | {"preview": "invalid"}).location
        == "/admin/import"
    )
    assert (
        admin.post(confirm, data=form | {"level_3": "invalid"}).location
        == "/admin/import"
    )
    with app.app_context():
        assert db.scalar(select(Contact)) is None
    assert admin.post(confirm, data=form).location == "/admin/contacts"
    assert admin.post(confirm, data=form).status_code == 400
    with app.app_context():
        people = db.scalars(select(Person)).all()
        assert len(people) == 2
        assert all(
            p.organization_unit_id == unit.id
            and p.local_telephone == "021"
            and p.created_by == p.updated_by
            for p in people
        )
        assert {(p.first_name, p.title, p.level_id) for p in people} == {
            ("علی", None, DEFAULT_LEVEL_ID),
            ("سارا", "مدیر فروش", manager),
        }
    result = admin.get("/search?q=021").text
    assert result.index("سارا محمدی") < result.index("علی کریمی")


def test_service_xlsx_under_nested_unit(app, admin, unit):
    admin.post(
        "/admin/organizations/new", data={"name": "شبکه", "parent_id": str(unit.id)}
    )
    with app.app_context():
        child = db.scalar(select(Unit).where(Unit.parent_id == unit.id))
    assert "فناوری اطلاعات / شبکه" in admin.get("/admin/import").text
    template = admin.get("/admin/import/template/xlsx?type=2")
    workbook = load_workbook(BytesIO(template.data))
    sheet = workbook.active
    assert sheet.max_column == 2 and sheet.column_dimensions["B"].number_format == "@"
    sheet.append(["حراست اداری", 23])
    sheet["B2"].number_format = "0000"
    buf = BytesIO()
    workbook.save(buf)
    workbook.close()
    html = import_file(admin, child, buf.getvalue(), "phone.xlsx", "2")
    assert 'name="map_first_name"' not in html
    preview = admin.post(
        "/admin/import",
        data={
            "source": hidden_value(html, "source"),
            "map_service_name": "0",
            "map_extension": "1",
        },
    )
    assert 'name="level_2"' not in preview.text
    form = {"preview": hidden_value(preview.text, "preview"), "include": "2"}
    assert admin.post("/admin/import/confirm", data=form).location == "/admin/contacts"
    service = one(app, Service)
    assert service.title == "حراست اداری" and service.organization_unit_id == child.id
    assert service.local_telephone == "0023"


def test_import_rejects_invalid_rows_and_stale_preview(app, admin, unit):
    mapping = {"map_first_name": "0", "map_last_name": "1", "map_extension": "2"}

    def review(number):
        html = import_file(
            admin, unit, f"first,last,phone\nعلی,کریمی,{number}".encode()
        )
        return admin.post(
            "/admin/import", data=mapping | {"source": hidden_value(html, "source")}
        ).text

    assert "ردیف ۲" in review("invalid")
    preview = hidden_value(review("021"), "preview")
    admin.post("/admin/contacts/new", data=person(unit))
    result = admin.post(
        "/admin/import/confirm",
        data={"preview": preview, "include": "2", "level_2": str(DEFAULT_LEVEL_ID)},
    )
    assert result.location == "/admin/import"
    assert one(app, Person).title == "مدیر فروش"
    assert "مخاطب مشابه" in review("021")


def test_import_back_restores_upload_mapping_and_review(app, admin, unit):
    csv = "الف,ب,ج,د\nکریمی,۰۲۱,علی,معمار\n\nاحمدی,۰۲۲,ندا,طراح"
    html = import_file(admin, unit, csv.encode(), "team.csv")
    mapping = {
        "map_first_name": "2",
        "map_last_name": "0",
        "map_extension": "1",
        "map_title": "3",
    }

    def step(**data):
        response = admin.post("/admin/import", data=data)
        assert response.status_code == 200
        return response.text

    review = step(source=hidden_value(html, "source"), **mapping)
    with app.app_context():
        manager = str(db.scalar(select(JobLevel.id).where(JobLevel.name == "مدیر")))
    back = step(
        preview=hidden_value(review, "preview"),
        back="mapping",
        include="4",
        level_2=manager,
        level_4=str(DEFAULT_LEVEL_ID),
    )
    assert 'value="3" selected>۴. د' in back
    earlier = step(source=hidden_value(back, "source"), back="upload", **mapping)
    assert "team.csv" in earlier and f'value="{unit.id}" selected' in earlier
    restored = step(
        resume=hidden_value(earlier, "resume"),
        contact_type="1",
        organization_unit_id=str(unit.id),
        level_id=str(DEFAULT_LEVEL_ID),
        file=(BytesIO(b""), ""),
    )
    assert 'value="3" selected>۴. د' in restored
    review = step(source=hidden_value(restored, "source"), **mapping)
    assert re.search('name="include" value="2" [^>]*checked', review) is None
    assert re.search('name="include" value="4" [^>]*checked', review)
    assert f'value="{manager}" selected' in review
    with app.app_context():
        assert db.scalar(select(Contact)) is None
    assert (
        admin.post(
            "/admin/import/confirm",
            data={
                "preview": hidden_value(review, "preview"),
                "include": "4",
                "level_4": str(DEFAULT_LEVEL_ID),
            },
        ).location
        == "/admin/contacts"
    )
    p = one(app, Person)
    assert (p.display_name, p.title, p.local_telephone) == ("ندا احمدی", "طراح", "022")


def test_import_back_allows_unfinished_mapping_and_replacement(admin, unit):
    html = import_file(admin, unit, "ستون,داخلی\nنگهبانی,021".encode(), kind="2")
    earlier = admin.post(
        "/admin/import",
        data={
            "back": "upload",
            "source": hidden_value(html, "source"),
            "map_service_name": "0",
            "map_extension": "0",
        },
    ).text
    assert 'value="2" selected>سرویس' in earlier
    form = {
        "contact_type": "2",
        "organization_unit_id": str(unit.id),
        "resume": hidden_value(earlier, "resume"),
    }
    invalid = admin.post(
        "/admin/import", data=form | {"file": (BytesIO(b"broken"), "bad.xlsx")}
    ).text
    assert "contacts.csv" in invalid
    new = admin.post(
        "/admin/import",
        data=form | {"file": (BytesIO("داخلی,عنوان\n033,پذیرش".encode()), "new.csv")},
    ).text
    assert "new.csv" in new and "پذیرش" in new and "نگهبانی" not in new
    assert admin.post("/admin/import", data=form).status_code == 400
