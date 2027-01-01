"""One department and contact type per import, with a signed review step."""

import secrets
from uuid import UUID

from flask import abort, current_app, flash, redirect, request, session
from flask_login import current_user
from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import select

from .contact_files import LABELS, fields, parse_rows, read_contacts, suggestions
from .db import db
from .models import DEFAULT_LEVEL_ID, Person, Service
from .services import ancestors, job_levels, tree
from .utils import fa, norm


def existing_matches(records, person, unit_id):
    """Match manual duplicate rules in one pass. Extensions can be shared."""
    model = Person if person else Service
    label = Person.first_name + Person.last_name if person else Service.title
    used_names = set()
    used_numbers = set()
    for name, unit, number in db.execute(
        select(label, model.organization_unit_id, model.local_telephone)
        .select_from(model)
        .where(model.deleted_at.is_(None))
    ):
        key = norm(name)
        if unit == unit_id:
            used_names.add(key)
        used_numbers.add((key, number))
    warnings = {}
    for index, first, last, phone, _ in records:
        key = norm(first + last)
        if key in used_names or (key, phone) in used_numbers:
            warnings[index] = "مخاطب مشابه"
        used_names.add(key)
        used_numbers.add((key, phone))
    return warnings


def context_for(unit_id, person):
    units = tree()
    if unit_id not in units:
        raise ValueError("واحد سازمانی را دوباره انتخاب کنید.")
    path = " / ".join(u.name for u in ancestors(units, unit_id))
    levels = {str(level.id): level.name for level in job_levels()} if person else {}
    return path, levels


def signer(stage):
    return URLSafeTimedSerializer(
        current_app.secret_key, salt="department-import-v2-" + stage
    )


def seal(stage, data):
    token = signer(stage).dumps(data)
    if len(token) > 4 * 1024 * 1024:
        raise ValueError("اندازهٔ داده زیاد است. فایل را به بخش‌های کوچک‌تر تقسیم کنید.")
    return token


def unseal(stage):
    try:
        data = signer(stage).loads(request.form.get(stage, ""), max_age=900)
    except BadData as exc:
        raise ValueError(
            "پیش‌نمایش نامعتبر یا منقضی است. فایل را دوباره بررسی کنید."
        ) from exc
    if data["actor"] != str(current_user.id) or data["nonce"] != session.get(
        "import_nonce"
    ):
        abort(400)
    return data


def upload_page(data):
    return {
        "resume": seal("resume", data),
        "filename": data["filename"],
        "saved_type": "1" if data["person"] else "2",
        "saved_unit": data["unit"],
        "saved_level": data["default"],
    }


def mapping_page(data, errors=None):
    return {
        "source": seal("source", data),
        "headers": data["headers"],
        "person": data["person"],
        "path": data["path"],
        "filename": data["filename"],
        "labels": {field: LABELS[field] for field in fields(data["person"])},
        "sample": data["rows"][:3],
        "selected": data["selected"],
        "errors": errors,
        "default_name": data["levels"].get(data["default"]),
    }


def upload(saved=None):
    kind = request.form.get("contact_type")
    if kind not in ("1", "2"):
        abort(400)
    person = kind == "1"
    unit = request.form.get("organization_unit_id", type=UUID)
    path, levels = context_for(unit, person)
    default = request.form.get("level_id", str(DEFAULT_LEVEL_ID)) if person else None
    if person and default not in levels:
        raise ValueError("سطح شغلی نامعتبر است.")
    file = request.files.get("file")
    if saved and not file:
        data = saved.copy()
    else:
        headers, rows = read_contacts(file)
        data = {
            "actor": str(current_user.id),
            "filename": file.filename.replace("\\", "/").split("/")[-1][:255],
            "headers": headers,
            "rows": rows,
        }
    if data.get("person") != person:
        data["selected"] = suggestions(data["headers"], person)
        data.pop("review", None)
    data.update(
        nonce=secrets.token_urlsafe(),
        person=person,
        unit=str(unit),
        path=path,
        levels=levels,
        default=default,
    )
    page = mapping_page(data)
    session["import_nonce"] = data["nonce"]
    return page


def previous_step():
    if request.form["back"] == "upload":
        data = unseal("source")
        data["selected"] = selected_columns(data)
        return upload_page(data)
    if request.form["back"] != "mapping":
        abort(400)
    data = unseal("preview")
    # Use file row numbers, including skipped blank rows, as stable identifiers.
    included = set(request.form.getlist("include"))
    review = {"included": [], "overrides": {}, "warnings": data.pop("warnings")}
    for number, _ in data["rows"]:
        key = str(number)
        if key in included:
            review["included"].append(number)
        level = request.form.get(f"level_{key}")
        if level in data["levels"] and level != data["default"]:
            review["overrides"][key] = level
    data["review"] = review
    return mapping_page(data)


def selected_columns(data):
    available = {str(i) for i in range(len(data["headers"]))}
    selected = {}
    for name in fields(data["person"]):
        value = request.form.get("map_" + name, "")
        selected[name] = value if value in available else ""
    return selected


def mapped_rows(data):
    mapping = {key: int(value) for key, value in data["selected"].items() if value}
    return parse_rows(data["rows"], data["person"], mapping)


def preview():
    data = unseal("source")
    person = data["person"]
    selected = selected_columns(data)
    data["selected"] = selected
    columns = [value for value in selected.values() if value]
    missing = any(not value for key, value in selected.items() if key != "title")
    if missing or len(columns) != len(set(columns)):
        return mapping_page(data, ["برای هر فیلد الزامی یک ستون متفاوت انتخاب کنید."])
    records, errors = mapped_rows(data)
    if errors:
        return mapping_page(data, errors)
    warnings = existing_matches(records, person, UUID(data["unit"]))
    review = data.pop("review", None)
    if review is None:
        included = {row[0] for row in records if row[0] not in warnings}
        overrides = {}
    else:
        # A changed mapping or department may introduce new duplicate warnings.
        new_warnings = set(warnings).difference(review["warnings"])
        included = set(review["included"]) - new_warnings
        overrides = review["overrides"]
    data["warnings"] = list(warnings)
    return {
        "token": seal("preview", data),
        "filename": data["filename"],
        "records": records,
        "person": person,
        "path": data["path"],
        "default": data["default"],
        "included": included,
        "overrides": overrides,
        "warnings": warnings,
        "level_options": data["levels"],
    }


def import_step():
    if "back" in request.form:
        return previous_step()
    if "source" in request.form:
        return preview()
    saved = unseal("resume") if "resume" in request.form else None
    try:
        return upload(saved)
    except ValueError as exc:
        if not saved:
            raise
        flash(str(exc), "danger")
        return upload_page(saved)


def confirm():
    data = unseal("preview")
    unit = UUID(data["unit"])
    person = data["person"]
    path, levels = context_for(unit, person)
    # The preview signs the original rows and mapping together, so Back can
    # restore even unmapped columns without carrying two copies of the file.
    records, errors = mapped_rows(data)
    if (
        errors
        or path != data["path"]
        or levels != data["levels"]
        or list(existing_matches(records, person, unit)) != data["warnings"]
    ):
        raise ValueError("اطلاعات دفترچه تغییر کرده است. فایل را دوباره بررسی کنید.")
    selected = set(request.form.getlist("include"))
    if not selected or not selected.issubset({str(r[0]) for r in records}):
        raise ValueError("حداقل یک ردیف معتبر را انتخاب کنید.")
    for number, first, last, phone, title in records:
        if str(number) not in selected:
            continue
        if person:
            key = request.form.get(f"level_{number}")
            if key not in levels:
                raise ValueError("سطح شغلی نامعتبر است.")
            obj = Person(
                first_name=first, last_name=last, title=title, level_id=UUID(key)
            )
        else:
            obj = Service(title=first)
        obj.organization_unit_id = unit
        obj.local_telephone = phone
        obj.stamp(current_user.id)
        db.add(obj)
    db.commit()
    session.pop("import_nonce", None)
    flash(
        f"{fa(len(selected))} مخاطب در {path} ثبت شد. {fa(len(records) - len(selected))} ردیف کنار گذاشته شد.",
        "success",
    )
    return redirect("/admin/contacts")
