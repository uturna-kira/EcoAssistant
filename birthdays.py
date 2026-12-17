"""Дни рождения: выбор дат, поздравления в VK-чат и дневной планировщик."""
from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from volunteers import normalize_name, parse_birth_date, read_volunteers, volunteer_name

logger = logging.getLogger(__name__)

REMINDER_DAYS = 3
STATE_FILE = "birthday_state.json"
GREETINGS = [
    "🎉 {name}, с днём рождения! Пусть жизнь будет такой же светлой, как макулатура после переработки, а энергии хватает на новые добрые дела!",
    "🌱 {name}, с днём рождения! Желаем, чтобы сортировка давалась легко, а хорошее настроение шло в комплекте с каждым сданным килограммом!",
    "♻️ {name}, с днём рождения! Пусть всё ненужное отправляется в переработку, а всё ценное — остаётся: здоровье, друзья и отличные идеи!",
    "🎂 {name}, с днём рождения! Пусть планы не разлагаются, как пластик, а мечты размножаются, как крышечки в правильной компании!",
    "🌍 {name}, с днём рождения! Спасибо, что делаешь планету чище. Желаем, чтобы и она отвечала взаимностью: солнцем, зеленью и поводами для радости!",
    "🥳 {name}, с днём рождения! Сегодня можно всё: даже не сортировать праздничный торт. Но завтра — снова в эко-строй!",
    "💚 {name}, с днём рождения! Пусть добрые дела возвращаются к тебе, как стеклотара, только чаще и с радостью!",
]


def _birthday_in_year(birthday, year):
    """29 февраля в невисокосный год празднуем 28 февраля."""
    try:
        return birthday.replace(year=year)
    except ValueError:
        return date(year, 2, 28)


def next_birthday_date(birthday, today=None):
    """Дата ближайшего дня рождения (0 — сегодня), с переносом 29.02 на 28.02."""
    today = today or date.today()
    candidate = _birthday_in_year(birthday, today.year)
    if candidate < today:
        candidate = _birthday_in_year(birthday, today.year + 1)
    return candidate


def days_until_birthday(birthday, today=None):
    """Сколько дней до ближайшего дня рождения (0 — сегодня)."""
    today = today or date.today()
    return (next_birthday_date(birthday, today) - today).days


def volunteer_key(volunteer):
    """Стабильный ключ для JSON: id, а для старых записей без id — ФИО + дата."""
    ident = str(volunteer.get("id") or "").strip()
    if ident:
        return "id:" + ident
    return "name:" + normalize_name(volunteer_name(volunteer)) + "|" + str(volunteer.get("др") or "")


def plan_birthday_messages(volunteers, today=None):
    """Чистый выбор событий: greeting сегодня и reminder ровно за 3 дня."""
    today = today or date.today()
    plan = []
    for volunteer in volunteers:
        try:
            birthday = parse_birth_date(volunteer.get("др"))
        except ValueError:
            continue
        if birthday is None:
            continue
        days = days_until_birthday(birthday, today)
        if days == 0:
            kind = "greeting"
        elif days == REMINDER_DAYS:
            kind = "reminder"
        else:
            continue
        plan.append({
            "kind": kind,
            "days": days,
            "volunteer": volunteer,
            "key": volunteer_key(volunteer),
            "birthday": birthday,
            "next_date": next_birthday_date(birthday, today),
        })
    return plan


def greeting_text(name, rng=None):
    """Случайное поздравление из GREETINGS; rng можно подменить в тестах."""
    rng = rng or random
    return rng.choice(GREETINGS).format(name=name or "друг")


def reminder_text(name, birthday):
    return f"🔔 Через {REMINDER_DAYS} дня, {birthday.strftime('%d.%m')}, день рождения у {name or 'волонтёра'}. Не забудьте поздравить!"


def _fresh_state(today):
    return {"date": today.isoformat(), "greeted": [], "reminded": []}


def load_birthday_state(path=STATE_FILE, today=None):
    """Состояние только за сегодня; старый/битый JSON не ломает запуск."""
    today = today or date.today()
    state = _fresh_state(today)
    path = Path(path)
    if not path.is_file():
        return state
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("birthday_state.json не прочитан, начинаю день с чистого состояния.")
        return state
    if not isinstance(raw, dict) or raw.get("date") != today.isoformat():
        return state
    for bucket in ("greeted", "reminded"):
        values = raw.get(bucket)
        if isinstance(values, list):
            state[bucket] = [str(value) for value in values]
    return state


def save_birthday_state(path, state):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def send_birthday_messages(vk, chat_id, volunteers_path="volunteers.csv", state_path=STATE_FILE,
                           today=None, rng=None):
    """Отправить только ещё не отправленные сегодня события; вернуть число сообщений."""
    if not chat_id:
        logger.warning("BIRTHDAY_CHAT_ID не задан — рассылка дней рождения пропущена.")
        return 0
    today = today or date.today()
    volunteers = read_volunteers(volunteers_path)
    state = load_birthday_state(state_path, today)
    sent = 0
    for event in plan_birthday_messages(volunteers, today):
        volunteer = event["volunteer"]
        name = volunteer_name(volunteer) or "друг"
        bucket = "greeted" if event["kind"] == "greeting" else "reminded"
        key = event["key"]
        if key in state[bucket]:
            continue
        message = (greeting_text(name, rng) if event["kind"] == "greeting"
                   else reminder_text(name, event["next_date"]))
        try:
            vk.messages.send(peer_id=int(chat_id), message=message, random_id=random.randint(1, 2**31 - 1))
        except Exception:
            logger.exception("День рождения: не удалось отправить %s для %s.", event["kind"], name)
            continue
        state[bucket].append(key)
        save_birthday_state(state_path, state)
        sent += 1
    return sent


def seconds_until_hour(hour, now=None):
    """Секунд до ближайшего наступления hour:00:00 (строго в будущем)."""
    now = now or datetime.now()
    target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return max(1.0, (target - now).total_seconds())


def _scheduler_loop(vk, chat_id, hour, volunteers_path, state_path):
    def run():
        try:
            sent = send_birthday_messages(vk, chat_id, volunteers_path, state_path)
            logger.info("Проверка дней рождения завершена, отправлено сообщений: %s.", sent)
        except Exception:
            logger.exception("Ошибка фоновой проверки дней рождения.")

    if datetime.now().hour >= hour:
        run()
    while True:
        time.sleep(seconds_until_hour(hour))
        run()


def start_birthday_scheduler(vk, chat_id, hour=9, volunteers_path="volunteers.csv",
                             state_path=STATE_FILE):
    """Запустить фоновый поток; вернуть его или None, если чат не настроен."""
    if not chat_id:
        logger.warning("BIRTHDAY_CHAT_ID не задан — планировщик дней рождения не запущен.")
        return None
    thread = threading.Thread(
        target=_scheduler_loop,
        args=(vk, int(chat_id), int(hour), volunteers_path, state_path),
        name="birthdays",
        daemon=True,
    )
    thread.start()
    return thread
