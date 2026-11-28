import asyncio
import html
import logging
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from config import BOT_TOKEN, MONTHS_RU, SERVICES, WORK_SLOTS
import keyboards as kb
import yandex_sheets as sheets

logging.basicConfig(level=logging.INFO)


class BookingState(StatesGroup):
    entering_name    = State()   # Ввод имени
    choosing_service = State()   # Выбор услуги
    choosing_month   = State()   # Выбор месяца
    choosing_day     = State()   # Выбор дня
    choosing_time    = State()   # Выбор времени
    confirming       = State()   # Подтверждение


dp = Dispatcher()


def format_date_ru(date_str: str) -> str:
    """Преобразует '2026-11-29' в '29 ноября 2026'."""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    month_name = MONTHS_RU[dt.month].lower()
    if dt.month in (3, 8):
        month_genitive = f"{month_name}а"
    else:
        month_genitive = f"{month_name[:-1]}я"
    return f"{dt.day} {month_genitive} {dt.year}"


def get_tg_identifier(user) -> str:
    """Единый идентификатор пользователя Telegram для таблицы."""
    return f"@{user.username}" if user.username else f"id:{user.id}"


async def show_main_menu(target: Message | CallbackQuery, state: FSMContext, edit: bool = False):
    """Показывает главное меню (Записаться / Мои записи)."""
    data = await state.get_data()
    name = html.escape(data.get("client_name", ""))
    greeting = f"Рады видеть вас, <b>{name}</b>! 👋\n\n" if name else "👋 <b>Главное меню</b>\n\n"
    text = f"{greeting}Выберите действие:"

    if edit and isinstance(target, CallbackQuery):
        await target.message.edit_text(text, parse_mode="HTML", reply_markup=kb.main_menu_keyboard())
    elif isinstance(target, CallbackQuery):
        await target.message.answer(text, parse_mode="HTML", reply_markup=kb.main_menu_keyboard())
    else:
        await target.answer(text, parse_mode="HTML", reply_markup=kb.main_menu_keyboard())


async def show_time_selection(callback: CallbackQuery, state: FSMContext, date_str: str):
    """Загружает занятые слоты из таблицы и показывает свободные."""
    try:
        booked_slots = await asyncio.to_thread(sheets.get_booked_slots, date_str)
    except Exception as exc:
        logging.exception("Ошибка при чтении расписания")
        await callback.message.edit_text(
            f"⚠️ Не удалось получить расписание.\nОшибка: {html.escape(str(exc))}",
            parse_mode="HTML",
            reply_markup=kb.no_slots_keyboard(),
        )
        return

    free_slots = [slot for slot in WORK_SLOTS if slot not in booked_slots]
    data = await state.get_data()
    service = html.escape(data.get("service", "Не выбрана"))
    pretty_date = format_date_ru(date_str)

    if booked_slots:
        status_line = f"🔴 <b>Уже занято:</b> {', '.join(booked_slots)}"
    else:
        status_line = "🟢 <b>На этот день все слоты свободны!</b>"

    if not free_slots:
        await state.set_state(BookingState.choosing_day)
        await callback.message.edit_text(
            f"💆 <b>Услуга:</b> {service}\n"
            f"📅 <b>Дата:</b> {pretty_date}\n\n"
            f"{status_line}\n\n"
            "😔 На этот день мест не осталось. Выберите другую дату.",
            parse_mode="HTML",
            reply_markup=kb.no_slots_keyboard(),
        )
        return

    await state.set_state(BookingState.choosing_time)
    await callback.message.edit_text(
        f"💆 <b>Услуга:</b> {service}\n"
        f"📅 <b>Дата:</b> {pretty_date}\n\n"
        f"{status_line}\n\n"
        "👇 <b>Выберите свободное время:</b>",
        parse_mode="HTML",
        reply_markup=kb.times_keyboard(free_slots),
    )


# ===================== СТАРТ И ГЛАВНОЕ МЕНЮ =====================

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    data = await state.get_data()
    saved_name = data.get("client_name")
    await state.clear()

    if saved_name:
        await state.update_data(client_name=saved_name)
        await show_main_menu(message, state, edit=False)
    else:
        await state.set_state(BookingState.entering_name)
        await message.answer(
            "👋 Добро пожаловать в массажный салон!\n\n"
            "Для начала, пожалуйста, введите ваше <b>имя и фамилию</b>:",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )


@dp.message(BookingState.entering_name)
async def process_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("⚠️ Пожалуйста, введите корректное имя (минимум 2 символа).")
        return

    await state.update_data(client_name=name)
    await state.set_state(None)
    await show_main_menu(message, state, edit=False)


@dp.callback_query(F.data == "back:mainmenu")
async def back_to_main_menu(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    saved_name = data.get("client_name")
    await state.set_state(None)
    if saved_name:
        await state.update_data(client_name=saved_name)
    await show_main_menu(callback, state, edit=True)


@dp.callback_query(F.data == "menu:book")
async def menu_book(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    if not data.get("client_name"):
        await state.set_state(BookingState.entering_name)
        await callback.message.edit_text(
            "Пожалуйста, введите ваше <b>имя и фамилию</b> ответным сообщением:",
            parse_mode="HTML",
        )
        return

    await state.set_state(BookingState.choosing_service)
    name = html.escape(data["client_name"])
    await callback.message.edit_text(
        f"👤 <b>Клиент:</b> {name}\n\n"
        "💆 <b>Выберите вид услуги:</b>",
        parse_mode="HTML",
        reply_markup=kb.services_keyboard(),
    )


@dp.callback_query(F.data == "menu:mybookings")
async def menu_my_bookings(callback: CallbackQuery, state: FSMContext):
    await callback.answer("Загружаю ваши записи...")
    tg_id = get_tg_identifier(callback.from_user)

    try:
        records = await asyncio.to_thread(sheets.get_user_bookings, tg_id)
    except Exception as exc:
        logging.exception("Ошибка при загрузке записей пользователя")
        await callback.message.edit_text(
            f"⚠️ Не удалось загрузить записи: {html.escape(str(exc))}",
            parse_mode="HTML",
            reply_markup=kb.my_bookings_keyboard(),
        )
        return

    if not records:
        await callback.message.edit_text(
            "📋 <b>Ваши записи</b>\n\n"
            "У вас пока нет активных записей.\n"
            "Нажмите кнопку ниже, чтобы записаться на сеанс!",
            parse_mode="HTML",
            reply_markup=kb.my_bookings_keyboard(),
        )
        return

    now = datetime.now()
    upcoming_lines = []
    past_lines = []

    for rec in records:
        service = html.escape(str(rec[1]))
        date_str = str(rec[2]).strip()
        time_str = str(rec[3]).strip()
        pretty_date = format_date_ru(date_str)
        line = f"• <b>{pretty_date} в {time_str}</b> — {service}"

        try:
            dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
            if dt >= now:
                upcoming_lines.append(line)
            else:
                past_lines.append(line)
        except Exception:
            upcoming_lines.append(line)

    parts = ["📋 <b>Ваши записи:</b>\n"]
    if upcoming_lines:
        parts.append("🟢 <b>Предстоящие:</b>\n" + "\n".join(upcoming_lines))
    if past_lines:
        parts.append("\n⚪ <b>Прошедшие:</b>\n" + "\n".join(past_lines[-5:]))

    await callback.message.edit_text(
        "\n".join(parts),
        parse_mode="HTML",
        reply_markup=kb.my_bookings_keyboard(),
    )


# ===================== ШАГ 1: УСЛУГА =====================

@dp.callback_query(BookingState.choosing_service, F.data.startswith("svc:"))
async def process_service(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    idx = int(callback.data.split(":")[1])
    service = SERVICES[idx]
    await state.update_data(service=service)
    await state.set_state(BookingState.choosing_month)

    data = await state.get_data()
    name = html.escape(data.get("client_name", ""))

    await callback.message.edit_text(
        f"👤 <b>Клиент:</b> {name}\n"
        f"💆 <b>Услуга:</b> {html.escape(service)}\n\n"
        "📆 <b>Выберите месяц:</b>",
        parse_mode="HTML",
        reply_markup=kb.months_keyboard(),
    )


@dp.callback_query(F.data == "back:services")
async def back_to_services(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    name = html.escape(data.get("client_name", ""))
    await state.set_state(BookingState.choosing_service)
    await callback.message.edit_text(
        f"👤 <b>Клиент:</b> {name}\n\n"
        "💆 <b>Выберите вид услуги:</b>" if name else "💆 <b>Выберите вид услуги:</b>",
        parse_mode="HTML",
        reply_markup=kb.services_keyboard(),
    )


# ===================== ШАГ 2: МЕСЯЦ =====================

@dp.callback_query(BookingState.choosing_month, F.data.startswith("month:"))
async def process_month(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    year_str, month_str = callback.data.split(":")[1].split("-")
    year, month = int(year_str), int(month_str)
    await state.update_data(year=year, month=month)
    await state.set_state(BookingState.choosing_day)

    data = await state.get_data()
    await callback.message.edit_text(
        f"👤 <b>Клиент:</b> {html.escape(data.get('client_name', ''))}\n"
        f"💆 <b>Услуга:</b> {html.escape(data.get('service', ''))}\n"
        f"📆 <b>Месяц:</b> {MONTHS_RU[month]} {year}\n\n"
        "📅 <b>Выберите день:</b>",
        parse_mode="HTML",
        reply_markup=kb.days_keyboard(year, month),
    )


@dp.callback_query(F.data == "back:months")
async def back_to_months(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    await state.set_state(BookingState.choosing_month)
    await callback.message.edit_text(
        f"👤 <b>Клиент:</b> {html.escape(data.get('client_name', ''))}\n"
        f"💆 <b>Услуга:</b> {html.escape(data.get('service', ''))}\n\n"
        "📆 <b>Выберите месяц:</b>",
        parse_mode="HTML",
        reply_markup=kb.months_keyboard(),
    )


# ===================== ШАГ 3: ДЕНЬ =====================

@dp.callback_query(BookingState.choosing_day, F.data.startswith("day:"))
async def process_day(callback: CallbackQuery, state: FSMContext):
    date_str = callback.data.split(":")[1]
    await state.update_data(date_str=date_str)
    await callback.answer("Проверяю расписание...")
    await show_time_selection(callback, state, date_str)


@dp.callback_query(F.data == "back:days")
async def back_to_days(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    year = data.get("year")
    month = data.get("month")
    if not year or not month:
        # Если данные устарели (например, после перезапуска бота) — возвращаем к выбору месяца
        await back_to_months(callback, state)
        return

    await state.set_state(BookingState.choosing_day)
    await callback.message.edit_text(
        f"👤 <b>Клиент:</b> {html.escape(data.get('client_name', ''))}\n"
        f"💆 <b>Услуга:</b> {html.escape(data.get('service', ''))}\n"
        f"📆 <b>Месяц:</b> {MONTHS_RU[month]} {year}\n\n"
        "📅 <b>Выберите день:</b>",
        parse_mode="HTML",
        reply_markup=kb.days_keyboard(year, month),
    )


# ===================== ШАГ 4: ВРЕМЯ =====================

@dp.callback_query(BookingState.choosing_time, F.data.startswith("time:"))
async def process_time(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    time_str = callback.data.split(":", 1)[1]
    await state.update_data(time_str=time_str)
    await state.set_state(BookingState.confirming)

    data = await state.get_data()
    pretty_date = format_date_ru(data["date_str"])

    await callback.message.edit_text(
        "📋 <b>Проверьте детали вашей записи:</b>\n\n"
        f"👤 <b>Имя:</b> {html.escape(data.get('client_name', ''))}\n"
        f"💆 <b>Услуга:</b> {html.escape(data['service'])}\n"
        f"📅 <b>Дата:</b> {pretty_date}\n"
        f"⏰ <b>Время:</b> {time_str}\n\n"
        "Всё верно?",
        parse_mode="HTML",
        reply_markup=kb.confirm_keyboard(),
    )


@dp.callback_query(F.data == "back:times")
async def back_to_times(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    date_str = data.get("date_str")
    if not date_str:
        await callback.answer()
        await back_to_months(callback, state)
        return

    await callback.answer("Обновляю слоты...")
    await show_time_selection(callback, state, date_str)


# ===================== ШАГ 5: ПОДТВЕРЖДЕНИЕ И СОХРАНЕНИЕ =====================

@dp.callback_query(BookingState.confirming, F.data == "confirm:yes")
async def confirm_booking(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    date_str = data["date_str"]
    time_str = data["time_str"]
    service = data["service"]
    client_name = data.get("client_name", callback.from_user.full_name or "Без имени")

    await callback.answer("Сохраняю запись...")

    try:
        booked_slots = await asyncio.to_thread(sheets.get_booked_slots, date_str)
        if time_str in booked_slots:
            await callback.message.edit_text(
                "⚠️ Это время только что заняли. Выберите другой слот!"
            )
            await show_time_selection(callback, state, date_str)
            return

        tg_username = get_tg_identifier(callback.from_user)

        await asyncio.to_thread(
            sheets.add_booking,
            service=service,
            date_str=date_str,
            time_str=time_str,
            client_name=client_name,
            tg_username=tg_username,
        )
    except Exception as exc:
        logging.exception("Ошибка при сохранении записи")
        await callback.message.edit_text(
            f"⚠️ Произошла ошибка при сохранении: {html.escape(str(exc))}",
            parse_mode="HTML",
            reply_markup=kb.main_menu_keyboard(),
        )
        return

    await state.set_state(None)
    await state.update_data(client_name=client_name)
    pretty_date = format_date_ru(date_str)

    await callback.message.edit_text(
        "✅ <b>Вы успешно записаны!</b>\n\n"
        f"👤 <b>Имя:</b> {html.escape(client_name)}\n"
        f"💆 <b>Услуга:</b> {html.escape(service)}\n"
        f"📅 <b>Дата:</b> {pretty_date}\n"
        f"⏰ <b>Время:</b> {time_str}\n\n"
        "Запись сохранена в расписании. Ждём вас! 🙌",
        parse_mode="HTML",
        reply_markup=kb.my_bookings_keyboard(),
    )


@dp.callback_query(F.data == "ignore")
async def ignore_callback(callback: CallbackQuery):
    await callback.answer()


@dp.callback_query(F.data == "cancel")
async def cancel_booking(callback: CallbackQuery, state: FSMContext):
    await callback.answer("Запись отменена")
    data = await state.get_data()
    saved_name = data.get("client_name")
    await state.clear()
    if saved_name:
        await state.update_data(client_name=saved_name)
    await show_main_menu(callback, state, edit=True)


# ===================== ЗАПУСК =====================

async def main():
    if not BOT_TOKEN:
        raise ValueError("Не задан BOT_TOKEN в файле .env")
    bot = Bot(token=BOT_TOKEN)
    logging.info("Бот запущен и готов к работе...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
