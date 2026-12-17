import json
import random
from datetime import date, datetime

import pytest

import birthdays
import volunteers as vol


TODAY = date(2026, 5, 10)


def person(ident, first, birthday):
    return {"id": str(ident), "фамилия": first, "имя": "Тестов", "др": birthday}


def test_days_until_birthday_today_tomorrow_and_next_year():
    assert birthdays.days_until_birthday(date(1990, 5, 10), TODAY) == 0
    assert birthdays.days_until_birthday(date(1990, 5, 11), TODAY) == 1
    assert birthdays.days_until_birthday(date(1990, 5, 13), TODAY) == 3
    assert birthdays.days_until_birthday(date(1990, 5, 9), TODAY) == 364
    assert birthdays.days_until_birthday(date(1990, 1, 1), date(2025, 12, 30)) == 2


def test_leap_day_birthday_in_non_leap_year_is_february_28():
    assert birthdays.days_until_birthday(date(2000, 2, 29), date(2026, 2, 25)) == 3
    assert birthdays.days_until_birthday(date(2000, 2, 29), date(2026, 2, 28)) == 0
    plan = birthdays.plan_birthday_messages([person(8, "Леапов", "29.02.2000")], date(2026, 2, 25))
    assert plan[0]["kind"] == "reminder"
    assert plan[0]["next_date"] == date(2026, 2, 28)
    assert birthdays.reminder_text("Леапов", plan[0]["next_date"]).count("28.02") == 1


def test_plan_selects_only_today_and_three_days_before():
    volunteers = [
        person(1, "Сегодня", "10.05.1990"),
        person(2, "ЧерезТри", "13.05.1992"),
        person(3, "ЧерезДва", "12.05.1995"),
        person(4, "ЧерезЧетыре", "14.05.1991"),
        person(5, "Прошёл", "09.05.1993"),
        person(6, "БезДаты", ""),
        person(7, "БитаяДата", "31.02.1990"),
    ]
    plan = birthdays.plan_birthday_messages(volunteers, TODAY)
    assert [(item["volunteer"]["id"], item["kind"], item["days"]) for item in plan] == [
        ("1", "greeting", 0),
        ("2", "reminder", 3),
    ]
    assert plan[0]["birthday"] == date(1990, 5, 10)
    assert plan[1]["key"] == "id:2"


def test_greetings_are_random_eco_variants_with_name():
    assert 5 <= len(birthdays.GREETINGS) <= 8
    assert len(set(birthdays.GREETINGS)) == len(birthdays.GREETINGS)
    eco_roots = ("эко", "переработ", "сортир", "пластик", "макулатур", "планет", "стеклотар", "крышечк")
    for text in birthdays.GREETINGS:
        assert "{name}" in text
        assert any(root in text.casefold() for root in eco_roots)

    class FixedRng:
        def choice(self, items):
            return items[-1]

    expected = birthdays.GREETINGS[-1].format(name="Иван")
    assert birthdays.greeting_text("Иван", FixedRng()) == expected
    assert birthdays.greeting_text("Иван", random.Random(1)).startswith(("🎉", "🌱", "♻️", "🎂", "🌍", "🥳", "💚"))


def test_reminder_text_mentions_date_and_name():
    text = birthdays.reminder_text("Иван", date(1990, 5, 13))
    assert "Через 3 дня" in text and "13.05" in text and "Иван" in text


def test_state_uses_today_and_can_be_read_back(tmp_path):
    path = tmp_path / "birthday_state.json"
    state = {"date": TODAY.isoformat(), "greeted": ["id:1"], "reminded": []}
    birthdays.save_birthday_state(path, state)
    assert birthdays.load_birthday_state(path, TODAY) == state
    assert birthdays.load_birthday_state(path, date(2026, 5, 11)) == {
        "date": "2026-05-11", "greeted": [], "reminded": [],
    }
    path.write_text("not json", encoding="utf-8")
    assert birthdays.load_birthday_state(path, TODAY)["greeted"] == []


def test_send_birthdays_uses_chat_id_random_id_and_does_not_repeat(tmp_path):
    volunteers_path = tmp_path / "volunteers.csv"
    state_path = tmp_path / "birthday_state.json"
    vol.add_volunteer({"фамилия": "Иванов", "имя": "Иван", "др": "10.05.1990"}, path=volunteers_path)
    vol.add_volunteer({"фамилия": "Петров", "имя": "Пётр", "др": "13.05.1992"}, path=volunteers_path)
    vol.add_volunteer({"фамилия": "Сидоров", "имя": "Сидор", "др": "12.05.1995"}, path=volunteers_path)

    class Messages:
        def __init__(self):
            self.sent = []

        def send(self, **kwargs):
            self.sent.append(kwargs)
            return len(self.sent)

    class FakeVK:
        def __init__(self):
            self.messages = Messages()

    vk = FakeVK()
    sent = birthdays.send_birthday_messages(
        vk, 2000000001, volunteers_path=volunteers_path, state_path=state_path,
        today=TODAY, rng=random.Random(42),
    )
    assert sent == 2
    assert len(vk.messages.sent) == 2
    assert all(item["peer_id"] == 2000000001 for item in vk.messages.sent)
    assert all(isinstance(item["random_id"], int) and item["random_id"] > 0 for item in vk.messages.sent)
    texts = [item["message"] for item in vk.messages.sent]
    assert any("Иванов Иван" in text and "с днём рождения" in text for text in texts)
    assert any("Петров Пётр" in text and "Через 3 дня" in text for text in texts)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["date"] == "2026-05-10"
    assert state["greeted"] == ["id:1"]
    assert state["reminded"] == ["id:2"]

    assert birthdays.send_birthday_messages(
        vk, 2000000001, volunteers_path=volunteers_path, state_path=state_path,
        today=TODAY, rng=random.Random(42),
    ) == 0
    assert len(vk.messages.sent) == 2
    assert birthdays.send_birthday_messages(vk, 0, volunteers_path, state_path, TODAY) == 0


def test_failed_send_is_not_marked_and_is_retried(tmp_path):
    volunteers_path = tmp_path / "volunteers.csv"
    state_path = tmp_path / "birthday_state.json"
    vol.add_volunteer({"фамилия": "Иванов", "имя": "Иван", "др": "10.05.1990"}, path=volunteers_path)

    class FlakyMessages:
        def __init__(self):
            self.attempts = 0
            self.sent = []

        def send(self, **kwargs):
            self.attempts += 1
            if self.attempts == 1:
                raise RuntimeError("сеть недоступна")
            self.sent.append(kwargs)
            return 1

    class FakeVK:
        def __init__(self):
            self.messages = FlakyMessages()

    vk = FakeVK()
    assert birthdays.send_birthday_messages(
        vk, 2000000001, volunteers_path=volunteers_path, state_path=state_path, today=TODAY,
    ) == 0
    assert not state_path.exists() or json.loads(state_path.read_text(encoding="utf-8"))["greeted"] == []
    assert birthdays.send_birthday_messages(
        vk, 2000000001, volunteers_path=volunteers_path, state_path=state_path, today=TODAY,
    ) == 1
    assert len(vk.messages.sent) == 1
    assert vk.messages.attempts == 2


def test_seconds_until_hour_is_strictly_in_future():
    assert birthdays.seconds_until_hour(9, datetime(2026, 5, 10, 8, 0, 0)) == 3600
    assert birthdays.seconds_until_hour(9, datetime(2026, 5, 10, 9, 0, 0)) == 86400
    assert birthdays.seconds_until_hour(9, datetime(2026, 5, 10, 23, 30, 0)) == 34200
