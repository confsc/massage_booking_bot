import asyncio
import logging
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from config import BOT_TOKEN, MONTHS_RU, SERVICES, WORK_SLOTS
import keyboards as kb
import sheets

logging.basicConfig(level=logging.INFO)


class BookingState(StatesGroup):
    choosing_service = State()
    choosing_month = State()
    choosing_day = State()
    choosing_time = State()
    confirming = State()


dp = Dispatcher()


def format_date_ru(date_str: str) -> str:
    """Преобразует '2026-11-28' в '28 ноября 2026'."""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    month_name = MONTHS_RU[dt.month].lower()
    # Склоняем название месяца для красивого вывода
    if dt.month in (3, 8):
        month_genitive = f"{month_name}а"
    else:
        month_genitive = f"{month_name[:-1]}я"
    return f"{dt.day} {month_genitive} {dt.year}"


async def show_time_selection(callback: CallbackQuery, state: FSMContext, date_str: str):
    """Загружает занятые слоты из Google Таблицы и показывает свободные."""
    try:
        booked_slots = await asyncio.to_thread(sheets.get_booked_slots, date_str)
    except Exception as exc:
        logging.exception("Ошибка при чтении Google Таблицы")
        await callback.message.edit_text(
            "⚠️ Не удалось получить расписание из Google Таблицы.\n"
            f"Проверьте настройки доступа и попробуйте снова.\n\nОшибка: {exc}"
        )
        return

    free_slots = [slot for slot in WORK_SLOTS if slot not in booked_slots]
    data = await state.get_data()
    service = data.get("service", "Не выбрана")
    pretty_date = format_date_ru(date_str)

    if booked_slots:
        booked_text = ", ".join(booked_slots)
        status_line = f"🔴 <b>Уже занятое время:</b> {booked_text}"
    else:
        status_line = "🟢 <b>На этот день пока все слоты свободны!</b>"

    if not free_slots:
        await callback.message.edit_text(
            f"💆 <b>Услуга:</b> {service}\n"
            f"📅 <b>Дата:</b> {pretty_date}\n\n"
            f"{status_line}\n\n"
            "😔 К сожалению, свободного времени на этот день не осталось. "
            "Выберите, пожалуйста, другую дату.",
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


@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(BookingState.choosing_service)
    await message.answer(
        "👋 Добро пожаловать в массажный салон!\n\n"
        "Выберите вид услуги для записи:",
        reply_markup=kb.services_keyboard(),
    )


@dp.callback_query(F.data == "ignore")
async def ignore_callback(callback: CallbackQuery):
    await callback.answer()


@dp.callback_query(F.data == "cancel")
async def cancel_booking(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "❌ Запись отменена.\n\nЧтобы начать заново, отправьте /start"
    )
    await callback.answer()


# ----------------- ВЫБОР УСЛУГИ -> ВЫБОР МЕСЯЦА -----------------
@dp.callback_query(BookingState.choosing_service, F.data.startswith("svc:"))
async def process_service(callback: CallbackQuery, state: FSMContext):
    idx = int(callback.data.split(":")[1])
    service = SERVICES[idx]
    await state.update_data(service=service)
    await state.set_state(BookingState.choosing_month)

    await callback.message.edit_text(
        f"💆 <b>Выбрана услуга:</b> {service}\n\n"
        "📆 <b>Выберите месяц:</b>",
        parse_mode="HTML",
        reply_markup=kb.months_keyboard(),
    )
    await callback.answer()


@dp.callback_query(F.data == "back:services")
async def back_to_services(callback: CallbackQuery, state: FSMContext):
    await state.set_state(BookingState.choosing_service)
    await callback.message.edit_text(
        "Выберите вид услуги для записи:",
        reply_markup=kb.services_keyboard(),
    )
    await callback.answer()


# ----------------- ВЫБОР МЕСЯЦА -> ВЫБОР ДНЯ -----------------
@dp.callback_query(BookingState.choosing_month, F.data.startswith("month:"))
async def process_month(callback: CallbackQuery, state: FSMContext):
    year_str, month_str = callback.data.split(":")[1].split("-")
    year, month = int(year_str), int(month_str)

    await state.update_data(year=year, month=month)
    await state.set_state(BookingState.choosing_day)

    data = await state.get_data()
    service = data.get("service", "")

    await callback.message.edit_text(
        f"💆 <b>Услуга:</b> {service}\n"
        f"📆 <b>Месяц:</b> {MONTHS_RU[month]} {year}\n\n"
        "📅 <b>Выберите день:</b>",
        parse_mode="HTML",
        reply_markup=kb.days_keyboard(year, month),
    )
    await callback.answer()


@dp.callback_query(F.data == "back:months")
async def back_to_months(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    service = data.get("service", "")
    await state.set_state(BookingState.choosing_month)

    await callback.message.edit_text(
        f"💆 <b>Выбрана услуга:</b> {service}\n\n"
        "📆 <b>Выберите месяц:</b>",
        parse_mode="HTML",
        reply_markup=kb.months_keyboard(),
    )
    await callback.answer()


# ----------------- ВЫБОР ДНЯ -> СПИСОК ЗАНЯТЫХ И СВОБОДНЫХ СЛОТОВ -----------------
@dp.callback_query(BookingState.choosing_day, F.data.startswith("day:"))
async def process_day(callback: CallbackQuery, state: FSMContext):
    date_str = callback.data.split(":")[1]
    await state.update_data(date_str=date_str)
    await callback.answer("Проверяю расписание...")
    await show_time_selection(callback, state, date_str)


@dp.callback_query(F.data == "back:days")
async def back_to_days(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    year = data["year"]
    month = data["month"]
    service = data.get("service", "")
    await state.set_state(BookingState.choosing_day)

    await callback.message.edit_text(
        f"💆 <b>Услуга:</b> {service}\n"
        f"📆 <b>Месяц:</b> {MONTHS_RU[month]} {year}\n\n"
        "📅 <b>Выберите день:</b>",
        parse_mode="HTML",
        reply_markup=kb.days_keyboard(year, month),
    )
    await callback.answer()


# ----------------- ВЫБОР ВРЕМЕНИ -> ПОДТВЕРЖДЕНИЕ -----------------
@dp.callback_query(BookingState.choosing_time, F.data.startswith("time:"))
async def process_time(callback: CallbackQuery, state: FSMContext):
    time_str = callback.data.split(":", 1)[1]
    await state.update_data(time_str=time_str)
    await state.set_state(BookingState.confirming)

    data = await state.get_data()
    pretty_date = format_date_ru(data["date_str"])

    await callback.message.edit_text(
        "📋 <b>Проверьте детали вашей записи:</b>\n\n"
        f"💆 <b>Услуга:</b> {data['service']}\n"
        f"📅 <b>Дата:</b> {pretty_date}\n"
        f"⏰ <b>Время:</b> {time_str}\n\n"
        "Подтверждаете запись?",
        parse_mode="HTML",
        reply_markup=kb.confirm_keyboard(),
    )
    await callback.answer()


@dp.callback_query(F.data == "back:times")
async def back_to_times(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await callback.answer("Обновляю слоты...")
    await show_time_selection(callback, state, data["date_str"])


# ----------------- СОХРАНЕНИЕ В GOOGLE ТАБЛИЦУ -----------------
@dp.callback_query(BookingState.confirming, F.data == "confirm:yes")
async def confirm_booking(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    date_str = data["date_str"]
    time_str = data["time_str"]
    service = data["service"]

    await callback.answer("Сохраняю запись...")

    # Повторная проверка прямо перед записью (защита от одновременной брони)
    try:
        booked_slots = await asyncio.to_thread(sheets.get_booked_slots, date_str)
        if time_str in booked_slots:
            await callback.message.edit_text(
                "⚠️ Пока вы подтверждали запись, это время уже успели занять.\n"
                "Давайте выберем другое свободное время!"
            )
            await show_time_selection(callback, state, date_str)
            return

        user = callback.from_user
        client_name = user.full_name or "Без имени"
        tg_username = f"@{user.username}" if user.username else f"id:{user.id}"

        await asyncio.to_thread(
            sheets.add_booking,
            service=service,
            date_str=date_str,
            time_str=time_str,
            client_name=client_name,
            tg_username=tg_username,
        )
    except Exception as exc:
        logging.exception("Ошибка при записи в Google Таблицу")
        await callback.message.edit_text(
            f"⚠️ Произошла ошибка при сохранении в таблицу: {exc}"
        )
        return

    await state.clear()
    pretty_date = format_date_ru(date_str)

    await callback.message.edit_text(
        "✅ <b>Вы успешно записаны!</b>\n\n"
        f"💆 <b>Услуга:</b> {service}\n"
        f"📅 <b>Дата:</b> {pretty_date}\n"
        f"⏰ <b>Время:</b> {time_str}\n\n"
        "Ждём вас в нашем салоне! Чтобы создать ещё одну запись, нажмите /start.",
        parse_mode="HTML",
    )


async def main():
    if not BOT_TOKEN:
        raise ValueError("Не задан BOT_TOKEN в файле .env")
    bot = Bot(token=BOT_TOKEN)
    logging.info("Бот запущен и готов к работе...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
