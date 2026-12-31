from collections import Counter

from sqlalchemy import and_, func, literal, or_, select

from .db import db
from .models import Contact, JobLevel, Person, Service, Setting, Unit
from .utils import extension, norm, sort_key


def password_min_length():
    setting = db.get(Setting, "password_min_length")
    return int(setting.value) if setting else 5


def job_levels():
    return db.scalars(
        select(JobLevel).order_by(JobLevel.sort_order, JobLevel.name)
    ).all()


def tree():
    units = {u.id: u for u in db.scalars(select(Unit))}
    return dict(
        sorted(units.items(), key=lambda item: (sort_key(item[1].name), item[0]))
    )


def ancestors(units, parent):
    result = []
    seen = set()
    while parent:
        if parent in seen:
            raise ValueError("ساختار واحدها نمی‌تواند دوری باشد.")
        seen.add(parent)
        result.append(units[parent])
        parent = units[parent].parent_id
    return result[::-1]


def unit_choices(units):
    """Group descendants under their parent, including same-named units in different branches."""
    paths = [ancestors(units, key) for key in units]
    paths.sort(key=lambda path: tuple(sort_key(node.name) for node in path))
    return [(path[-1].id, " / ".join(node.name for node in path)) for path in paths]


def closure():
    paths = select(Unit.id.label("root"), Unit.id.label("node")).cte(
        "paths", recursive=True
    )
    return paths.union_all(
        select(paths.c.root, Unit.id).join_from(
            paths, Unit, Unit.parent_id == paths.c.node
        )
    )


def counts(units):
    paths = closure()
    totals = {
        row.root: (row.people, row.services)
        for row in db.execute(
            select(
                paths.c.root,
                func.count()
                .filter(Contact.__table__.c.contact_type == 1)
                .label("people"),
                func.count()
                .filter(Contact.__table__.c.contact_type == 2)
                .label("services"),
            )
            .select_from(
                paths.join(
                    Contact.__table__,
                    and_(
                        Contact.__table__.c.organization_unit_id == paths.c.node,
                        Contact.__table__.c.deleted_at.is_(None),
                    ),
                )
            )
            .group_by(paths.c.root)
        )
    }
    children = Counter(u.parent_id for u in units.values())
    return {key: (*totals.get(key, (0, 0)), children[key]) for key in units}


def tiles(units, q):
    terms = [norm(t) for t in q.split()]
    return [u for u in units.values() if all(t in norm(u.name) for t in terms)]


def contacts(q="", unit=None, subtree=False, deleted=False):
    c, p, s, u = (model.__table__ for model in (Contact, Person, Service, Unit))
    levels = JobLevel.__table__
    ids = select(c.c.id).select_from(
        c.outerjoin(p)
        .outerjoin(s)
        .join(u, c.c.organization_unit_id == u.c.id)
        .outerjoin(levels, p.c.level_id == levels.c.id)
    )
    ids = ids.where(
        c.c.deleted_at.is_not(None) if deleted else c.c.deleted_at.is_(None)
    )
    if unit:
        if subtree:
            paths = closure()
            ids = ids.where(
                c.c.organization_unit_id.in_(
                    select(paths.c.node).where(paths.c.root == unit.id)
                )
            )
        else:
            ids = ids.where(c.c.organization_unit_id == unit.id)
    name = func.coalesce(p.c.first_name + literal(" ") + p.c.last_name, s.c.title)
    if q:
        fields = func.normalize_fa(
            name
            + literal("|")
            + func.coalesce(p.c.title, "")
            + literal("|")
            + u.c.name
            + literal("|")
            + func.coalesce(levels.c.name, "")
        )
        for raw in q.split():
            term = norm(raw)
            if not term:
                continue
            match = func.instr(fields, term) > 0
            phone = extension(raw)
            if phone and phone.isascii() and phone.isdigit():
                match = or_(match, func.instr(c.c.local_telephone, phone) > 0)
            ids = ids.where(match)
    return ids.order_by(
        c.c.contact_type,
        levels.c.sort_order,
        func.sort_fa(func.coalesce(p.c.last_name + p.c.first_name, s.c.title)),
        c.c.id,
    )


def paginate(ids, page):
    total = db.scalar(select(func.count()).select_from(ids.order_by(None).subquery()))
    pages = max(1, (total + 24) // 25)
    page = min(max(1, page), pages)
    keys = list(db.scalars(ids.offset((page - 1) * 25).limit(25)))
    rows = (
        {r.id: r for r in db.scalars(select(Contact).where(Contact.id.in_(keys)))}
        if keys
        else {}
    )
    return {
        "records": [rows[i] for i in keys if i in rows],
        "page": page,
        "pages": pages,
        "total": total,
    }


def duplicates(obj):
    person = isinstance(obj, Person)
    model = Person if person else Service
    label = Person.first_name + Person.last_name if person else Service.title
    query = select(model).where(
        model.deleted_at.is_(None),
        model.id != obj.id,
        func.normalize_fa(label) == norm(obj.display_name),
        or_(
            model.organization_unit_id == obj.organization_unit_id,
            model.local_telephone == obj.local_telephone,
        ),
    )
    with db.no_autoflush:
        return list(db.scalars(query.order_by(model.id).limit(5)))
