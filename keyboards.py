import calendar
from datetime import date
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import MONTHS_RU, SERVICES


def phone_request_keyboard() -> ReplyKeyboardMarkup:
    """Клавиатура с одной кнопкой для быстрой отправки номера телефона."""
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Поделиться номером", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


# ------------------------------------------------------------------ #
#  ГЛАВНОЕ МЕНЮ (отображается после ввода имени и после /start)
# ------------------------------------------------------------------ #
def main_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📝 Записаться на услугу", callback_data="menu:book")
    builder.button(text="📋 Мои записи",           callback_data="menu:mybookings")
    builder.adjust(1)
    return builder.as_markup()


# ------------------------------------------------------------------ #
#  УСЛУГИ
# ------------------------------------------------------------------ #
def services_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for idx, service_name in enumerate(SERVICES):
        builder.button(text=service_name, callback_data=f"svc:{idx}")
    builder.button(text="« Главное меню", callback_data="back:mainmenu")
    builder.adjust(1)
    return builder.as_markup()


# ------------------------------------------------------------------ #
#  МЕСЯЦЫ
# ------------------------------------------------------------------ #
def months_keyboard(months_ahead: int = 3) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    today = date.today()
    year, month = today.year, today.month

    for _ in range(months_ahead):
        label = f"{MONTHS_RU[month]} {year}"
        builder.button(text=label, callback_data=f"month:{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            month = 1
            year += 1

    builder.button(text="« Назад к услугам", callback_data="back:services")
    builder.adjust(1)
    return builder.as_markup()


# ------------------------------------------------------------------ #
#  КАЛЕНДАРЬ ДНЕЙ
# ------------------------------------------------------------------ #
def days_keyboard(year: int, month: int) -> InlineKeyboardMarkup:
    today = date.today()
    rows: list[list[InlineKeyboardButton]] = []

    # Шапка с днями недели
    weekdays = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    rows.append([
        InlineKeyboardButton(text=wd, callback_data="ignore")
        for wd in weekdays
    ])

    # Сетка дней
    for week in calendar.monthcalendar(year, month):
        week_buttons: list[InlineKeyboardButton] = []
        for day_num in week:
            if day_num == 0:
                week_buttons.append(InlineKeyboardButton(text=" ", callback_data="ignore"))
            elif date(year, month, day_num) < today:
                week_buttons.append(InlineKeyboardButton(text="·", callback_data="ignore"))
            else:
                week_buttons.append(InlineKeyboardButton(
                    text=str(day_num),
                    callback_data=f"day:{year:04d}-{month:02d}-{day_num:02d}",
                ))
        rows.append(week_buttons)

    rows.append([InlineKeyboardButton(text="« Назад к месяцам", callback_data="back:months")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ------------------------------------------------------------------ #
#  СВОБОДНЫЕ СЛОТЫ ВРЕМЕНИ
# ------------------------------------------------------------------ #
def times_keyboard(free_slots: list[str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for slot in free_slots:
        builder.button(text=f"✅ {slot}", callback_data=f"time:{slot}")
    builder.adjust(2)

    back = InlineKeyboardBuilder()
    back.button(text="« Назад к выбору дня", callback_data="back:days")
    builder.attach(back)
    return builder.as_markup()


def no_slots_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="« Выбрать другой день", callback_data="back:days")
    return builder.as_markup()


# ------------------------------------------------------------------ #
#  ПОДТВЕРЖДЕНИЕ ЗАПИСИ
# ------------------------------------------------------------------ #
def confirm_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить",       callback_data="confirm:yes")
    builder.button(text="« Изменить время",     callback_data="back:times")
    builder.button(text="❌ Отменить запись",   callback_data="cancel")
    builder.adjust(1)
    return builder.as_markup()


# ------------------------------------------------------------------ #
#  КНОПКИ ДЛЯ ЭКРАНА "МОИ ЗАПИСИ" (С ОТМЕНОЙ)
# ------------------------------------------------------------------ #
def my_bookings_keyboard(upcoming_slots: list[tuple[str, str]] | None = None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if upcoming_slots:
        for date_str, time_str in upcoming_slots[:5]:
            # date_str: YYYY-MM-DD -> DD.MM
            parts = date_str.split("-")
            short_date = f"{parts[2]}.{parts[1]}" if len(parts) == 3 else date_str
            builder.button(
                text=f"❌ Отменить запись {short_date} в {time_str}",
                callback_data=f"cancel_slot:{date_str}|{time_str}",
            )
    builder.button(text="📝 Записаться ещё",   callback_data="menu:book")
    builder.button(text="« Главное меню",       callback_data="back:mainmenu")
    builder.adjust(1)
    return builder.as_markup()


# ------------------------------------------------------------------ #
#  ПАНЕЛЬ АДМИНИСТРАТОРА / РУКОВОДИТЕЛЯ
# ------------------------------------------------------------------ #
def admin_panel_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Записи на сегодня",   callback_data="adm:today")
    builder.button(text="📆 Записи на завтра",    callback_data="adm:tomorrow")
    builder.button(text="📊 Сводка по салону",    callback_data="adm:stats")
    builder.button(text="📥 Скачать Excel",       callback_data="adm:excel")
    builder.button(text="👥 Администраторы",      callback_data="adm:admins")
    builder.adjust(2, 1, 2)
    return builder.as_markup()


# ------------------------------------------------------------------ #
#  КНОПКИ ДЛЯ НАПОМИНАНИЯ КЛИЕНТУ ЗА 2 ЧАСА ДО ВИЗИТА
# ------------------------------------------------------------------ #
def reminder_keyboard(date_str: str, time_str: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтверждаю, приду", callback_data=f"rem_ok:{date_str}|{time_str}")
    builder.button(text="❌ Отменить визит",     callback_data=f"cancel_slot:{date_str}|{time_str}")
    builder.adjust(1)
    return builder.as_markup()
