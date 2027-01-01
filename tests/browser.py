"""Exercise the real UI in installed Chrome using a disposable SQLite database."""

import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from alembic import command
from alembic.config import Config
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from app import create_app

with TemporaryDirectory() as root, sync_playwright() as pw:
    app = create_app(
        {
            "TESTING": True,
            "DATABASE": str(Path(root) / "ui.db"),
            "SECRET_KEY": secrets.token_hex(32),
        }
    )
    cfg = Config("alembic.ini")
    cfg.attributes["engine"] = app.extensions["engine"]
    command.upgrade(cfg, "head")
    password = secrets.token_hex()
    cli = app.test_cli_runner()
    assert (
        cli.invoke(
            args=["create-admin", "demo"], input=f"{password}\n{password}\n"
        ).exit_code
        == 0
    )
    assert cli.invoke(args=["seed-demo"]).exit_code == 0
    server = make_server("127.0.0.1", 0, app)
    origin = f"http://127.0.0.1:{server.server_port}"
    Thread(target=server.serve_forever, daemon=True).start()
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page()
    page.set_default_timeout(4000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on(
        "response",
        lambda resp: (
            errors.append(resp.url)
            if resp.status >= 400 or not resp.url.startswith(origin)
            else None
        ),
    )
    for width in [1360, 390]:
        page.set_viewport_size({"width": width, "height": 850})
        page.goto(origin)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator("[data-mode=hierarchical]").click()
        page.goto(origin)
        page.wait_for_selector("#layout[data-view=hierarchical]")
        assert page.locator(".tile").count() == 11
        page.locator(".reset").click()
        assert page.locator(".tile").count() == 19
        page.locator(".tile").filter(has_text="بازاریابی").first.click()
        page.get_by_text("همراه با زیرمجموعه‌ها").click()
        assert page.locator(".entry").count() == 25
        page.get_by_text("بعدی").click()
        assert page.locator(".entry").count() == 14
        page.fill("[name=q]", "حراست اداري")
        page.locator(".finder button").click()
        assert page.locator(".entry").count() == 1
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.get_by_text("ورود مدیر").click()
    page.fill("[name=username]", "demo")
    page.fill("[name=password]", password)
    page.locator(".editor button").click()
    page.get_by_text("افزودن مخاطب").click()
    page.select_option("[name=contact_type]", "2")
    assert not page.locator("[name=first_name]").is_visible()
    page.fill("[name=title]", "دفتر ویژه")
    page.select_option("[name=organization_unit_id]", index=1)
    page.fill("[name=local_telephone]", "۰۹۹")
    page.locator(".editor button").click()
    page.fill("[name=q]", "دفتر ویژه")
    page.locator(".finder button").click()
    page.locator(".entry").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.on("dialog", lambda dialog: dialog.accept())
    page.locator("[aria-label=حذف]").click()
    page.get_by_text("سطل بازیافت").click()
    page.locator("[aria-label=بازیابی]").click()
    page.get_by_text("مخاطبین", exact=True).first.click()
    page.locator('.adminnav a[href="/admin/import"]').click()
    page.select_option("[name=contact_type]", "2")
    assert not page.locator("[name=level_id]").is_visible()
    page.select_option("[name=contact_type]", "1")
    assert page.locator("[name=level_id] option:checked").inner_text() == "کارشناس"
    page.select_option("[name=organization_unit_id]", index=1)
    department = page.locator("[name=organization_unit_id]").input_value()
    page.select_option("[name=level_id]", label="مدیر")
    page.set_input_files(
        "[name=file]",
        {
            "name": "team.csv",
            "mimeType": "text/csv",
            "buffer": "تلفن,خانواده,نام,سایر\n۰۲۲,نمونه,سارا,متن\n۰۲۳,نمونه,مینا,متن".encode(),
        },
    )
    page.locator(".upload button").click()
    assert page.locator("[name=map_extension]").input_value() == "0"
    next_step = page.locator("#mapping-next")
    assert next_step.is_disabled()
    assert page.locator("#error-last_name").inner_text()
    first = page.locator('[data-output="first_name"]').first
    assert first.inner_text() == "سارا"
    page.select_option("[name=map_first_name]", "1")
    assert first.inner_text() == "نمونه"
    page.select_option("[name=map_last_name]", "1")
    assert page.locator(".mapping select.is-invalid").count() == 2
    assert next_step.is_disabled()
    page.select_option("[name=map_first_name]", "2")
    page.select_option("[name=map_extension]", "3")
    assert "شماره داخلی" in page.locator("#error-extension").inner_text()
    assert next_step.is_disabled()
    page.select_option("[name=map_extension]", "0")
    assert page.locator('[data-output="extension"]').first.inner_text() == "۰۲۲"
    next_step.click()
    page.select_option("[name=level_2]", label="سرپرست")
    page.locator('[name=include][value="3"]').uncheck()
    page.locator('[name=back][value="mapping"]').click()
    assert page.locator("[name=map_last_name]").input_value() == "1"
    page.locator('[name=back][value="upload"]').click()
    assert page.locator("[name=organization_unit_id]").input_value() == department
    assert page.locator("[name=level_id] option:checked").inner_text() == "مدیر"
    assert "team.csv" in page.locator(".retained-upload").inner_text()
    page.locator(".upload button").click()
    assert page.locator("[name=map_last_name]").input_value() == "1"
    next_step.click()
    assert not page.locator('[name=include][value="3"]').is_checked()
    assert page.locator("[name=level_2] option:checked").inner_text() == "سرپرست"
    page.locator("#import-submit").click()
    page.fill("[name=q]", "سارا نمونه")
    page.locator(".finder button").click()
    page.locator(".entry").filter(has_text="سرپرست").wait_for()
    assert not errors, errors
    browser.close()
    server.shutdown()
    app.extensions["engine"].dispose()
    print("Browser checks passed")
