import vk_api
from vk_api.longpoll import VkLongPoll, VkEventType
from vk_api.keyboard import VkKeyboard, VkKeyboardColor
import csv
from datetime import datetime
import os

# ========== НАСТРОЙКИ (ЗАМЕНИТЕ НА СВОИ) ==========
from config import VK_TOKEN, GROUP_ID, ALLOWED_USERS, COORDINATORS    # ID координаторов, кому доступен /totalsum (может быть тот же или другой)
# =================================================

temp_data = {}

# ------------------- КЛАВИАТУРЫ -------------------
def get_main_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("Макулатура", color=VkKeyboardColor.PRIMARY)
    keyboard.add_button("Металл", color=VkKeyboardColor.PRIMARY)
    keyboard.add_line()
    keyboard.add_button("Стекло", color=VkKeyboardColor.PRIMARY)
    keyboard.add_button("Пластик", color=VkKeyboardColor.PRIMARY)
    keyboard.add_line()
    keyboard.add_button("Редкости", color=VkKeyboardColor.PRIMARY)
    return keyboard.get_keyboard()

def get_paper_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("Тетрапак")
    keyboard.add_button("Стаканчики")
    keyboard.add_button("Пульперкартон")
    keyboard.add_line()
    keyboard.add_button("Назад", color=VkKeyboardColor.SECONDARY)
    return keyboard.get_keyboard()

def get_metal_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("Алюминий")
    keyboard.add_button("Металл (другой)")
    keyboard.add_button("Фольга")
    keyboard.add_line()
    keyboard.add_button("Назад", color=VkKeyboardColor.SECONDARY)
    return keyboard.get_keyboard()

def get_plastic_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("PET (1)")
    keyboard.add_button("HDPE (2)")
    keyboard.add_button("LDPE (4)")
    keyboard.add_button("PP (5)")
    keyboard.add_button("PS (6)")
    keyboard.add_line()
    keyboard.add_button("Назад", color=VkKeyboardColor.SECONDARY)
    return keyboard.get_keyboard()

def get_plastic_pet_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("прозрачный")
    keyboard.add_button("белый")
    keyboard.add_button("цветной")
    keyboard.add_button("масло")
    keyboard.add_line()
    keyboard.add_button("Назад", color=VkKeyboardColor.SECONDARY)
    return keyboard.get_keyboard()

def get_plastic_hdpe_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("крышечки")
    keyboard.add_button("твёрдый")
    keyboard.add_line()
    keyboard.add_button("Назад", color=VkKeyboardColor.SECONDARY)
    return keyboard.get_keyboard()

def get_plastic_ps_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("твёрдый")
    keyboard.add_button("вспененный")
    keyboard.add_line()
    keyboard.add_button("Назад", color=VkKeyboardColor.SECONDARY)
    return keyboard.get_keyboard()

def get_rare_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("Блистеры")
    keyboard.add_button("Зубные щётки")
    keyboard.add_button("Карточки")
    keyboard.add_button("Диски")
    keyboard.add_button("Тюбики")
    keyboard.add_line()
    keyboard.add_button("Фильтры для воды")
    keyboard.add_button("Дозаторы")
    keyboard.add_button("Батарейки")
    keyboard.add_button("Электрохлам")
    keyboard.add_button("Чеки")
    keyboard.add_line()
    keyboard.add_button("Назад", color=VkKeyboardColor.SECONDARY)
    return keyboard.get_keyboard()

def get_confirm_keyboard():
    keyboard = VkKeyboard(one_time=False, inline=False)
    keyboard.add_button("Записать данные", color=VkKeyboardColor.POSITIVE)
    keyboard.add_button("Отмена", color=VkKeyboardColor.NEGATIVE)
    return keyboard.get_keyboard()

def get_back_to_fractions_keyboard():
    keyboard = VkKeyboard(one_time=True, inline=False)
    keyboard.add_button("К выбору фракций", color=VkKeyboardColor.SECONDARY)
    return keyboard.get_keyboard()

def get_cancel_keyboard():
    keyboard = VkKeyboard(one_time=True, inline=False)
    keyboard.add_button("Отмена", color=VkKeyboardColor.NEGATIVE)
    return keyboard.get_keyboard()

# ------------------- СОХРАНЕНИЕ -------------------
def save_to_csv(user_id, fraction, subtype, value, unit, vk):
    # Получаем имя пользователя
    try:
        user_info = vk.users.get(user_ids=user_id, fields='first_name,last_name')
        full_name = f"{user_info[0]['last_name']} {user_info[0]['first_name']}"
    except:
        full_name = str(user_id)

    file_exists = os.path.isfile("weights.csv")
    with open("weights.csv", "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        if not file_exists:
            writer.writerow(["Дата", "Время", "Волонтёр", "Фракция", "Подтип", "Значение", "Ед.изм."])
        now = datetime.now()
        # Преобразуем число в строку с запятой для Excel
        value_str = str(value).replace(".", ",")
        writer.writerow([
            now.strftime("%d.%m.%Y"),
            now.strftime("%H:%M:%S"),
            full_name,
            fraction,
            subtype,
            value_str,
            unit
        ])
# ------------------- СТАТИСТИКА -------------------
def get_user_stats(user_id, vk):
    if not os.path.isfile("weights.csv"):
        return "Нет ни одной записи."
    # Получаем имя текущего пользователя
    try:
        user_info = vk.users.get(user_ids=user_id, fields='first_name,last_name')
        my_name = f"{user_info[0]['last_name']} {user_info[0]['first_name']}"
    except:
        my_name = str(user_id)
    total = {}
    with open("weights.csv", "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=";")
        for row in reader:
            if row.get("Волонтёр") == my_name:
                key = f"{row['Фракция']} ({row['Подтип']})" if row['Подтип'] != 'мешки' else row['Фракция']
                total[key] = total.get(key, 0) + float(row["Значение"])
    if not total:
        return "У вас пока нет записей."
    result = "📊 Ваша статистика:\n"
    for k, v in total.items():
        result += f"- {k}: {v} кг\n"
    return result

def get_total_stats():
    if not os.path.isfile("weights.csv"):
        return "Нет ни одной записи."
    total = {}
    with open("weights.csv", "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=";")
        for row in reader:
            key = f"{row['Фракция']} ({row['Подтип']})" if row['Подтип'] != 'мешки' else row['Фракция']
            total[key] = total.get(key, 0) + float(row["Значение"])
    if not total:
        return "Нет записей."
    result = "🌍 Общая статистика:\n"
    for k, v in total.items():
        result += f"- {k}: {v} кг\n"
    return result

# ------------------- ЛОГИКА БОТА -------------------
def main():
    print("Бот запущен. Разрешённые ID:", ALLOWED_USERS)
    vk_session = vk_api.VkApi(token=VK_TOKEN)
    longpoll = VkLongPoll(vk_session)
    vk = vk_session.get_api()

    for event in longpoll.listen():
        if event.type == VkEventType.MESSAGE_NEW and event.to_me:
            user_id = event.user_id
            msg = event.text.strip()

            if user_id not in ALLOWED_USERS:
                vk.messages.send(user_id=user_id, message="Доступ запрещён.", random_id=0)
                continue

           # Глобальные команды
            if msg.lower() == "/getid":
                vk.messages.send(user_id=user_id, message=f"Ваш ID: {user_id}", random_id=0)
                continue
            if msg.lower() in ["привет", "старт", "начать"]:
                vk.messages.send(user_id=user_id, message="Привет! Для учёта напиши 'записать'.", random_id=0)
                continue
            if msg.lower() == "/cancel" or msg.lower() == "отмена":
                if user_id in temp_data:
                    del temp_data[user_id]
                vk.messages.send(user_id=user_id, message="Действие отменено.", random_id=0)
                continue
            if msg.lower() == "/mysum":
                vk.messages.send(user_id=user_id, message=get_user_stats(user_id, vk), random_id=0)
                continue
            if msg.lower() == "/totalsum":
                if user_id in COORDINATORS:
                    vk.messages.send(user_id=user_id, message=get_total_stats(), random_id=0)
                else:
                    vk.messages.send(user_id=user_id, message="Нет прав.", random_id=0)
                continue

            # Запись
            if msg.lower() == "записать" or msg.lower() == "к выбору фракций":
                if user_id in temp_data:
                    del temp_data[user_id]
                temp_data[user_id] = {"step": "fraction_choice"}
                vk.messages.send(user_id=user_id, message="Выберите фракцию:", random_id=0, keyboard=get_main_keyboard())
                continue

            # Диалог записи
            if user_id in temp_data:
                state = temp_data[user_id]
                step = state.get("step")

                # Выбор фракции
                if step == "fraction_choice":
                    if msg == "Макулатура":
                        state["fraction"] = "Макулатура"
                        state["step"] = "paper_subtype"
                        vk.messages.send(user_id=user_id, message="Выберите тип макулатуры:", random_id=0, keyboard=get_paper_keyboard())
                    elif msg == "Металл":
                        state["fraction"] = "Металл"
                        state["step"] = "metal_subtype"
                        vk.messages.send(user_id=user_id, message="Выберите тип металла:", random_id=0, keyboard=get_metal_keyboard())
                    elif msg == "Стекло":
                        state["fraction"] = "Стекло"
                        state["step"] = "glass_input"
                        vk.messages.send(user_id=user_id, message="Введите количество мешков (целое число):", random_id=0)
                    elif msg == "Пластик":
                        state["fraction"] = "Пластик"
                        state["step"] = "plastic_choice"
                        vk.messages.send(user_id=user_id, message="Выберите тип пластика:", random_id=0, keyboard=get_plastic_keyboard())
                    elif msg == "Редкости":
                        state["fraction"] = "Редкости"
                        state["step"] = "rare_subtype"
                        vk.messages.send(user_id=user_id, message="Выберите тип редкого материала:", random_id=0, keyboard=get_rare_keyboard())
                    else:
                        vk.messages.send(user_id=user_id, message="Используйте кнопки.", random_id=0, keyboard=get_main_keyboard())
                    continue

                # Макулатура
                if step == "paper_subtype":
                    if msg == "Назад":
                        del temp_data[user_id]
                        temp_data[user_id] = {"step": "fraction_choice"}
                        vk.messages.send(user_id=user_id, message="Выберите фракцию:", random_id=0, keyboard=get_main_keyboard())
                    elif msg in ["Тетрапак", "Стаканчики", "Пульперкартон"]:
                        state["subtype"] = msg
                        state["step"] = "awaiting_weight"
                        state["temp_value"] = None
                        vk.messages.send(user_id=user_id, message="Введите вес в килограммах (например, 2.5):", random_id=0, keyboard=get_cancel_keyboard())
                    else:
                        vk.messages.send(user_id=user_id, message="Выберите тип с помощью кнопок.", random_id=0, keyboard=get_paper_keyboard())
                    continue

                # Металл
                if step == "metal_subtype":
                    if msg == "Назад":
                        del temp_data[user_id]
                        temp_data[user_id] = {"step": "fraction_choice"}
                        vk.messages.send(user_id=user_id, message="Выберите фракцию:", random_id=0, keyboard=get_main_keyboard())
                    elif msg in ["Алюминий", "Металл (другой)", "Фольга"]:
                        state["subtype"] = msg
                        state["step"] = "awaiting_weight"
                        state["temp_value"] = None
                        vk.messages.send(user_id=user_id, message="Введите вес в килограммах:", random_id=0, keyboard=get_cancel_keyboard())
                    else:
                        vk.messages.send(user_id=user_id, message="Выберите тип металла.", random_id=0, keyboard=get_metal_keyboard())
                    continue

                # Пластик (основной выбор)
                if step == "plastic_choice":
                    if msg == "Назад":
                        del temp_data[user_id]
                        temp_data[user_id] = {"step": "fraction_choice"}
                        vk.messages.send(user_id=user_id, message="Выберите фракцию:", random_id=0, keyboard=get_main_keyboard())
                    elif msg == "PET (1)":
                        state["plastic_main"] = "PET"
                        state["step"] = "plastic_pet_subtype"
                        vk.messages.send(user_id=user_id, message="Выберите подтип PET:", random_id=0, keyboard=get_plastic_pet_keyboard())
                    elif msg == "HDPE (2)":
                        state["plastic_main"] = "HDPE"
                        state["step"] = "plastic_hdpe_subtype"
                        vk.messages.send(user_id=user_id, message="Выберите подтип HDPE:", random_id=0, keyboard=get_plastic_hdpe_keyboard())
                    elif msg == "PS (6)":
                        state["plastic_main"] = "PS"
                        state["step"] = "plastic_ps_subtype"
                        vk.messages.send(user_id=user_id, message="Выберите подтип PS:", random_id=0, keyboard=get_plastic_ps_keyboard())
                    elif msg in ["LDPE (4)", "PP (5)"]:
                        state["subtype"] = msg
                        state["step"] = "awaiting_weight"
                        state["temp_value"] = None
                        vk.messages.send(user_id=user_id, message="Введите вес в килограммах:", random_id=0, keyboard=get_cancel_keyboard())
                    else:
                        vk.messages.send(user_id=user_id, message="Используйте кнопки.", random_id=0, keyboard=get_plastic_keyboard())
                    continue

                # Подтипы PET
                if step == "plastic_pet_subtype":
                    if msg == "Назад":
                        state["step"] = "plastic_choice"
                        vk.messages.send(user_id=user_id, message="Выберите тип пластика:", random_id=0, keyboard=get_plastic_keyboard())
                    elif msg in ["прозрачный", "белый", "цветной", "масло"]:
                        state["subtype"] = f"PET ({msg})"
                        state["step"] = "awaiting_weight"
                        state["temp_value"] = None
                        vk.messages.send(user_id=user_id, message="Введите вес в килограммах:", random_id=0, keyboard=get_cancel_keyboard())
                    else:
                        vk.messages.send(user_id=user_id, message="Выберите подтип с помощью кнопок.", random_id=0, keyboard=get_plastic_pet_keyboard())
                    continue

                # Подтипы HDPE
                if step == "plastic_hdpe_subtype":
                    if msg == "Назад":
                        state["step"] = "plastic_choice"
                        vk.messages.send(user_id=user_id, message="Выберите тип пластика:", random_id=0, keyboard=get_plastic_keyboard())
                    elif msg in ["крышечки", "твёрдый"]:
                        state["subtype"] = f"HDPE ({msg})"
                        state["step"] = "awaiting_weight"
                        state["temp_value"] = None
                        vk.messages.send(user_id=user_id, message="Введите вес в килограммах:", random_id=0, keyboard=get_cancel_keyboard())
                    else:
                        vk.messages.send(user_id=user_id, message="Выберите подтип с помощью кнопок.", random_id=0, keyboard=get_plastic_hdpe_keyboard())
                    continue

                # Подтипы PS
                if step == "plastic_ps_subtype":
                    if msg == "Назад":
                        state["step"] = "plastic_choice"
                        vk.messages.send(user_id=user_id, message="Выберите тип пластика:", random_id=0, keyboard=get_plastic_keyboard())
                    elif msg in ["твёрдый", "вспененный"]:
                        state["subtype"] = f"PS ({msg})"
                        state["step"] = "awaiting_weight"
                        state["temp_value"] = None
                        vk.messages.send(user_id=user_id, message="Введите вес в килограммах:", random_id=0, keyboard=get_cancel_keyboard())
                    else:
                        vk.messages.send(user_id=user_id, message="Выберите подтип с помощью кнопок.", random_id=0, keyboard=get_plastic_ps_keyboard())
                    continue

                # Редкости
                if step == "rare_subtype":
                    if msg == "Назад":
                        del temp_data[user_id]
                        temp_data[user_id] = {"step": "fraction_choice"}
                        vk.messages.send(user_id=user_id, message="Выберите фракцию:", random_id=0, keyboard=get_main_keyboard())
                    elif msg in ["Блистеры", "Зубные щётки", "Карточки", "Диски", "Тюбики", "Фильтры для воды", "Дозаторы", "Батарейки", "Электрохлам", "Чеки"]:
                        state["subtype"] = msg
                        state["step"] = "awaiting_weight"
                        state["temp_value"] = None
                        vk.messages.send(user_id=user_id, message="Введите вес в килограммах:", random_id=0, keyboard=get_cancel_keyboard())
                    else:
                        vk.messages.send(user_id=user_id, message="Выберите тип с помощью кнопок.", random_id=0, keyboard=get_rare_keyboard())
                    continue

                # Стекло ввод
                if step == "glass_input":
                    try:
                        bags = int(msg)
                        if bags <= 0:
                            raise ValueError
                        state["temp_value"] = bags
                        state["step"] = "confirm_glass"
                        vk.messages.send(user_id=user_id, message=f"Вы ввели: {bags} мешков.\nНажмите «Записать данные», чтобы сохранить, или «Отмена».", random_id=0, keyboard=get_confirm_keyboard())
                    except ValueError:
                        vk.messages.send(user_id=user_id, message="Введите целое положительное число (мешки):", random_id=0)
                    continue

                # Ожидание веса
                if step == "awaiting_weight":
                    if msg.lower() == "отмена":
                        del temp_data[user_id]
                        vk.messages.send(user_id=user_id, message="Запись отменена.", random_id=0)
                    else:
                        try:
                            weight = float(msg.replace(",", "."))
                            if weight <= 0:
                                raise ValueError
                            state["temp_value"] = weight
                            state["step"] = "confirm_weight"
                            vk.messages.send(user_id=user_id, message=f"Вы ввели: {weight} кг.\nНажмите «Записать данные», чтобы сохранить, или «Отмена».", random_id=0, keyboard=get_confirm_keyboard())
                        except ValueError:
                            vk.messages.send(user_id=user_id, message="Введите число (вес в кг, например 1.5):", random_id=0, keyboard=get_cancel_keyboard())
                    continue

                # Подтверждение стекла
                if step == "confirm_glass":
                    if msg == "Записать данные":
                        save_to_csv(user_id, state["fraction"], "мешки", state["temp_value"], "мешков", vk)
                        del temp_data[user_id]
                        vk.messages.send(user_id=user_id, message=f"✅ Записано: Стекло – {state['temp_value']} мешков.", random_id=0, keyboard=get_back_to_fractions_keyboard())
                        # возврат к главному меню
                        temp_data[user_id] = {"step": "fraction_choice"}
                        vk.messages.send(user_id=user_id, message="Выберите следующую фракцию:", random_id=0, keyboard=get_main_keyboard())
                    elif msg == "Отмена":
                        del temp_data[user_id]
                        vk.messages.send(user_id=user_id, message="Запись отменена.", random_id=0)
                    else:
                        vk.messages.send(user_id=user_id, message="Используйте кнопки.", random_id=0, keyboard=get_confirm_keyboard())
                    continue

                # Подтверждение веса
                if step == "confirm_weight":
                    if msg == "Записать данные":
                        save_to_csv(user_id, state["fraction"], state["subtype"], state["temp_value"], "кг", vk)
                        fraction = state["fraction"]
                        subtype = state["subtype"]
                        del temp_data[user_id]
                        vk.messages.send(user_id=user_id, message=f"✅ Записано: {fraction} ({subtype}) – {state['temp_value']} кг.", random_id=0, keyboard=get_back_to_fractions_keyboard())
                        # Возврат к подменю этой же фракции
                        new_state = {"fraction": fraction, "step": None}
                        if fraction == "Макулатура":
                            new_state["step"] = "paper_subtype"
                            vk.messages.send(user_id=user_id, message="Выберите тип макулатуры:", random_id=0, keyboard=get_paper_keyboard())
                        elif fraction == "Металл":
                            new_state["step"] = "metal_subtype"
                            vk.messages.send(user_id=user_id, message="Выберите тип металла:", random_id=0, keyboard=get_metal_keyboard())
                        elif fraction == "Пластик":
                            new_state["step"] = "plastic_choice"
                            vk.messages.send(user_id=user_id, message="Выберите тип пластика:", random_id=0, keyboard=get_plastic_keyboard())
                        elif fraction == "Редкости":
                            new_state["step"] = "rare_subtype"
                            vk.messages.send(user_id=user_id, message="Выберите тип редкого материала:", random_id=0, keyboard=get_rare_keyboard())
                        else:
                            new_state["step"] = "fraction_choice"
                            vk.messages.send(user_id=user_id, message="Выберите фракцию:", random_id=0, keyboard=get_main_keyboard())
                        temp_data[user_id] = new_state
                    elif msg == "Отмена":
                        del temp_data[user_id]
                        vk.messages.send(user_id=user_id, message="Запись отменена.", random_id=0)
                    else:
                        vk.messages.send(user_id=user_id, message="Используйте кнопки.", random_id=0, keyboard=get_confirm_keyboard())
                    continue

                # Сброс ошибки
                del temp_data[user_id]
                vk.messages.send(user_id=user_id, message="Ошибка. Напишите 'записать' заново.", random_id=0)
                continue

            # Неизвестная команда
            vk.messages.send(user_id=user_id, message="Напишите 'записать' для учёта веса.", random_id=0)

if __name__ == "__main__":
    main()