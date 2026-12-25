from datetime import date, timedelta
from unittest.mock import Mock

import pytest

import predictions as p


@pytest.fixture
def volunteers(tmp_path, monkeypatch):
    path = tmp_path / "volunteers.csv"
    monkeypatch.setattr(p.config, "VOLUNTEERS_FILE", path)
    return path


def test_catalog():
    groups = p.read_predictions(p.TEXTS)
    assert set(groups) == set(p.HEADINGS)
    for items in groups.values():
        assert len(items) >= 2
        assert len(set(items)) == len(items)


@pytest.mark.parametrize("day,kind", [
    ("2026-12-24", "Обычные"), ("2026-12-25", "Новый год"),
    ("2027-01-08", "Новый год"), ("2027-01-09", "Обычные"),
])
def test_season(volunteers, day, kind):
    vk = Mock()
    assert p.cookie_message(vk, 101, date.fromisoformat(day)).startswith(p.HEADINGS[kind])
    vk.users.get.assert_not_called()


def test_daily_rotation(volunteers):
    day = date(2026, 11, 10)
    first = p.cookie_message(None, 101, day)
    assert first == p.cookie_message(None, 101, day)
    assert first != p.cookie_message(None, 101, day + timedelta(days=1))


def test_birthday_before_new_year(volunteers):
    volunteers.write_text("vk;др\n;25.12.2000\nid202;ошибка\nhttps://vk.com/id101;25.12.1999\n", encoding="utf8")
    today = date(2026, 12, 25)
    assert p.cookie_message(None, 101, today).startswith("🎂")
    assert p.cookie_message(None, 202, today).startswith("🎄")


def test_leap_day_and_short_name(volunteers):
    volunteers.write_text("vk;др\n@green;29.02.2000\n", encoding="utf8")
    vk = Mock()
    vk.users.get.return_value = [{"domain": "green"}]
    day = date(2027, 2, 28)
    assert p.cookie_message(vk, 101, day).startswith("🎂")
    vk.users.get.return_value = [{"domain": "other"}]
    assert p.cookie_message(vk, 202, day).startswith("🍪")
    vk.users.get.side_effect = RuntimeError()
    assert p.cookie_message(vk, 101, day).startswith("🍪")


def test_catalog_reload_and_missing_file(monkeypatch, volunteers, tmp_path):
    texts = tmp_path / "predictions.txt"
    monkeypatch.setattr(p, "TEXTS", texts)
    day = date(2026, 12, 31)
    assert "духовке" in p.cookie_message(None, 101, day)
    for item in ("Сюрприз!", "Второй сюрприз!"):
        texts.write_text("[Обычные]\n# комментарий\n" + item, encoding="utf8")
        assert p.cookie_message(None, 101, day).endswith("\n\n" + item)
