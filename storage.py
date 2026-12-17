"""Числа и статистика weights.csv: без VK, только stdlib."""
from __future__ import annotations

import csv
import logging
import math
import os
import re
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

WEIGHT_LIMIT = 100000
BAG_LIMIT = 100000
WEIGHT_FIELDS = ["ID", "Дата", "Время", "Волонтёр", "Фракция", "Подтип", "Значение", "Ед.изм."]


def parse_number(value, maximum=WEIGHT_LIMIT):
    """Вес из числа/строки (в т.ч. с запятой): конечное число 0 < x <= maximum."""
    if isinstance(value, bool):
        raise ValueError("Ожидалось число.")
    text = str(value).strip().replace(",", ".")
    if not text:
        raise ValueError("Пустое значение.")
    try:
        number = float(text)
    except (TypeError, ValueError) as exc:
        raise ValueError("Ожидалось число.") from exc
    if not math.isfinite(number) or number <= 0 or number > maximum:
        raise ValueError(f"Ожидалось число от 0 до {maximum}.")
    return number


def parse_bags(value, maximum=BAG_LIMIT):
    """Количество мешков: целое 0 < x <= maximum, без дробей и экспоненты."""
    if isinstance(value, bool):
        raise ValueError("Ожидалось целое число.")
    text = str(value).strip()
    if not re.fullmatch(r"[0-9]+", text):
        raise ValueError("Ожидалось целое число.")
    number = int(text)
    if number <= 0 or number > maximum:
        raise ValueError(f"Ожидалось целое число от 1 до {maximum}.")
    return number


def normalize_name(value):
    """Имя для fallback-сопоставления старых строк: регистр и лишние пробелы."""
    return " ".join(str(value or "").split()).casefold()


def normalize_unit(value, subtype=""):
    """Свести кг/мешки к двум единицам; старое «мешки» в подтипе тоже понять."""
    raw = str(value or "").strip().casefold().rstrip(".")
    if raw in {"кг", "kg", "килограмм", "килограмма", "килограммов"}:
        return "кг"
    if raw in {"мешок", "мешка", "мешков", "мешки", "мешках", "bags", "bag"}:
        return "мешков"
    if not raw and str(subtype or "").strip().casefold().rstrip(".") in {"мешок", "мешка", "мешки", "мешков"}:
        return "мешков"
    return raw or "кг"


def read_weights(path="weights.csv"):
    """Строки weights.csv (старый файл без ID тоже читается: строки просто без ключа ID)."""
    path = Path(path)
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")
        return [dict(row) for row in reader] if reader.fieldnames else []


def _migrate_weights_schema(path):
    """Перед дозаписью в старый файл добавить колонку ID (пустую для старых строк)."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        return
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")
        fields = list(reader.fieldnames or [])
        if not fields or "ID" in fields:
            return
        rows = list(reader)
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=WEIGHT_FIELDS, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in WEIGHT_FIELDS})
    os.replace(temp, path)
    logger.info("weights.csv: добавлена колонка ID, старые строки сохранены без ID.")


def append_weight(user_id, full_name, fraction, subtype, value, unit, path="weights.csv", now=None):
    """Дозаписать сдачу. Вес — parse_number, мешки — parse_bags; файл мигрирует при необходимости."""
    path = Path(path)
    normalized_unit = normalize_unit(unit, subtype)
    if normalized_unit == "мешков":
        stored_value = parse_bags(value)
        value_text = str(stored_value)
    else:
        stored_value = parse_number(value)
        value_text = str(stored_value).replace(".", ",")
    if path.exists() and path.stat().st_size > 0:
        _migrate_weights_schema(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists() or path.stat().st_size == 0
    moment = now or datetime.now()
    row = {
        "ID": str(user_id),
        "Дата": moment.strftime("%d.%m.%Y"),
        "Время": moment.strftime("%H:%M:%S"),
        "Волонтёр": str(full_name),
        "Фракция": str(fraction),
        "Подтип": str(subtype),
        "Значение": value_text,
        "Ед.изм.": normalized_unit,
    }
    with path.open("a", encoding="utf-8-sig" if new_file else "utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=WEIGHT_FIELDS, delimiter=";")
        if new_file:
            writer.writeheader()
        writer.writerow(row)
    return stored_value


def aggregate_stats(rows, user_id=None, name=None):
    """Суммы по ключу (фракция, подтип, единица) — кг и мешки никогда не смешиваются.

    Для user_id/name: строки с ID сравниваются по ID; строки старого формата без ID —
    только по имени (fallback). Без user_id и name считается общая статистика.
    """
    totals = {}
    filter_by_user = user_id is not None or name is not None
    for index, row in enumerate(rows, start=2):
        if filter_by_user:
            row_id = str(row.get("ID") or "").strip()
            if row_id:
                if user_id is None or row_id != str(user_id):
                    continue
            elif not name or normalize_name(row.get("Волонтёр")) != normalize_name(name):
                continue
        fraction = str(row.get("Фракция") or "").strip() or "Без фракции"
        subtype = str(row.get("Подтип") or "").strip()
        unit = normalize_unit(row.get("Ед.изм."), subtype)
        try:
            value = parse_number(row.get("Значение"))
        except ValueError:
            logger.warning("weights.csv: строка %s пропущена, некорректное значение %r.", index, row.get("Значение"))
            continue
        key = (fraction, subtype, unit)
        totals[key] = totals.get(key, 0.0) + value
    return totals


def format_number(value):
    """Компактно показать сумму: без хвостовых нулей, максимум 3 знака после точки."""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def format_stats(totals, title):
    """Текст статистики: «Фракция (подтип): N кг» / «…: N мешков»."""
    lines = [title]
    for (fraction, subtype, unit), value in totals.items():
        label = fraction
        if subtype and subtype.casefold() not in {"мешок", "мешка", "мешки", "мешков"}:
            label += f" ({subtype})"
        lines.append(f"- {label}: {format_number(value)} {unit}")
    return "\n".join(lines)
