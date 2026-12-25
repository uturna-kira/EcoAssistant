"""EcoAssistant: VK-бот учёта вторсырья. Запуск: python Ecobot_home.py."""
import logging
import random
import time
from pathlib import Path

import vk_api
from vk_api.keyboard import VkKeyboard, VkKeyboardColor
from vk_api.longpoll import VkEventType, VkLongPoll

import config
import predictions
from birthdays import start_birthday_scheduler
from config import ALLOWED_USERS, BONUS_USERS, COORDINATORS
from storage import (
    BAG_LIMIT, WEIGHT_LIMIT, aggregate_stats, append_weight, format_stats,
    parse_bags, parse_number, read_weights,
)
from webapp import ensure_web_token, start_web_server, user_query

logger = logging.getLogger(__name__)
RECONNECT_DELAY = 7
temp_data = {}

PAPER_TYPES = ("Тетрапак", "Стаканчики", "Пульперкартон")
METAL_TYPES = ("Алюминий", "Металл (другой)", "Фольга")
PLASTIC_TYPES = ("PET (1)", "HDPE (2)", "LDPE (4)", "PP (5)", "PS (6)")
PET_TYPES = ("прозрачный", "белый", "цветной", "масло")
HDPE_TYPES = ("крышечки", "твёрдый")
PS_TYPES = ("твёрдый", "вспененный")
RARE_TYPES = (
    "Блистеры", "Зубные щётки", "Карточки", "Диски", "Тюбики",
    "Фильтры для воды", "Дозаторы", "Батарейки", "Электрохлам", "Чеки",
)


# ------------------- КЛАВИАТУРЫ -------------------
def _make_keyboard(rows, one_time=False):
    keyboard = VkKeyboard(one_time=one_time, inline=False)
    for index, row in enumerate(rows):
        if index:
            keyboard.add_line()
        for item in row:
            if isinstance(item, tuple):
                label, color = item
            else:
                label, color = item, VkKeyboardColor.SECONDARY
            keyboard.add_button(label, color=color)
    return keyboard.get_keyboard()


def get_main_keyboard(user_id=None):
    rows = [
        [("Макулатура", VkKeyboardColor.PRIMARY), ("Металл", VkKeyboardColor.PRIMARY)],
        [("Стекло", VkKeyboardColor.PRIMARY), ("Пластик", VkKeyboardColor.PRIMARY)],
        [("Редкости", VkKeyboardColor.PRIMARY)],
    ]
    if user_id in BONUS_USERS:
        rows[2].append(("Список на бонусы", VkKeyboardColor.SECONDARY))
    rows.append([(predictions.BUTTON, VkKeyboardColor.POSITIVE)])
    return _make_keyboard(rows)


def get_paper_keyboard():
    return _make_keyboard([list(PAPER_TYPES), ["Назад"]])


def get_metal_keyboard():
    return _make_keyboard([list(METAL_TYPES), ["Назад"]])


def get_plastic_keyboard():
    return _make_keyboard([list(PLASTIC_TYPES), ["Назад"]])


def get_plastic_pet_keyboard():
    return _make_keyboard([list(PET_TYPES), ["Назад"]])


def get_plastic_hdpe_keyboard():
    return _make_keyboard([list(HDPE_TYPES), ["Назад"]])


def get_plastic_ps_keyboard():
    return _make_keyboard([list(PS_TYPES), ["Назад"]])


def get_rare_keyboard():
    return _make_keyboard([list(RARE_TYPES[:5]), list(RARE_TYPES[5:]), ["Назад"]])


def get_confirm_keyboard():
    return _make_keyboard([[
        ("Записать данные", VkKeyboardColor.POSITIVE),
        ("Отмена", VkKeyboardColor.NEGATIVE),
    ]])


def get_back_to_fractions_keyboard():
    return _make_keyboard([["К выбору фракций"]], one_time=True)


def get_cancel_keyboard():
    return _make_keyboard([[("Отмена", VkKeyboardColor.NEGATIVE)]], one_time=True)


# ------------------- ОТПРАВКА И VK -------------------
def new_random_id():
    return random.randint(1, 2**31 - 1)


def send_message(vk, user_id, message, keyboard=None):
    params = {"user_id": user_id, "message": message, "random_id": new_random_id()}
    if keyboard is not None:
        params["keyboard"] = keyboard
    vk.messages.send(**params)


def get_vk_name(vk, user_id):
    try:
        info = vk.users.get(user_ids=user_id, fields="first_name,last_name")[0]
        name = " ".join(part for part in (info.get("last_name"), info.get("first_name")) if part).strip()
        return name or str(user_id)
    except Exception:
        logger.warning("Не удалось получить имя VK ID %s, использую ID.", user_id, exc_info=True)
        return str(user_id)


# ------------------- СОХРАНЕНИЕ И СТАТИСТИКА -------------------
def save_to_csv(user_id, fraction, subtype, value, unit, vk, path=config.WEIGHTS_FILE):
    """Совместимое имя: получить имя через VK и дозаписать строку с ID."""
    return append_weight(user_id, get_vk_name(vk, user_id), fraction, subtype, value, unit, path=path)


def get_user_stats(user_id, vk, path=config.WEIGHTS_FILE):
    if not Path(path).is_file():
        return "Нет ни одной записи."
    my_name = get_vk_name(vk, user_id)
    totals = aggregate_stats(read_weights(path), user_id=user_id, name=my_name)
    if not totals:
        return "У вас пока нет записей."
    return format_stats(totals, "📊 Ваша статистика:")


def get_total_stats(path=config.WEIGHTS_FILE):
    if not Path(path).is_file():
        return "Нет ни одной записи."
    totals = aggregate_stats(read_weights(path))
    if not totals:
        return "Нет записей."
    return format_stats(totals, "🌍 Общая статистика:")


# ------------------- ТЕКСТЫ КОМАНД -------------------
def version_text():
    return f"EcoAssistant {config.VERSION} — VK-бот учёта вторсырья и помощи экосообществу."


def about_text(user_id=None):
    lines = [
        f"♻️ EcoAssistant {config.VERSION} — учёт сданного вторсырья и волонтёров экосообщества.",
        "",
        "Команды:",
        "/version — версия и краткое описание",
        "/about — эта справка",
        "/getid — ваш VK ID",
        "/mysum — ваша статистика",
        f"/cookie или «{predictions.BUTTON}» — предсказание дня",
        "/totalsum — общая статистика (координаторы)",
        "записать — внести сдачу",
        "/cancel или отмена — отменить ввод",
    ]
    if user_id in BONUS_USERS:
        lines.append("/bonus (/admin, /list) или кнопка «Список на бонусы» — персональные веб-ссылки")
    lines.extend([
        "",
        f"Описание проекта: {config.DOCS_URL}",
        "(файл «Описание.md» в корне репозитория)",
    ])
    return "\n".join(lines)


def bonus_links(web_url, user_id, secret):
    base = (web_url or "").rstrip("/")
    query = user_query(user_id, secret)
    return (
        "🎁 Список на бонусы\n"
        "Это ваши персональные ссылки — не пересылайте их:\n"
        f"Участники акции: {base}/action?{query}\n"
        f"Все волонтёры: {base}/volunteers?{query}"
    )


# ------------------- ЛОГИКА ДИАЛОГА -------------------
SUB_FLOW = {
    "paper_subtype": {
        "options": PAPER_TYPES, "prefix": "", "keyboard": get_paper_keyboard,
        "prompt": "Выберите тип макулатуры:", "error": "Выберите тип с помощью кнопок.",
        "back_step": "fraction_choice", "back_prompt": "Выберите фракцию:", "back_keyboard": get_main_keyboard,
    },
    "metal_subtype": {
        "options": METAL_TYPES, "prefix": "", "keyboard": get_metal_keyboard,
        "prompt": "Выберите тип металла:", "error": "Выберите тип металла.",
        "back_step": "fraction_choice", "back_prompt": "Выберите фракцию:", "back_keyboard": get_main_keyboard,
    },
    "rare_subtype": {
        "options": RARE_TYPES, "prefix": "", "keyboard": get_rare_keyboard,
        "prompt": "Выберите тип редкого материала:", "error": "Выберите тип с помощью кнопок.",
        "back_step": "fraction_choice", "back_prompt": "Выберите фракцию:", "back_keyboard": get_main_keyboard,
    },
    "plastic_pet_subtype": {
        "options": PET_TYPES, "prefix": "PET", "keyboard": get_plastic_pet_keyboard,
        "prompt": "Выберите подтип PET:", "error": "Выберите подтип с помощью кнопок.",
        "back_step": "plastic_choice", "back_prompt": "Выберите тип пластика:", "back_keyboard": get_plastic_keyboard,
    },
    "plastic_hdpe_subtype": {
        "options": HDPE_TYPES, "prefix": "HDPE", "keyboard": get_plastic_hdpe_keyboard,
        "prompt": "Выберите подтип HDPE:", "error": "Выберите подтип с помощью кнопок.",
        "back_step": "plastic_choice", "back_prompt": "Выберите тип пластика:", "back_keyboard": get_plastic_keyboard,
    },
    "plastic_ps_subtype": {
        "options": PS_TYPES, "prefix": "PS", "keyboard": get_plastic_ps_keyboard,
        "prompt": "Выберите подтип PS:", "error": "Выберите подтип с помощью кнопок.",
        "back_step": "plastic_choice", "back_prompt": "Выберите тип пластика:", "back_keyboard": get_plastic_keyboard,
    },
}

AFTER_WEIGHT_PROMPTS = {
    "Макулатура": ("paper_subtype", "Выберите тип макулатуры:", get_paper_keyboard),
    "Металл": ("metal_subtype", "Выберите тип металла:", get_metal_keyboard),
    "Пластик": ("plastic_choice", "Выберите тип пластика:", get_plastic_keyboard),
    "Редкости": ("rare_subtype", "Выберите тип редкого материала:", get_rare_keyboard),
}


def _begin_weight(vk, user_id, state, subtype):
    state["subtype"] = subtype
    state["step"] = "awaiting_weight"
    state["temp_value"] = None
    send_message(vk, user_id, "Введите вес в килограммах (например, 2.5):", get_cancel_keyboard())


def _choose_fraction(vk, user_id, state):
    state[user_id] = {"step": "fraction_choice"}
    send_message(vk, user_id, "Выберите фракцию:", get_main_keyboard(user_id))


def handle_message(vk, user_id, raw_text, state=None, web_secret=None):
    """Обработать одно сообщение; все ошибки логирует и переживает main()."""
    state = temp_data if state is None else state
    msg = (raw_text or "").strip()
    low = msg.casefold()

    # /getid доступен всем: по нему новый администратор узнаёт свой ID до добавления в ALLOWED_USERS.
    if low == "/getid":
        send_message(vk, user_id, f"Ваш ID: {user_id}")
        return
    if user_id not in ALLOWED_USERS:
        send_message(vk, user_id, "Доступ запрещён.")
        return

    # Глобальные команды
    if low == "/version":
        send_message(vk, user_id, version_text())
        return
    if low == "/about":
        send_message(vk, user_id, about_text(user_id))
        return
    if low in ("/cookie", predictions.BUTTON.casefold()):
        send_message(vk, user_id, predictions.cookie_message(vk, user_id))
        return
    if low in ("привет", "старт", "начать"):
        keyboard = None if user_id in state else _make_keyboard([
            [("Записать", VkKeyboardColor.PRIMARY)],
            [(predictions.BUTTON, VkKeyboardColor.POSITIVE)],
        ])
        send_message(vk, user_id, "Привет! Для учёта напиши 'записать'.", keyboard)
        return
    if low in ("/cancel", "отмена"):
        state.pop(user_id, None)
        send_message(vk, user_id, "Действие отменено.")
        return
    if low == "/mysum":
        send_message(vk, user_id, get_user_stats(user_id, vk))
        return
    if low == "/totalsum":
        if user_id in COORDINATORS:
            send_message(vk, user_id, get_total_stats())
        else:
            send_message(vk, user_id, "Нет прав.")
        return
    if low in ("список на бонусы", "/bonus", "/admin", "/list"):
        # Для остальных это обычный текст: никакой ссылки и никакой особой подсказки.
        if user_id in BONUS_USERS:
            if not web_secret:
                send_message(vk, user_id, "Веб-панель не настроена.")
            else:
                send_message(vk, user_id, bonus_links(config.WEB_URL, user_id, web_secret))
            return

    # Запись
    if low in ("записать", "к выбору фракций"):
        _choose_fraction(vk, user_id, state)
        return

    if user_id not in state:
        send_message(vk, user_id, "Напишите 'записать' для учёта веса.")
        return

    st = state[user_id]
    step = st.get("step")

    if step == "fraction_choice":
        if msg == "Макулатура":
            st.update(fraction="Макулатура", step="paper_subtype")
            send_message(vk, user_id, "Выберите тип макулатуры:", get_paper_keyboard())
        elif msg == "Металл":
            st.update(fraction="Металл", step="metal_subtype")
            send_message(vk, user_id, "Выберите тип металла:", get_metal_keyboard())
        elif msg == "Стекло":
            st.update(fraction="Стекло", step="glass_input")
            send_message(vk, user_id, "Введите количество мешков (целое число):")
        elif msg == "Пластик":
            st.update(fraction="Пластик", step="plastic_choice")
            send_message(vk, user_id, "Выберите тип пластика:", get_plastic_keyboard())
        elif msg == "Редкости":
            st.update(fraction="Редкости", step="rare_subtype")
            send_message(vk, user_id, "Выберите тип редкого материала:", get_rare_keyboard())
        else:
            send_message(vk, user_id, "Используйте кнопки.", get_main_keyboard(user_id))
        return

    if step == "plastic_choice":
        if msg == "Назад":
            _choose_fraction(vk, user_id, state)
        elif msg == "PET (1)":
            st.update(plastic_main="PET", step="plastic_pet_subtype")
            send_message(vk, user_id, "Выберите подтип PET:", get_plastic_pet_keyboard())
        elif msg == "HDPE (2)":
            st.update(plastic_main="HDPE", step="plastic_hdpe_subtype")
            send_message(vk, user_id, "Выберите подтип HDPE:", get_plastic_hdpe_keyboard())
        elif msg == "PS (6)":
            st.update(plastic_main="PS", step="plastic_ps_subtype")
            send_message(vk, user_id, "Выберите подтип PS:", get_plastic_ps_keyboard())
        elif msg in ("LDPE (4)", "PP (5)"):
            _begin_weight(vk, user_id, st, msg)
        else:
            send_message(vk, user_id, "Используйте кнопки.", get_plastic_keyboard())
        return

    flow = SUB_FLOW.get(step)
    if flow:
        if msg == "Назад":
            if flow["back_step"] == "fraction_choice":
                state[user_id] = {"step": "fraction_choice"}
            else:
                st["step"] = flow["back_step"]
            keyboard = get_main_keyboard(user_id) if flow["back_step"] == "fraction_choice" else flow["back_keyboard"]()
            send_message(vk, user_id, flow["back_prompt"], keyboard)
        elif msg in flow["options"]:
            subtype = f"{flow['prefix']} ({msg})" if flow["prefix"] else msg
            _begin_weight(vk, user_id, st, subtype)
        else:
            send_message(vk, user_id, flow["error"], flow["keyboard"]())
        return

    if step == "glass_input":
        try:
            bags = parse_bags(msg)
        except ValueError:
            send_message(vk, user_id, f"Введите целое положительное число мешков (до {BAG_LIMIT}):", get_cancel_keyboard())
            return
        st["temp_value"] = bags
        st["step"] = "confirm_glass"
        send_message(
            vk, user_id,
            f"Вы ввели: {bags} мешков.\nНажмите «Записать данные», чтобы сохранить, или «Отмена».",
            get_confirm_keyboard(),
        )
        return

    if step == "awaiting_weight":
        try:
            weight = parse_number(msg)
        except ValueError:
            send_message(
                vk, user_id,
                f"Введите положительное число до {WEIGHT_LIMIT} кг (можно с запятой, например 1,5):",
                get_cancel_keyboard(),
            )
            return
        st["temp_value"] = weight
        st["step"] = "confirm_weight"
        send_message(
            vk, user_id,
            f"Вы ввели: {weight} кг.\nНажмите «Записать данные», чтобы сохранить, или «Отмена».",
            get_confirm_keyboard(),
        )
        return

    if step == "confirm_glass":
        if msg == "Записать данные":
            value = st["temp_value"]
            save_to_csv(user_id, "Стекло", "мешки", value, "мешков", vk)
            state.pop(user_id, None)
            send_message(vk, user_id, f"✅ Записано: Стекло – {value} мешков.", get_back_to_fractions_keyboard())
            state[user_id] = {"step": "fraction_choice"}
            send_message(vk, user_id, "Выберите следующую фракцию:", get_main_keyboard(user_id))
        else:
            send_message(vk, user_id, "Используйте кнопки.", get_confirm_keyboard())
        return

    if step == "confirm_weight":
        if msg == "Записать данные":
            fraction, subtype, value = st["fraction"], st["subtype"], st["temp_value"]
            save_to_csv(user_id, fraction, subtype, value, "кг", vk)
            state.pop(user_id, None)
            send_message(
                vk, user_id, f"✅ Записано: {fraction} ({subtype}) – {value} кг.",
                get_back_to_fractions_keyboard(),
            )
            next_step, prompt, keyboard = AFTER_WEIGHT_PROMPTS.get(
                fraction, ("fraction_choice", "Выберите фракцию:", None)
            )
            keyboard = keyboard() if keyboard is not None else get_main_keyboard(user_id)
            state[user_id] = {"fraction": fraction, "step": next_step}
            send_message(vk, user_id, prompt, keyboard)
        else:
            send_message(vk, user_id, "Используйте кнопки.", get_confirm_keyboard())
        return

    # Неизвестное/битое состояние
    state.pop(user_id, None)
    send_message(vk, user_id, "Ошибка. Напишите 'записать' заново.")


# ------------------- ЗАПУСК -------------------
def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        config.validate_config()
    except config.ConfigError as exc:
        logger.error("%s", exc)
        return 1

    web_secret = ensure_web_token(config.WEB_TOKEN)
    try:
        web_server = start_web_server(
            web_secret, config.BONUS_USERS, config.WEB_PORT, "0.0.0.0",
            config.VOLUNTEERS_FILE, config.PHOTOS_DIR,
        )
    except OSError as exc:
        logger.error("Не удалось запустить веб-сервер на порту %s: %s", config.WEB_PORT, exc)
        return 1
    logger.info("Веб-сервер запущен на порту %s; базовый URL для ссылок: %s", config.WEB_PORT, config.WEB_URL)

    vk_session = vk_api.VkApi(token=config.VK_TOKEN)
    vk = vk_session.get_api()
    start_birthday_scheduler(
        vk, config.BIRTHDAY_CHAT_ID, config.BIRTHDAY_HOUR, config.VOLUNTEERS_FILE, config.BIRTHDAY_STATE_FILE,
    )
    logger.info("Бот запущен. Разрешённые ID: %s", ALLOWED_USERS)
    logger.info("Веб-доступ (BONUS_USERS): %s", config.BONUS_USERS)

    try:
        while True:
            try:
                # group_id фильтрует Long Poll события сообщества (GROUP_ID из .env).
                longpoll = VkLongPoll(vk_session, group_id=config.GROUP_ID)
                for event in longpoll.listen():
                    if event.type == VkEventType.MESSAGE_NEW and event.to_me:
                        try:
                            handle_message(vk, event.user_id, event.text, web_secret=web_secret)
                        except Exception:
                            logger.exception("Ошибка обработки сообщения от %s", event.user_id)
            except Exception:
                logger.exception("Ошибка Long Poll. Переподключение через %s с.", RECONNECT_DELAY)
            time.sleep(RECONNECT_DELAY)
    except KeyboardInterrupt:
        logger.info("Остановка по Ctrl+C.")
    finally:
        try:
            web_server.shutdown()
        except Exception:
            logger.exception("Ошибка остановки веб-сервера.")
        web_server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
