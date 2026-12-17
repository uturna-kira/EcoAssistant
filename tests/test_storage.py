import csv
from datetime import datetime

import pytest

import storage


@pytest.mark.parametrize("raw, expected", [
    ("2,5", 2.5), ("2.5", 2.5), (" 100000 ", 100000.0), (15, 15.0), ("0,25", 0.25), ("+1.5", 1.5),
])
def test_parse_number_accepts_valid_values(raw, expected):
    assert storage.parse_number(raw) == expected


@pytest.mark.parametrize("raw", ["", "abc", "0", "-1", "nan", "inf", "-inf", "100000,01", True, None, "1e999"])
def test_parse_number_rejects_bad_values(raw):
    with pytest.raises(ValueError):
        storage.parse_number(raw)


@pytest.mark.parametrize("raw, expected", [("3", 3), (" 1 ", 1), (100000, 100000), ("0002", 2)])
def test_parse_bags_accepts_positive_integers(raw, expected):
    assert storage.parse_bags(raw) == expected


@pytest.mark.parametrize("raw", ["", "0", "-1", "2.5", "2,5", "1e3", "100001", True, None, "abc"])
def test_parse_bags_rejects_non_integers_and_limits(raw):
    with pytest.raises(ValueError):
        storage.parse_bags(raw)


def test_append_weight_writes_id_bom_and_comma_value(tmp_path):
    path = tmp_path / "weights.csv"
    storage.append_weight(
        101, "Иванов Иван", "Макулатура", "Тетрапак", "2,5", "кг",
        path=path, now=datetime(2026, 1, 2, 3, 4, 5),
    )
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")
        rows = list(reader)
    assert "ID" in reader.fieldnames
    assert rows[0]["ID"] == "101"
    assert rows[0]["Значение"] == "2,5"
    assert rows[0]["Дата"] == "02.01.2026"
    assert rows[0]["Время"] == "03:04:05"


def test_stats_keep_kg_and_bags_separate(tmp_path):
    path = tmp_path / "weights.csv"
    storage.append_weight(101, "Иванов Иван", "Макулатура", "Тетрапак", "2,5", "кг", path=path)
    storage.append_weight(101, "Иванов Иван", "Стекло", "мешки", "3", "мешков", path=path)
    storage.append_weight(202, "Петров Пётр", "Макулатура", "Тетрапак", "4", "кг", path=path)

    rows = storage.read_weights(path)
    totals = storage.aggregate_stats(rows, user_id=101, name="Иванов Иван")
    assert totals[("Макулатура", "Тетрапак", "кг")] == 2.5
    assert totals[("Стекло", "мешки", "мешков")] == 3
    assert len(totals) == 2
    text = storage.format_stats(totals, "📊 Ваша статистика:")
    assert "Макулатура (Тетрапак): 2.5 кг" in text
    assert "Стекло: 3 мешков" in text
    assert "5.5" not in text

    total = storage.aggregate_stats(rows)
    assert total[("Макулатура", "Тетрапак", "кг")] == 6.5
    assert total[("Стекло", "мешки", "мешков")] == 3


def test_stats_different_units_same_fraction_and_subtype_stay_apart():
    rows = [
        {"ID": "1", "Волонтёр": "A", "Фракция": "Стекло", "Подтип": "мешки", "Значение": "2", "Ед.изм.": "мешков"},
        {"ID": "1", "Волонтёр": "A", "Фракция": "Стекло", "Подтип": "мешки", "Значение": "1,5", "Ед.изм.": "кг"},
        {"ID": "1", "Волонтёр": "A", "Фракция": "Стекло", "Подтип": "бой", "Значение": "0,5", "Ед.изм.": "кг"},
    ]
    totals = storage.aggregate_stats(rows)
    assert totals[("Стекло", "мешки", "мешков")] == 2
    assert totals[("Стекло", "мешки", "кг")] == 1.5
    assert totals[("Стекло", "бой", "кг")] == 0.5


def test_invalid_value_is_skipped_not_fatal():
    rows = [
        {"ID": "1", "Волонтёр": "A", "Фракция": "Макулатура", "Подтип": "Тетрапак", "Значение": "1,5", "Ед.изм.": "кг"},
        {"ID": "1", "Волонтёр": "A", "Фракция": "Макулатура", "Подтип": "Тетрапак", "Значение": "nan", "Ед.изм.": "кг"},
    ]
    assert storage.aggregate_stats(rows) == {("Макулатура", "Тетрапак", "кг"): 1.5}


def test_legacy_file_without_id_is_read_and_migrated_on_append(tmp_path):
    path = tmp_path / "weights.csv"
    legacy_fields = ["Дата", "Время", "Волонтёр", "Фракция", "Подтип", "Значение", "Ед.изм."]
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=legacy_fields, delimiter=";")
        writer.writeheader()
        writer.writerow({
            "Дата": "01.01.2025", "Время": "10:00:00", "Волонтёр": "Иванов Иван",
            "Фракция": "Макулатура", "Подтип": "Тетрапак", "Значение": "1,5", "Ед.изм.": "кг",
        })
        writer.writerow({
            "Дата": "01.01.2025", "Время": "10:01:00", "Волонтёр": "Петров Пётр",
            "Фракция": "Стекло", "Подтип": "мешки", "Значение": "2", "Ед.изм.": "мешков",
        })

    rows = storage.read_weights(path)
    assert len(rows) == 2 and "ID" not in rows[0]
    old_user = storage.aggregate_stats(rows, user_id=101, name="Иванов Иван")
    assert old_user == {("Макулатура", "Тетрапак", "кг"): 1.5}
    old_total = storage.aggregate_stats(rows)
    assert old_total[("Стекло", "мешки", "мешков")] == 2

    storage.append_weight(202, "Сидоров Сидор", "Металл", "Фольга", "0,5", "кг", path=path)
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")
        migrated = list(reader)
    assert "ID" in reader.fieldnames
    assert len(migrated) == 3
    assert [row["ID"] for row in migrated] == ["", "", "202"]
    assert migrated[0]["Волонтёр"] == "Иванов Иван"
    assert migrated[0]["Значение"] == "1,5"
    assert migrated[2]["Значение"] == "0,5"

    legacy_still = storage.aggregate_stats(storage.read_weights(path), user_id=101, name="Иванов Иван")
    assert legacy_still == {("Макулатура", "Тетрапак", "кг"): 1.5}
    new_total = storage.aggregate_stats(storage.read_weights(path))
    assert new_total[("Металл", "Фольга", "кг")] == 0.5
