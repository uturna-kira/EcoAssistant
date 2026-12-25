"""Порядок участников акции. Справочник волонтёров остаётся в порядке номеров."""
import json
import logging
import threading
from pathlib import Path

_lock = threading.Lock()
logger = logging.getLogger(__name__)


def _file(volunteers_path):
    return Path(volunteers_path).with_suffix(".selection.json")


def _load(path):
    if not path.exists():
        return [], {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Некорректный формат статистики")
    priority, counts = data.get("priority", []), data.get("counts", {})
    if (not isinstance(priority, list) or not all(isinstance(i, str) for i in priority)
            or not isinstance(counts, dict)
            or not all(type(n) is int and n >= 0 for n in counts.values())):
        raise ValueError("Некорректный формат статистики")
    return priority, counts


def record_export(volunteers_path, ids, volunteers):
    chosen = set(ids)
    valid = {row["id"] for row in volunteers if row["id"].isdigit()}
    if not chosen or not chosen.issubset(valid):
        return False
    path = _file(volunteers_path)
    with _lock:
        priority, counts = _load(path)
        for ident in chosen:
            counts[ident] = counts.get(ident, 0) + 1
        tmp = path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps({"priority": priority, "counts": counts},
                                      indent=2, sort_keys=True) + "\n", encoding="utf-8")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    return True


def _surname(value):
    name = " ".join(value.casefold().replace("ё", "е").split())
    if name.endswith(("ова", "ева", "ина", "ына")):
        return name[:-1]
    if name.endswith(("ская", "цкая")):
        return name[:-2] + "ий"
    return name


def action_order(volunteers, volunteers_path):
    try:
        with _lock:
            priority, counts = _load(_file(volunteers_path))
    except (OSError, ValueError):
        logger.warning("Не удалось прочитать статистику выбора участников.")
        priority, counts = [], {}
    initial = {ident: index for index, ident in enumerate(priority)}

    def rank(row):
        ident = row["id"]
        return -counts.get(ident, 0), initial.get(ident, len(priority))

    # Семья получает позицию самого частого участника, без бонуса за размер семьи.
    families = {}
    for row in sorted(volunteers, key=rank):
        key = _surname(row["фамилия"]) or ("id", row["id"])
        families.setdefault(key, []).append(row)
    return [row for family in families.values() for row in family]
