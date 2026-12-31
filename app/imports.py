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
        current_app.secret_key, salt="department-import-v1-" + stage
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


def mapping_page(data, token, selected, errors=None):
    headers = data["headers"]
    return {
        "source": token,
        "headers": headers,
        "person": data["person"],
        "path": data["path"],
        "labels": {field: LABELS[field] for field in fields(data["person"])},
        "sample": data["rows"][:3],
        "selected": selected,
        "errors": errors,
        "default_name": data["levels"].get(data["default"]),
    }


def upload():
    kind = request.form.get("contact_type")
    if kind not in ("1", "2"):
        abort(400)
    person = kind == "1"
    unit = request.form.get("organization_unit_id", type=UUID)
    path, levels = context_for(unit, person)
    default = request.form.get("level_id", str(DEFAULT_LEVEL_ID)) if person else None
    if person and default not in levels:
        raise ValueError("سطح شغلی نامعتبر است.")
    headers, rows = read_contacts(request.files.get("file"))
    nonce = secrets.token_urlsafe()
    session["import_nonce"] = nonce
    data = {
        "nonce": nonce,
        "actor": str(current_user.id),
        "unit": str(unit),
        "path": path,
        "person": person,
        "levels": levels,
        "default": default,
        "headers": headers,
        "rows": rows,
    }
    return mapping_page(data, seal("source", data), suggestions(headers, person))


def preview():
    data = unseal("source")
    person = data["person"]
    selected = {name: request.form.get("map_" + name, "") for name in fields(person)}
    mapping = {}
    for key, value in selected.items():
        if key == "title" and not value:
            continue
        if (
            value not in {str(i) for i in range(len(data["headers"]))}
            or int(value) in mapping.values()
        ):
            return mapping_page(
                data,
                request.form["source"],
                selected,
                ["برای هر فیلد الزامی یک ستون متفاوت انتخاب کنید."],
            )
        mapping[key] = int(value)
    records, errors = parse_rows(data["rows"], person, mapping)
    if errors:
        return mapping_page(data, request.form["source"], selected, errors)
    warnings = existing_matches(records, person, UUID(data["unit"]))
    data.pop("headers")
    data.update(rows=records, warnings=list(warnings))
    return {
        "token": seal("preview", data),
        "records": records,
        "person": person,
        "path": data["path"],
        "default": data["default"],
        "warnings": warnings,
        "level_options": data["levels"],
    }


def confirm():
    data = unseal("preview")
    unit = UUID(data["unit"])
    person = data["person"]
    path, levels = context_for(unit, person)
    records = data["rows"]
    if (
        path != data["path"]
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
