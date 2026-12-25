import json

import config
import storage
import webapp
import Ecobot_home as bot


class FakeMessages:
    def __init__(self):
        self.sent = []

    def send(self, **kwargs):
        self.sent.append(kwargs)
        return len(self.sent)


class FakeUsers:
    def get(self, **kwargs):
        return [{"last_name": "Иванов", "first_name": "Иван"}]


class FakeVK:
    def __init__(self):
        self.messages = FakeMessages()
        self.users = FakeUsers()


def allow(monkeypatch, coordinators=(101,), bonus=(101, 202)):
    monkeypatch.setattr(bot, "ALLOWED_USERS", [101, 202, 303])
    monkeypatch.setattr(bot, "COORDINATORS", list(coordinators))
    monkeypatch.setattr(bot, "BONUS_USERS", list(bonus))


def button_labels(keyboard):
    return [button["action"]["label"] for row in json.loads(keyboard)["buttons"] for button in row]


def test_version_about_and_random_id(monkeypatch):
    allow(monkeypatch)
    vk = FakeVK()
    bot.handle_message(vk, 101, "/version", state={})
    message = vk.messages.sent[-1]
    assert "EcoAssistant 2.0" in message["message"]
    assert 1 <= message["random_id"] <= 2 ** 31 - 1
    assert message["user_id"] == 101

    bot.handle_message(vk, 101, "/about", state={})
    about = vk.messages.sent[-1]["message"]
    assert "EcoAssistant 2.0" in about
    for command in ("/version", "/about", "/getid", "/mysum", "/totalsum", "/bonus", "записать"):
        assert command in about
    assert "Список на бонусы" in about
    assert "Описание.md" in about and config.DOCS_URL in about
    assert all(item["random_id"] > 0 for item in vk.messages.sent)

    bot.handle_message(vk, 303, "/about", state={})
    about_plain = vk.messages.sent[-1]["message"]
    assert "/bonus" not in about_plain and "Список на бонусы" not in about_plain


def test_getid_is_available_even_before_allow_list(monkeypatch):
    allow(monkeypatch)
    vk = FakeVK()
    bot.handle_message(vk, 999, "/getid", state={})
    assert vk.messages.sent[-1]["message"] == "Ваш ID: 999"
    bot.handle_message(vk, 999, "/version", state={})
    assert vk.messages.sent[-1]["message"] == "Доступ запрещён."


def test_bonus_button_is_only_in_bonus_keyboards(monkeypatch):
    allow(monkeypatch)
    assert "Список на бонусы" in button_labels(bot.get_main_keyboard(101))
    assert "Список на бонусы" in button_labels(bot.get_main_keyboard(202))
    assert "Список на бонусы" not in button_labels(bot.get_main_keyboard(303))
    assert "Список на бонусы" not in button_labels(bot.get_main_keyboard())

    vk = FakeVK()
    state = {}
    bot.handle_message(vk, 101, "записать", state=state)
    assert "Список на бонусы" in button_labels(vk.messages.sent[-1]["keyboard"])
    bot.handle_message(vk, 303, "записать", state=state)
    assert "Список на бонусы" not in button_labels(vk.messages.sent[-1]["keyboard"])
    assert state[303] == {"step": "fraction_choice"}


def test_bonus_links_only_for_bonus_users(monkeypatch):
    allow(monkeypatch)
    secret = "bot-secret-for-signing"
    monkeypatch.setattr(bot.config, "WEB_URL", "https://eco.example")
    vk = FakeVK()
    expected_query = webapp.user_query(101, secret)

    for command in ("Список на бонусы", "/bonus", "/admin", "/list"):
        bot.handle_message(vk, 101, command, state={}, web_secret=secret)
        message = vk.messages.sent[-1]["message"]
        assert f"https://eco.example/action?{expected_query}" in message
        assert f"https://eco.example/volunteers?{expected_query}" in message
        assert "token=" not in message and secret not in message
        assert "не пересылайте" in message

    # Бонусный доступ не зависит от COORDINATORS: 202 — не координатор, но в BONUS_USERS.
    bot.handle_message(vk, 202, "/bonus", state={}, web_secret=secret)
    assert webapp.user_query(202, secret) in vk.messages.sent[-1]["message"]

    # Обычный пользователь получает обычный ответ без ссылки и без особой подсказки.
    for command in ("Список на бонусы", "/bonus", "/admin", "/list"):
        bot.handle_message(vk, 303, command, state={}, web_secret=secret)
        message = vk.messages.sent[-1]["message"]
        assert message == "Напишите 'записать' для учёта веса."
        assert "eco.example" not in message and "sig=" not in message

    # Если пользователь в диалоге, текст для него — обычный ввод текущего шага.
    state = {303: {"step": "fraction_choice"}}
    bot.handle_message(vk, 303, "Список на бонусы", state=state, web_secret=secret)
    assert vk.messages.sent[-1]["message"] == "Используйте кнопки."
    assert "sig=" not in vk.messages.sent[-1]["message"]

    bot.handle_message(vk, 101, "/bonus", state={}, web_secret=None)
    assert vk.messages.sent[-1]["message"] == "Веб-панель не настроена."

    bot.handle_message(vk, 999, "/version", state={})
    assert vk.messages.sent[-1]["message"] == "Доступ запрещён."


def test_weight_dialog_accepts_comma_and_saves_with_id(monkeypatch):
    allow(monkeypatch)
    vk = FakeVK()
    state = {}
    calls = []

    def fake_save(user_id, fraction, subtype, value, unit, vk_obj):
        calls.append((user_id, fraction, subtype, value, unit))
        return value

    monkeypatch.setattr(bot, "save_to_csv", fake_save)
    bot.handle_message(vk, 101, "записать", state=state)
    assert state[101] == {"step": "fraction_choice"}
    bot.handle_message(vk, 101, "Макулатура", state=state)
    assert state[101]["step"] == "paper_subtype"
    bot.handle_message(vk, 101, "Тетрапак", state=state)
    assert state[101]["step"] == "awaiting_weight"
    bot.handle_message(vk, 101, "2,5", state=state)
    assert state[101]["step"] == "confirm_weight"
    assert state[101]["temp_value"] == 2.5
    assert "2.5 кг" in vk.messages.sent[-1]["message"]
    bot.handle_message(vk, 101, "Записать данные", state=state)
    assert calls == [(101, "Макулатура", "Тетрапак", 2.5, "кг")]
    assert state[101] == {"fraction": "Макулатура", "step": "paper_subtype"}
    assert "Записано" in vk.messages.sent[-2]["message"]


def test_back_to_fractions_shows_bonus_button_for_bonus_user(monkeypatch):
    allow(monkeypatch)
    vk = FakeVK()
    state = {}
    bot.handle_message(vk, 101, "записать", state=state)
    bot.handle_message(vk, 101, "Макулатура", state=state)
    bot.handle_message(vk, 101, "Назад", state=state)
    assert state[101] == {"step": "fraction_choice"}
    assert "Список на бонусы" in button_labels(vk.messages.sent[-1]["keyboard"])


def test_glass_dialog_uses_integer_bags_and_cancels_globally(monkeypatch):
    allow(monkeypatch)
    vk = FakeVK()
    state = {}
    calls = []

    def fake_save(user_id, fraction, subtype, value, unit, vk_obj):
        calls.append((user_id, fraction, subtype, value, unit))

    monkeypatch.setattr(bot, "save_to_csv", fake_save)
    bot.handle_message(vk, 101, "записать", state=state)
    bot.handle_message(vk, 101, "Стекло", state=state)
    bot.handle_message(vk, 101, "2.5", state=state)
    assert state[101]["step"] == "glass_input"
    bot.handle_message(vk, 101, "3", state=state)
    assert state[101]["step"] == "confirm_glass"
    bot.handle_message(vk, 101, "Записать данные", state=state)
    assert calls == [(101, "Стекло", "мешки", 3, "мешков")]
    assert state[101] == {"step": "fraction_choice"}
    assert "Список на бонусы" in button_labels(vk.messages.sent[-1]["keyboard"])

    bot.handle_message(vk, 101, "записать", state=state)
    bot.handle_message(vk, 101, "Пластик", state=state)
    bot.handle_message(vk, 101, "PET (1)", state=state)
    bot.handle_message(vk, 101, "прозрачный", state=state)
    assert state[101]["subtype"] == "PET (прозрачный)"
    bot.handle_message(vk, 101, "Отмена", state=state)
    assert 101 not in state
    assert vk.messages.sent[-1]["message"] == "Действие отменено."


def test_stats_wrappers_use_id_and_units(tmp_path):
    path = tmp_path / "weights.csv"
    storage.append_weight(101, "Иванов Иван", "Макулатура", "Тетрапак", "2,5", "кг", path=path)
    storage.append_weight(101, "Иванов Иван", "Стекло", "мешки", "3", "мешков", path=path)
    storage.append_weight(202, "Петров Пётр", "Макулатура", "Тетрапак", "1", "кг", path=path)
    vk = FakeVK()
    personal = bot.get_user_stats(101, vk, path=path)
    assert "Макулатура (Тетрапак): 2.5 кг" in personal
    assert "Стекло: 3 мешков" in personal
    total = bot.get_total_stats(path=path)
    assert "Макулатура (Тетрапак): 3.5 кг" in total
    assert "Стекло: 3 мешков" in total
    assert bot.get_total_stats(path=tmp_path / "missing.csv") == "Нет ни одной записи."


def test_cookie_button_and_access(monkeypatch, tmp_path):
    allow(monkeypatch)
    monkeypatch.setattr(config, "VOLUNTEERS_FILE", tmp_path / "volunteers.csv")
    vk = FakeVK()
    state = {}
    label = "Потянуть эко-печеньку"
    for user_id in (101, 303):
        bot.handle_message(vk, user_id, "привет", state)
        assert label in button_labels(vk.messages.sent[-1]["keyboard"])
        assert label in button_labels(bot.get_main_keyboard(user_id))
    bot.handle_message(vk, 303, label, state)
    assert "\n\n" in vk.messages.sent[-1]["message"]
    assert not state
    bot.handle_message(vk, 404, "/cookie", state)
    assert vk.messages.sent[-1]["message"] == "Доступ запрещён."


def test_cookie_does_not_interrupt_weight(monkeypatch, tmp_path):
    allow(monkeypatch)
    monkeypatch.setattr(config, "VOLUNTEERS_FILE", tmp_path / "volunteers.csv")
    vk = FakeVK()
    state = {101: {"step": "awaiting_weight", "fraction": "Металл", "subtype": "Жесть"}}
    before = state[101].copy()
    for text in ("/cookie", "Потянуть эко-печеньку"):
        bot.handle_message(vk, 101, text, state)
        assert state == {101: before}
        assert "keyboard" not in vk.messages.sent[-1]
    assert vk.messages.sent[-1]["message"] == vk.messages.sent[-2]["message"]
