from datetime import date

import pytest

import volunteers as vol


BASE = {
    "фамилия": "Иванов",
    "имя": "Иван",
    "телефон": "+7 (999) 123-45-67",
    "карта_ВВ": "1234 5678",
    "vk": "https://vk.com/id321",
    "роль": "волонтёр",
    "др": "01.02.1990",
    "фото": "ivan.jpg",
}
OTHER = {
    "фамилия": "Сидоров",
    "имя": "Сидор",
    "телефон": "+7 (900) 000-00-00",
    "карта_ВВ": "9999 8888",
    "vk": "id999",
    "роль": "координатор",
    "др": "02.03.1991",
    "фото": "",
}


def test_empty_file_has_bom_header_and_semicolon(tmp_path):
    path = tmp_path / "volunteers.csv"
    vol.ensure_volunteers_file(path)
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    header = raw.decode("utf-8-sig").splitlines()[0]
    assert header == "id;фамилия;имя;телефон;карта_ВВ;vk;роль;др;фото"
    assert vol.read_volunteers(path) == []
    assert vol.read_volunteers(tmp_path / "missing.csv") == []


def test_add_generates_ids_and_roundtrips(tmp_path):
    path = tmp_path / "volunteers.csv"
    first = vol.add_volunteer(BASE, path=path)
    second = vol.add_volunteer(OTHER, path=path)
    assert first["id"] == "1" and second["id"] == "2"
    rows = vol.read_volunteers(path)
    assert len(rows) == 2
    assert rows[0]["фамилия"] == "Иванов"
    assert rows[0]["др"] == "01.02"
    assert rows[1]["vk"] == "id999"
    assert list(rows[0]) == vol.FIELDNAMES
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")


@pytest.mark.parametrize("override, expected_label", [
    ({"фамилия": "  иванов ", "имя": "ИВАН"}, "фамилия+имя"),
    ({"телефон": "8 999 123-45-67"}, "телефон"),
    ({"карта_ВВ": "12345678"}, "карта_ВВ"),
    ({"vk": "321"}, "vk"),
])
def test_duplicate_by_each_filled_field_is_rejected_with_reason(tmp_path, override, expected_label):
    path = tmp_path / "volunteers.csv"
    vol.add_volunteer(BASE, path=path)
    duplicate = dict(OTHER, **override)
    with pytest.raises(vol.DuplicateVolunteerError) as excinfo:
        vol.add_volunteer(duplicate, path=path)
    assert expected_label in str(excinfo.value)
    assert "Дубль не добавлен" in str(excinfo.value)
    assert len(vol.read_volunteers(path)) == 1


def test_duplicate_message_lists_all_matching_fields(tmp_path):
    path = tmp_path / "volunteers.csv"
    vol.add_volunteer(BASE, path=path)
    duplicate = dict(OTHER, телефон="+7 999 123 45 67", карта_ВВ="1234-5678", vk="https://vk.com/id321")
    with pytest.raises(vol.DuplicateVolunteerError) as excinfo:
        vol.add_volunteer(duplicate, path=path)
    message = str(excinfo.value)
    assert "телефон" in message and "карта_ВВ" in message and "vk" in message
    assert "Иванов Иван" in message


def test_empty_fields_do_not_cause_false_duplicates(tmp_path):
    path = tmp_path / "volunteers.csv"
    no_contact = dict(BASE, фото="")
    vol.add_volunteer(no_contact, path=path)
    # Совпадает только фамилия — это не совпадение «фамилия+имя».
    namesake = dict(OTHER, фамилия="Иванов")
    added = vol.add_volunteer(namesake, path=path)
    # Пустые телефон/карта/vk/др у новой записи не считаются совпадением.
    empty_contacts = {"фамилия": "Петров", "имя": "Пётр"}
    added2 = vol.add_volunteer(empty_contacts, path=path)
    empty_contacts2 = {"фамилия": "Смирнов", "имя": "Семён"}
    added3 = vol.add_volunteer(empty_contacts2, path=path)
    assert [added["id"], added2["id"], added3["id"]] == ["2", "3", "4"]
    assert len(vol.read_volunteers(path)) == 4


def test_required_fields_and_birth_date_validation(tmp_path):
    path = tmp_path / "volunteers.csv"
    with pytest.raises(vol.VolunteerError, match="фамилию и имя"):
        vol.add_volunteer({"фамилия": "Иванов"}, path=path)
    for bad_date in ("1.2.1990", "32.01.1990", "01/02/1990", "01.13.1990"):
        with pytest.raises(vol.VolunteerError):
            vol.add_volunteer(dict(BASE, др=bad_date), path=path)
    future = date(date.today().year + 1, 1, 1).strftime("%d.%m.%Y")
    with pytest.raises(vol.VolunteerError, match="будущем"):
        vol.add_volunteer(dict(BASE, др=future), path=path)
    assert vol.read_volunteers(path) == []


def test_birth_date_can_be_empty_or_leap_day(tmp_path):
    path = tmp_path / "volunteers.csv"
    vol.add_volunteer({"фамилия": "Без", "имя": "Даты", "др": ""}, path=path)
    added = vol.add_volunteer({"фамилия": "Леапов", "имя": "Февраль", "др": "29.02.2000"}, path=path)
    assert added["др"] == "29.02"


@pytest.mark.parametrize("raw, expected", [
    ("id321", "https://vk.com/id321"),
    ("321", "https://vk.com/id321"),
    ("https://vk.com/id321?w=wall-1_2", "https://vk.com/id321"),
    ("@durov", "https://vk.com/durov"),
    ("https://m.vk.com/durov/", "https://vk.com/durov"),
    ("javascript:alert(1)", ""),
    ("https://example.com/profile", ""),
    ("", ""),
])
def test_vk_url_is_safe_and_normalized(raw, expected):
    assert vol.vk_url(raw) == expected


def test_filter_searches_name_case_insensitively(tmp_path):
    path = tmp_path / "volunteers.csv"
    vol.add_volunteer(BASE, path=path)
    vol.add_volunteer(OTHER, path=path)
    rows = vol.read_volunteers(path)
    assert [row["фамилия"] for row in vol.filter_volunteers(rows, "иВаН")] == ["Иванов"]
    assert [row["фамилия"] for row in vol.filter_volunteers(rows, "  сидоров ")] == ["Сидоров"]
    assert len(vol.filter_volunteers(rows, "")) == 2
    assert vol.filter_volunteers(rows, "нет такого") == []


def test_day_month_and_default_role(tmp_path):
    path = tmp_path / "volunteers.csv"
    vol.add_volunteer(BASE, path=path)
    second = vol.add_volunteer(dict(OTHER, др="01.02", роль="  "), path=path)
    assert second["роль"] == "волонтёр"
    assert second["др"] == "01.02"
    assert vol.birthday_label("29.02") == "29.02"
    with pytest.raises(vol.VolunteerError):
        vol.parse_birth_date("31.04")
