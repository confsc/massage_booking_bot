import calendar
from datetime import date
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import MONTHS_RU, SERVICES


def services_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура со списком услуг (передаем индекс, чтобы уложиться в лимит 64 байта)."""
    builder = InlineKeyboardBuilder()
    for idx, service_name in enumerate(SERVICES):
        builder.button(text=service_name, callback_data=f"svc:{idx}")
    builder.adjust(1)
    return builder.as_markup()


def months_keyboard(months_ahead: int = 3) -> InlineKeyboardMarkup:
    """Клавиатура для выбора месяца (текущий + следующие месяцы)."""
    builder = InlineKeyboardBuilder()
    today = date.today()
    year = today.year
    month = today.month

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


def days_keyboard(year: int, month: int) -> InlineKeyboardMarkup:
    """Календарная сетка для выбора дня в выбранном месяце."""
    today = date.today()
    rows: list[list[InlineKeyboardButton]] = []

    # Шапка с днями недели
    weekdays = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    rows.append(
        [InlineKeyboardButton(text=wd, callback_data="ignore") for wd in weekdays]
    )

    # Сетка дней месяца
    month_matrix = calendar.monthcalendar(year, month)
    for week in month_matrix:
        week_buttons: list[InlineKeyboardButton] = []
        for day_num in week:
            if day_num == 0:
                week_buttons.append(InlineKeyboardButton(text=" ", callback_data="ignore"))
                continue

            current_day = date(year, month, day_num)
            if current_day < today:
                # Прошедшие дни нельзя выбрать
                week_buttons.append(InlineKeyboardButton(text="·", callback_data="ignore"))
            else:
                week_buttons.append(
                    InlineKeyboardButton(
                        text=str(day_num),
                        callback_data=f"day:{year:04d}-{month:02d}-{day_num:02d}",
                    )
                )
        rows.append(week_buttons)

    rows.append(
        [InlineKeyboardButton(text="« Назад к месяцам", callback_data="back:months")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def times_keyboard(free_slots: list[str]) -> InlineKeyboardMarkup:
    """Клавиатура только со свободными временными слотами."""
    builder = InlineKeyboardBuilder()
    for slot in free_slots:
        builder.button(text=f"✅ {slot}", callback_data=f"time:{slot}")

    # Выстраиваем кнопки времени по 2 в ряд, а кнопку «Назад» отдельной строкой
    if free_slots:
        builder.adjust(2)

    back_row = InlineKeyboardBuilder()
    back_row.button(text="« Назад к выбору дня", callback_data="back:days")
    builder.attach(back_row)
    return builder.as_markup()


def no_slots_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура, если все слоты на день заняты."""
    builder = InlineKeyboardBuilder()
    builder.button(text="« Выбрать другой день", callback_data="back:days")
    return builder.as_markup()


def confirm_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура подтверждения записи."""
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить запись", callback_data="confirm:yes")
    builder.button(text="« Изменить время", callback_data="back:times")
    builder.button(text="❌ Отменить", callback_data="cancel")
    builder.adjust(1)
    return builder.as_markup()
