"""Волонтёры: volunteers.csv (UTF-8-BOM, «;»), поиск и защита от дублей. Без VK."""
from __future__ import annotations

import csv
import re
import threading
from datetime import date, datetime
from pathlib import Path

FIELDNAMES = ["id", "фамилия", "имя", "телефон", "карта_ВВ", "vk", "роль", "др", "фото"]
VOLUNTEERS_FILE = "volunteers.csv"
_LOCK = threading.RLock()


class VolunteerError(ValueError):
    """Ошибка данных волонтёра (показывается пользователю)."""


class DuplicateVolunteerError(VolunteerError):
    """Новая запись совпала с уже существующей по заполненному полю."""


def _clean(value):
    return "" if value is None else str(value).strip()


def normalize_name(value):
    return " ".join(_clean(value).split()).casefold()


def normalize_phone(value):
    digits = re.sub(r"\D", "", _clean(value))
    if len(digits) == 11 and digits[0] in "78":
        return digits[1:]
    return digits


def normalize_card(value):
    return re.sub(r"[\s\-]+", "", _clean(value)).casefold()


def normalize_vk(value):
    """vk.com/durov, @durov, durov, id123, https://vk.com/id123 → один ключ."""
    text = _clean(value).casefold().split("?", 1)[0].split("#", 1)[0].rstrip("/")
    text = re.sub(r"^(?:https?:)?//(?:www\.|m\.)?vk\.(?:com|ru)/", "", text)
    text = re.sub(r"^(?:www\.|m\.)?vk\.(?:com|ru)/", "", text)
    text = text.lstrip("@")
    if re.fullmatch(r"[0-9]+", text):
        return "id" + text
    return text


def vk_url(value):
    """Безопасная https-ссылка на VK или пустая строка."""
    identity = normalize_vk(value)
    if re.fullmatch(r"id[0-9]+", identity) or re.fullmatch(r"[a-z0-9_.]+", identity):
        return "https://vk.com/" + identity
    return ""


def parse_birth_date(value):
    """Вернуть date из ДД.ММ.ГГГГ; пустое значение → None; иначе VolunteerError."""
    text = _clean(value)
    if not text:
        return None
    if not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text):
        raise VolunteerError("Дата рождения должна быть в формате ДД.ММ.ГГГГ.")
    try:
        parsed = datetime.strptime(text, "%d.%m.%Y").date()
    except ValueError as exc:
        raise VolunteerError("Дата рождения не существует (проверьте день и месяц).") from exc
    if parsed > date.today():
        raise VolunteerError("Дата рождения не может быть в будущем.")
    return parsed


def volunteer_name(volunteer):
    return " ".join(part for part in (_clean(volunteer.get("фамилия")), _clean(volunteer.get("имя"))) if part)


def _volunteer_label(volunteer):
    name = volunteer_name(volunteer)
    if name:
        return name
    return f"запись ID {volunteer.get('id')}" if volunteer.get("id") else "запись без имени"


def ensure_volunteers_file(path=VOLUNTEERS_FILE):
    """Создать пустой CSV с BOM и заголовком, если файла ещё нет."""
    path = Path(path)
    if path.is_file() and path.stat().st_size > 0:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file, delimiter=";").writerow(FIELDNAMES)


def read_volunteers(path=VOLUNTEERS_FILE):
    """Все непустые строки как dict по FIELDNAMES; отсутствие файла → []."""
    with _LOCK:
        path = Path(path)
        if not path.is_file():
            return []
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, delimiter=";")
            if not reader.fieldnames:
                return []
            result = []
            for raw in reader:
                item = {name: _clean(raw.get(name)) for name in FIELDNAMES}
                if any(item.values()):
                    result.append(item)
            return result


def _append_volunteer(row, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8-sig" if new_file else "utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDNAMES, delimiter=";")
        if new_file:
            writer.writeheader()
        writer.writerow({name: row.get(name, "") for name in FIELDNAMES})


def _next_id(volunteers):
    numbers = [int(item["id"]) for item in volunteers if item.get("id", "").isdigit()]
    return max(numbers, default=0) + 1


def _birthday_key(value):
    try:
        parsed = parse_birth_date(value)
    except VolunteerError:
        return ""
    return parsed.strftime("%d.%m.%Y") if parsed else ""


def find_duplicates(data, volunteers):
    """Список пар (поле, существующая запись) по всем заполненным полям-дублям."""
    matches = []
    for existing in volunteers:
        if (data.get("фамилия") and data.get("имя")
                and normalize_name(data.get("фамилия")) == normalize_name(existing.get("фамилия"))
                and normalize_name(data.get("имя")) == normalize_name(existing.get("имя"))):
            matches.append(("фамилия+имя", existing))
        for field, normalizer in (
            ("телефон", normalize_phone),
            ("карта_ВВ", normalize_card),
            ("vk", normalize_vk),
        ):
            new_value = normalizer(data.get(field))
            if new_value and new_value == normalizer(existing.get(field)):
                matches.append((field, existing))
        new_birthday = _birthday_key(data.get("др"))
        if new_birthday and new_birthday == _birthday_key(existing.get("др")):
            matches.append(("др", existing))
    return matches


def duplicate_message(matches):
    details = "; ".join(f"{field} — {_volunteer_label(existing)}" for field, existing in matches)
    return "Дубль не добавлен: совпали заполненные поля — " + details + "."


def add_volunteer(data, path=VOLUNTEERS_FILE):
    """Проверить, отклонить дубль и дописать волонтёра. Вернуть сохранённую строку."""
    fields = {name: _clean((data or {}).get(name)) for name in FIELDNAMES}
    if not fields["фамилия"] or not fields["имя"]:
        raise VolunteerError("Укажите фамилию и имя.")
    birthday = parse_birth_date(fields["др"])
    fields["др"] = birthday.strftime("%d.%m.%Y") if birthday else ""
    with _LOCK:
        ensure_volunteers_file(path)
        existing = read_volunteers(path)
        matches = find_duplicates(fields, existing)
        if matches:
            raise DuplicateVolunteerError(duplicate_message(matches))
        existing_ids = {item["id"] for item in existing}
        if not fields["id"].isdigit() or fields["id"] in existing_ids:
            fields["id"] = str(_next_id(existing))
        _append_volunteer(fields, path)
    return fields


def filter_volunteers(volunteers, query=""):
    """Регистронезависимый поиск по ФИО и остальным полям; пустой запрос → все."""
    needle = normalize_name(query)
    if not needle:
        return list(volunteers)
    result = []
    for volunteer in volunteers:
        haystack = normalize_name(" ".join(_clean(value) for value in volunteer.values()))
        if needle in haystack:
            result.append(volunteer)
    return result
