from collections import defaultdict, deque
from functools import wraps
from time import monotonic
from uuid import UUID

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
)
from flask_login import current_user, login_user, logout_user
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from .db import db
from .models import Contact, Person, Role, Service, Setting, Unit, User, now
from .services import (
    ancestors,
    contacts,
    duplicates,
    paginate,
    password_min_length,
    tree,
)
from .utils import canonical, extension, fa

bp = Blueprint("admin", __name__, url_prefix="/admin")
ROLES = {1: "کارمند", 2: "مدیر مخاطبین", 3: "مدیر کل"}
SECTIONS = {
    "contacts": "مخاطبین",
    "organizations": "واحدهای سازمانی",
    "recycle-bin": "سطل بازیافت",
    "users": "کاربران",
    "settings": "تنظیمات",
}


def guard(fn):
    @wraps(fn)
    def wrapped(*args, **kw):
        if not current_user.is_authenticated:
            return redirect("/admin/login")
        if current_user.role not in (Role.CONTACT_ADMIN, Role.SUPER_ADMIN):
            abort(403)
        if (
            kw.get("section") in ("users", "settings")
            and current_user.role != Role.SUPER_ADMIN
        ):
            abort(403)
        if request.method == "POST":
            # Serialize before checking hierarchy and last-admin invariants.
            db.rollback()
            db.execute(text("BEGIN IMMEDIATE"))
            if (
                not current_user.is_active
                or current_user.role == 1
                or (
                    kw.get("section") in ("users", "settings")
                    and current_user.role != 3
                )
            ):
                abort(403)
        return fn(*args, **kw)

    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        attempts = current_app.extensions.setdefault(
            "login_failures", defaultdict(deque)
        )[request.remote_addr]
        while attempts and attempts[0] < monotonic() - 300:
            attempts.popleft()
        if len(attempts) >= 5:
            abort(429)
        user = db.scalar(
            select(User).where(
                User.username == request.form.get("username", "").strip().casefold()
            )
        )
        if (
            user
            and user.is_active
            and user.check_password(request.form.get("password", ""))
        ):
            user.last_login_at = now()
            db.commit()
            attempts.clear()
            session.clear()
            session.permanent = True
            login_user(user)
            return redirect("/admin/" if user.role != 1 else "/")
        attempts.append(monotonic())
        flash("نام کاربری یا گذرواژه نادرست است.", "danger")
    return render_template("login.html")


@bp.post("/logout")
def logout():
    logout_user()
    session.clear()
    return redirect("/")


@bp.get("/")
@guard
def index():
    return redirect("/admin/contacts")


@bp.get("/<section>")
@guard
def listing(section):
    if section not in SECTIONS:
        abort(404)
    q = request.args.get("q", "").strip()[:120]
    data = {}
    if section in ("contacts", "recycle-bin"):
        data = paginate(
            contacts(q, deleted=section == "recycle-bin"),
            request.args.get("page", 1, type=int),
        )
    elif section == "users":
        data["users"] = db.scalars(select(User).order_by(User.username)).all()
    elif section == "settings":
        data["minimum"] = password_min_length()
        data["setting"] = db.get(Setting, "organization_view")
    return render_template(
        "admin.html",
        section=section,
        sections=SECTIONS,
        roles=ROLES,
        units=tree(),
        q=q,
        **data,
    )


def get(cls, key):
    return db.get(cls, key) or abort(404)


def field(name, size=150):
    value = canonical(request.form.get(name, ""))
    if not value or len(value) > size:
        raise ValueError("مقدار فیلد خالی یا بیش از حد طولانی است.")
    return value


def unit_id(name):
    try:
        key = UUID(request.form.get(name, ""))
    except ValueError:
        raise ValueError("واحد سازمانی را انتخاب کنید.") from None
    return get(Unit, key).id


def save_unit(obj):
    parent = unit_id("parent_id") if request.form.get("parent_id") else None
    if obj.id and obj in ancestors(tree(), parent):
        raise ValueError("انتخاب این واحد باعث ایجاد حلقه می‌شود.")
    obj.name = field("name")
    obj.parent_id = parent
    obj.stamp(current_user.id)


def save_user(obj):
    role = request.form.get("role", type=int)
    active = "active" in request.form
    if role not in ROLES:
        abort(400)
    removing_admin = (
        obj.role == Role.SUPER_ADMIN
        and obj.is_active
        and (not active or role != Role.SUPER_ADMIN)
    )
    if removing_admin and not db.scalar(
        select(User.id).where(
            User.role == Role.SUPER_ADMIN, User.is_active, User.id != obj.id
        )
    ):
        raise ValueError("حداقل یک مدیر کل فعال لازم است.")
    password = request.form.get("password", "")
    if password or not obj.id:
        minimum = password_min_length()
        if len(password) < minimum:
            raise ValueError(f"گذرواژه باید دست‌کم {fa(minimum)} نویسه باشد.")
        obj.set_password(password)
    obj.display_name = field("display_name")
    obj.username = field("username", 100).casefold()
    if " " in obj.username or len(obj.username) > 100:
        raise ValueError("نام کاربری باید بدون فاصله و حداکثر ۱۰۰ نویسه باشد.")
    obj.role = role
    obj.is_active = active


def save_contact(obj):
    obj.organization_unit_id = unit_id("organization_unit_id")
    obj.local_telephone = extension(field("local_telephone", 30))
    if not obj.local_telephone.isascii() or not obj.local_telephone.isdigit():
        raise ValueError("شماره داخلی را با رقم وارد کنید.")
    if isinstance(obj, Person):
        obj.first_name = field("first_name", 100)
        obj.last_name = field("last_name", 100)
    obj.title = field("title")
    obj.stamp(current_user.id)


def review(obj):
    matches = duplicates(obj)
    if not matches:
        return None
    data = [
        str(current_user.id),
        str(obj.id),
        obj.contact_type,
        str(obj.organization_unit_id),
        obj.display_name,
        obj.title,
        obj.local_telephone,
        [str(m.id) for m in matches],
    ]
    signer = URLSafeTimedSerializer(current_app.secret_key, salt="review")
    try:
        if signer.loads(request.form.get("confirm", ""), max_age=600) == data:
            return None
    except BadSignature:
        pass
    return {"matches": matches, "token": signer.dumps(data)}


@bp.route("/<section>/new", methods=["GET", "POST"])
@bp.route("/<section>/<uuid:key>/edit", methods=["GET", "POST"])
@guard
def edit(section, key=None):
    classes = {"organizations": Unit, "contacts": Contact, "users": User}
    if section not in classes:
        abort(404)
    cls = classes[section]
    if key:
        obj = get(cls, key)
        if cls == Contact and obj.deleted_at:
            abort(404)
    elif cls == Contact:
        kind = request.form.get("contact_type", "1")
        if kind not in ("1", "2"):
            abort(400)
        obj = Person() if kind == "1" else Service()
    else:
        obj = cls()
    warning = None
    if request.method == "POST":
        try:
            with db.no_autoflush:
                if section == "users":
                    save_user(obj)
                elif section == "organizations":
                    save_unit(obj)
                else:
                    save_contact(obj)
                    warning = review(obj)
            if not warning:
                db.add(obj)
                if cls is Contact:
                    db.flush()
                    detail = type(obj).__table__
                    if (
                        db.scalar(
                            select(detail.c.contact_id).where(
                                detail.c.contact_id == obj.id
                            )
                        )
                        is None
                    ):
                        raise ValueError("ذخیرهٔ اطلاعات مخاطب کامل نشد.")
                db.commit()
                flash("تغییرات ذخیره شد.", "success")
                return redirect("/admin/" + section)
        except (ValueError, IntegrityError) as exc:
            db.rollback()
            flash(
                str(exc)
                if isinstance(exc, ValueError)
                else "این نام قبلاً ثبت شده است.",
                "danger",
            )
    with db.no_autoflush:
        return render_template(
            "edit.html",
            obj=obj,
            key=key,
            section=section,
            roles=ROLES,
            sections=SECTIONS,
            units=tree(),
            warning=warning,
            minimum=password_min_length() if section == "users" else None,
        )


@bp.post("/settings")
@guard
def settings(section="settings"):
    if current_user.role != Role.SUPER_ADMIN:
        abort(403)
    mode = request.form.get("view")
    if mode not in ("flat", "hierarchical"):
        abort(400)
    if "password_min_length" in request.form:
        length = request.form.get("password_min_length", type=int)
        if length is None or not 5 <= length <= 128:
            flash("حداقل طول گذرواژه باید بین ۵ و ۱۲۸ باشد.", "danger")
            return redirect("/admin/settings")
        db.merge(
            Setting(
                key="password_min_length", value=str(length), updated_by=current_user.id
            )
        )
    db.merge(Setting(key="organization_view", value=mode, updated_by=current_user.id))
    db.commit()
    flash("تنظیمات ذخیره شد.", "success")
    return redirect("/admin/settings")


@bp.post("/<section>/<uuid:key>/remove")
@guard
def remove(section, key):
    if section == "organizations":
        obj = get(Unit, key)
        if db.scalar(select(Unit.id).where(Unit.parent_id == key)) or db.scalar(
            select(Contact.id).where(Contact.organization_unit_id == key)
        ):
            flash(
                "ابتدا زیرمجموعه‌ها و مخاطبین را منتقل کنید. موارد سطل بازیافت را بازیابی و منتقل کنید.",
                "danger",
            )
            return redirect("/admin/organizations")
        db.delete(obj)
    elif section in ("contacts", "recycle-bin"):
        obj = get(Contact, key)
        restore = section == "recycle-bin"
        if bool(obj.deleted_at) != restore:
            abort(404)
        if restore and (warning := review(obj)):
            return render_template("restore.html", warning=warning, obj=obj)
        obj.deleted_at = None if restore else now()
        obj.deleted_by = None if restore else current_user.id
        obj.stamp(current_user.id)
    else:
        abort(404)
    db.commit()
    flash("تغییرات ذخیره شد.", "success")
    return redirect("/admin/" + section)
