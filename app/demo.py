"""Deterministic offline test fixtures for the seed-demo CLI."""

import click
from sqlalchemy import func, select, text

from .db import db
from .models import Contact, Person, Service, Unit, User

# Parent indices always refer to earlier entries.
UNITS = [
    ("بازاریابی", None),
    ("فروش داخلی", 0),
    ("فروش تهران", 1),
    ("فروش شهرستان", 1),
    ("فروش خارجی", 0),
    ("تدارکات", 0),
    ("تحقیقات بازار", 0),
    ("منابع انسانی", None),
    ("فناوری اطلاعات", None),
    ("امور مالی", None),
    ("پشتیبانی", None),
    ("امور حقوقی", None),
    ("حراست", None),
    ("مدیریت", None),
    ("آموزش", None),
    ("روابط عمومی", None),
    ("شبکه", 8),
    ("توسعه نرم‌افزار", 8),
    ("انبار", None),
]

FIRST = [
    "علی",
    "مریم",
    "محمدرضا",
    "نازنین",
    "سارا",
    "کیوان",
    "پویان",
    "الهام",
    "بهار",
    "سعید",
    "امین",
    "آیدا",
    "نیما",
    "مهدی",
    "امیر",
    "سیاوش",
    "آرش",
    "پیمان",
    "فرهاد",
    "کامران",
    "حمید",
    "مسعود",
    "رضا",
    "نادر",
    "کیان",
    "مهرداد",
    "آرمان",
    "بهروز",
    "پویا",
    "محسن",
    "مهران",
    "سامان",
    "حسام",
    "کاوه",
    "نوید",
    "احسان",
    "مجید",
    "حسین",
    "امیرحسین",
    "سمیرا",
    "مونا",
    "نرگس",
    "لیلا",
    "یاسمن",
    "پرستو",
    "شادی",
    "نگین",
    "مهسا",
    "شبنم",
    "مینا",
    "زهرا",
    "فاطمه",
    "ندا",
    "مژگان",
    "ساناز",
    "آزاده",
    "رویا",
    "شیما",
    "شیدا",
    "سحر",
    "مهتاب",
    "نیلوفر",
    "ریحانه",
    "آناهیتا",
    "پریسا",
    "بهرام",
    "افسانه",
    "رامین",
    "میلاد",
    "نیکا",
    "یوسف",
    "شهاب",
    "آرزو",
    "نغمه",
    "سروش",
]
LAST = [
    "رضایی",
    "احمدی",
    "کریمی",
    "محمدی",
    "مجیدی",
    "کاظمی",
    "نوری",
    "فرهادی",
    "نصیری",
    "بهرامی",
    "امیری",
    "سمیعی",
    "هاشمی",
    "مرادی",
    "ملکی",
    "عباسی",
    "اکبری",
    "موسوی",
    "شریفی",
    "قاسمی",
    "صادقی",
    "رستمی",
    "اسدی",
    "یوسفی",
    "رحیمی",
    "حسینی",
    "نجفی",
    "طاهری",
    "زارعی",
    "مقدم",
    "حیدری",
    "جلیلی",
    "میرزایی",
    "افشاری",
    "پارسا",
    "صالحی",
    "فراهانی",
    "کیانی",
    "سعیدی",
    "رفیعی",
    "دهقانی",
    "محمودی",
    "تقوی",
    "زمانی",
    "علیزاده",
    "خسروی",
    "بهشتی",
    "قربانی",
    "نصیریان",
    "حاتمی",
    "نیکنام",
    "نادری",
    "فرجی",
    "باقری",
    "شفیعی",
    "صبوری",
    "سلیمانی",
    "ابراهیمی",
    "ایمانی",
    "جمشیدی",
    "عزیزی",
    "فلاح",
    "صمدی",
    "صفری",
    "محبی",
    "عظیمی",
]
SERVICE_LABELS = [
    "دبیرخانه",
    "پاسخگویی",
    "اتاق جلسات",
    "پذیرش",
    "هماهنگی",
    "بایگانی",
    "مرکز تماس",
    "اطلاعات",
]
# Preserve the small fixture for the example Marketing hierarchy and UI tests.
BASE_SERVICES = [
    (i, n)
    for i in range(len(UNITS))
    for n in range([1, 0, 1, 0, 1, 0, 0][i] if i < 7 else i % 3 + 1)
]
MARKETING = [i for i, num in enumerate([3, 5, 8, 6, 4, 7, 3]) for _ in range(num)]


def demo_units(extend, audit):
    existing = {(u.name, u.parent_id): u for u in db.scalars(select(Unit))}
    if existing and not extend:
        raise click.ClickException(
            "Directory is not empty. Use --extend only on a demo database."
        )
    units = []
    for name, parent in UNITS:
        parent_id = units[parent].id if parent is not None else None
        if existing:
            unit = existing.get((name, parent_id))
            if unit is None:
                raise click.ClickException("Demo hierarchy not found. No changes made.")
        else:
            unit = Unit(name=name, parent_id=parent_id, **audit)
            db.add(unit)
            db.flush()
        units.append(unit)
    return units


def demo_audit():
    owner = db.scalar(
        select(User.id).where(User.username == "demo-data", User.is_active.is_(False))
    )
    if not owner:
        owner = db.scalar(select(User.id).where(User.role == 3))
    if not owner:
        account = User(
            username="demo-data",
            display_name="داده‌های نمونه",
            is_active=False,
            password_hash="!",
        )
        db.add(account)
        db.flush()
        owner = account.id
    return {"created_by": owner, "updated_by": owner}


def seed_directory(people, services, extend):
    db.execute(text("BEGIN IMMEDIATE"))
    audit = demo_audit()
    units = demo_units(extend, audit)
    current = dict(
        db.execute(
            select(Contact.contact_type, func.count())
            .where(Contact.deleted_at.is_(None))
            .group_by(Contact.contact_type)
        ).all()
    )
    start_people = current.get(1, 0)
    start_services = current.get(2, 0)
    used = set(db.scalars(select(Contact.local_telephone)))

    def free_extension(start):
        while str(start) in used:
            start += 1
        used.add(str(start))
        return str(start)

    for i in range(start_services, services):
        if i < len(BASE_SERVICES):
            idx, n = BASE_SERVICES[i]
            number = 100 + idx * 3 + n
        else:
            n, idx = divmod(i - len(BASE_SERVICES), len(units))
            n += 3
            number = 700000 + i if i >= 1000 else 200 + i
        unit = units[idx]
        suffix = "" if n < len(SERVICE_LABELS) else f" {1 + n // len(SERVICE_LABELS)}"
        title = (
            "حراست اداری"
            if idx == 12 and not n
            else f"{SERVICE_LABELS[n % len(SERVICE_LABELS)]} {unit.name}{suffix}"
        )
        db.add(
            Service(
                title=title,
                organization_unit_id=unit.id,
                local_telephone=free_extension(number),
                **audit,
            )
        )

    for i in range(start_people, people):
        if i < 240:
            idx = MARKETING[i] if i < len(MARKETING) else 7 + (i - len(MARKETING)) % 12
            first, last = FIRST[i % 12], LAST[(i // 12 + i) % 11]
        else:
            idx = (i - 240) % len(units)
            # Cycle through many name combinations without a network or Faker.
            cycle, offset = divmod(i - 240, len(FIRST) - 12)
            first = FIRST[12 + offset]
            last = LAST[(cycle + offset * 17) % len(LAST)]
        unit = units[idx]
        job = (
            ["مدیر", "کارشناس", "سرپرست", "کارشناس ارشد", "مسئول"][i % 5]
            if i < 240
            else ["کارشناس", "کارشناس ارشد", "همکار", "کارشناس", "هماهنگ‌کننده"][i % 5]
        )
        db.add(
            Person(
                first_name=first,
                last_name=last,
                title=f"{job} {unit.name}",
                local_telephone=free_extension(2101 + i),
                organization_unit_id=unit.id,
                **audit,
            )
        )
        if (i + 1) % 1000 == 0:
            db.flush()
    db.commit()
    click.echo(
        f"Added {max(0, people - start_people)} employees and {max(0, services - start_services)} services. Active totals: {max(start_people, people)} employees, {max(start_services, services)} services."
    )
