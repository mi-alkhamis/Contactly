"""Offline, department templates and bounded upload parsing."""

import csv
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .utils import canonical, extension, fa, norm

LABELS = {
    "first_name": "نام",
    "last_name": "نام خانوادگی",
    "title": "سمت",
    "service_name": "عنوان سرویس",
    "extension": "شماره داخلی",
}
ALIASES = {
    "first_name": ("first name", "given name"),
    "last_name": ("last name", "surname", "family name", "نام‌خانوادگی"),
    "service_name": (
        "نام",
        "نام سرویس",
        "عنوان",
        "service",
        "name",
        "first_name",
        "title",
    ),
    "title": ("job title", "عنوان شغلی"),
    "extension": (
        "شماره تلفن",
        "تلفن",
        "داخلی",
        "telephone",
        "telephone number",
        "local_telephone",
        "phone",
    ),
}


def fields(person):
    return (
        ("first_name", "last_name", "extension", "title")
        if person
        else ("service_name", "extension")
    )


def suggestions(headers, person):
    result = {}
    for field in fields(person):
        aliases = {norm(word) for word in (field, LABELS[field], *ALIASES[field])}
        matches = [i for i, name in enumerate(headers) if norm(name) in aliases]
        if len(matches) == 1:
            result[field] = str(matches[0])
    return result


MAX_ROWS = 5000
MAX_BYTES = 2 * 1024 * 1024


class FileProblem(ValueError):
    """Persian message safe to display to the administrator."""


def template_bytes(fmt, person):
    headers = [LABELS[key] for key in fields(person) if key != "title"]
    if fmt == "csv":
        output = StringIO()
        csv.writer(output).writerow(headers)
        return output.getvalue().encode("utf-8-sig")
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "مخاطبین"
    sheet.sheet_view.rightToLeft = True
    sheet.freeze_panes = "A2"
    sheet.append(headers)
    sheet.row_dimensions[1].height = 28
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="047D70")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.column_dimensions[cell.column_letter].width = 26
    sheet.column_dimensions["C" if person else "B"].number_format = "@"
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def excel_value(cell):
    value = cell.value
    if value is None:
        return ""
    if cell.data_type in ("f", "e"):
        raise FileProblem(f"ردیف {fa(cell.row)} دارای فرمول یا خطای اکسل است.")
    if isinstance(value, str):
        return value
    if type(value) is int and 0 <= value < 10**15:
        fmt = cell.number_format or ""
        return (
            str(value).zfill(len(fmt))
            if fmt and not fmt.strip("0") and len(fmt) <= 30
            else str(value)
        )
    # A decimal, date or boolean is unsafe to interpret as an extension.
    # Keep it distinct until mapping so that unrelated columns can be ignored.
    return None


def excel_rows(data):
    source = BytesIO(data)
    with ZipFile(source) as archive:
        entries = archive.infolist()
        if len(entries) > 250 or sum(e.file_size for e in entries) > 16 * 1024 * 1024:
            raise FileProblem("حجم محتوای فایل اکسل بیش از حد مجاز است.")
        if any(e.filename.lower().endswith("vbaproject.bin") for e in entries):
            raise FileProblem("فایل دارای ماکرو قابل قبول نیست.")
    source.seek(0)
    book = load_workbook(source, read_only=True, data_only=False, keep_links=False)
    try:
        if len(book.worksheets) != 1:
            raise FileProblem("فایل اکسل باید فقط یک برگه داشته باشد.")
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        for row in sheet.iter_rows():
            yield [excel_value(cell) for cell in row]
    finally:
        book.close()


def read_contacts(upload):
    if not upload or not upload.filename:
        raise FileProblem("فایل را انتخاب کنید.")
    fmt = Path(upload.filename).suffix.lower()
    if fmt not in (".csv", ".xlsx"):
        raise FileProblem("فرمت فایل باید CSV یا XLSX باشد.")
    data = upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise FileProblem("حداکثر حجم فایل ۲ مگابایت است.")
    try:
        if fmt == ".csv":
            source = StringIO(data.decode("utf-8-sig"), newline="")
            header = source.readline()
            source.seek(0)
            rows = csv.reader(
                source, delimiter=";" if ";" in header else ",", strict=True
            )
        else:
            rows = excel_rows(data)
        try:
            return read_rows(rows)
        finally:
            if fmt == ".xlsx":
                rows.close()
    except FileProblem:
        raise
    except UnicodeDecodeError as exc:
        raise FileProblem("فایل CSV را با کدگذاری UTF-8 ذخیره کنید.") from exc
    except Exception as exc:
        # Spreadsheet readers can raise several parser-specific errors on malformed workbooks.
        raise FileProblem("فایل قابل خواندن نیست. از قالب نمونه استفاده کنید.") from exc


def read_rows(rows):
    headers = [canonical(value) for value in next(rows, [])]
    if (
        not 2 <= len(headers) <= 50
        or not any(headers)
        or any(len(h) > 250 for h in headers)
    ):
        raise FileProblem("ردیف اول باید عنوان ستون‌ها را داشته باشد (۲ تا ۵۰ ستون).")
    records = []
    size = 0
    for number, cells in enumerate(rows, 2):
        if number > MAX_ROWS + 1:
            raise FileProblem("حداکثر ۵۰۰۰ ردیف در هر فایل مجاز است.")
        if not any(c is None or c.strip() for c in cells):
            continue
        if any(c is None or c.strip() for c in cells[len(headers) :]):
            raise FileProblem(f"تعداد ستون‌های ردیف {fa(number)} از سرستون‌ها بیشتر است.")
        size += sum(len(c or "") for c in cells)
        if size > 2_000_000:
            raise FileProblem("فایل را به چند بخش کوچک‌تر تقسیم کنید.")
        records.append(
            [number, cells[: len(headers)] + [""] * max(0, len(headers) - len(cells))]
        )
    if not records:
        raise FileProblem("فایل هیچ مخاطبی ندارد.")
    return headers, records


def parse_rows(rows, person, mapping):
    records = []
    problems = []
    for number, cells in rows:
        if any(cells[i] is None for i in mapping.values()):
            problems.append(
                f"ردیف {fa(number)}: مقدار ستون انتخابی باید متن یا عدد صحیح باشد."
            )
            continue
        values = {name: canonical(cells[i]) for name, i in mapping.items()}
        first = values["first_name" if person else "service_name"]
        last = values.get("last_name", "")
        title = values.get("title", "") or None
        phone = extension(values["extension"])
        if any(c.startswith("=") or "\x00" in c for c in values.values()):
            problem = "فرمول یا نویسهٔ نامعتبر دارد."
        elif not phone.isascii() or not phone.isdigit() or len(phone) > 30:
            problem = "شماره داخلی معتبر نیست."
        elif person and (
            not norm(first) or not norm(last) or max(len(first), len(last)) > 100
        ):
            problem = "نام و نام خانوادگی الزامی و هر یک حداکثر ۱۰۰ نویسه است."
        elif title and len(title) > 150:
            problem = "سمت حداکثر ۱۵۰ نویسه است."
        elif not person and (not norm(first) or len(first) > 150):
            problem = "عنوان سرویس الزامی و حداکثر ۱۵۰ نویسه است."
        else:
            records.append([number, first, last, phone, title])
            continue
        problems.append(f"ردیف {fa(number)}: {problem}")
    return records, problems
