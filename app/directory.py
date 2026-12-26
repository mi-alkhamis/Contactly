from flask import Blueprint, abort, redirect, render_template, request

from .db import db
from .models import Setting
from .services import ancestors, contacts, counts, paginate, tiles, tree

bp = Blueprint("directory", __name__)


@bp.get("/")
@bp.get("/organizations/<uuid:unit_id>")
@bp.get("/search")
def browse(unit_id=None):
    search = request.path == "/search"
    q = request.args.get("q", "").strip()[:120] if search else ""
    if search and not q:
        return redirect("/")
    units = tree()
    unit = units.get(unit_id)
    if unit_id and not unit:
        abort(404)
    setting = db.get(Setting, "organization_view")
    default = setting.value if setting else "flat"
    view = request.args.get("view", default)
    if view not in ("flat", "hierarchical"):
        view = default
    subtree = request.args.get("scope") == "subtree"
    visible = (
        tiles(units, q)
        if search
        else [
            u
            for u in units.values()
            if (not unit and view == "flat") or u.parent_id == unit_id
        ]
    )
    listing = (
        paginate(contacts(q, unit, subtree), request.args.get("page", 1, type=int))
        if unit or q
        else {}
    )
    return render_template(
        "directory.html",
        unit=unit,
        units=units,
        visible=visible,
        counts=counts(units),
        q=q,
        view=view,
        default=default,
        subtree=subtree,
        trail=ancestors(units, unit_id),
        **listing,
    )
