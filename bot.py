import asyncio
import html
import json
import logging
from datetime import datetime
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from config import (
    ADMIN_CHAT_ID,
    BOT_TOKEN,
    MONTHS_RU,
    SERVICES,
    WEB_PORT,
    WORK_SLOTS,
)
import keyboards as kb
import yandex_sheets as sheets

logging.basicConfig(level=logging.INFO)


def _parse_admin_ids(raw: str) -> list[str]:
    return [x.strip() for x in raw.split(",") if x.strip().lstrip("-").isdigit()]


# Список ID администраторов (первый в списке — главный владелец)
ADMIN_IDS: list[str] = _parse_admin_ids(ADMIN_CHAT_ID)


class BookingState(StatesGroup):
    entering_name    = State()
    entering_phone   = State()
    choosing_service = State()
    choosing_month   = State()
    choosing_day     = State()
    choosing_time    = State()
    confirming       = State()


dp = Dispatcher()
bot_instance: Bot = None
USER_CACHE_FILE = Path("user_cache.json")


def _load_user_cache() -> dict:
    if USER_CACHE_FILE.exists():
        try:
            return json.loads(USER_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_user_cache(cache: dict) -> None:
    try:
        USER_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        logging.warning(f"Не удалось сохранить кэш пользователей: {exc}")


async def save_user_data(user_id: int, state: FSMContext, tg_identifier: str | None = None, **kwargs) -> dict:
    """Сохраняет данные и в FSMContext, и на диск, чтобы кнопки не умирали после перезапуска бота."""
    await state.update_data(**kwargs)
    data = await state.get_data()

    cache = _load_user_cache()
    uid = str(user_id)
    user_entry = cache.get(uid, {})
    user_entry.update(data)
    user_entry["chat_id"] = user_id
    if tg_identifier:
        user_entry["tg_identifier"] = tg_identifier
    cache[uid] = user_entry
    _save_user_cache(cache)
    return user_entry


def find_chat_id_by_tg_identifier(tg_identifier: str) -> int | None:
    """Находит числовой chat_id клиента по его @username или id:123 для отправки напоминания."""
    if tg_identifier.startswith("id:"):
        try:
            return int(tg_identifier.split(":", 1)[1])
        except ValueError:
            return None
    cache = _load_user_cache()
    for uid, entry in cache.items():
        if entry.get("tg_identifier") == tg_identifier:
            return entry.get("chat_id") or int(uid)
    return None


async def get_user_data_safe(user_id: int, state: FSMContext) -> dict:
    """Достает данные из FSMContext, а если бот перезапускался — восстанавливает с диска."""
    data = await state.get_data()
    if not data:
        cache = _load_user_cache()
        data = cache.get(str(user_id), {})
        if data:
            await state.update_data(**data)
    return data


def format_date_ru(date_str: str) -> str:
    """'2026-11-29' → '29 ноября 2026'"""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        month_name = MONTHS_RU[dt.month].lower()
        month_genitive = f"{month_name}а" if dt.month in (3, 8) else f"{month_name[:-1]}я"
        return f"{dt.day} {month_genitive} {dt.year}"
    except Exception:
        return date_str


def get_tg_identifier(user) -> str:
    return f"@{user.username}" if user.username else f"id:{user.id}"


def build_admin_lead_keyboard(phone: str, tg_username: str | None = None) -> InlineKeyboardMarkup:
    """Создает единую клавиатуру для карточки заявки админу (с сайта и из Telegram)."""
    clean_phone = "".join(filter(str.isdigit, phone or ""))
    button_rows = []
    contact_row = []

    if tg_username and tg_username.startswith("@"):
        contact_row.append(
            InlineKeyboardButton(text="✈️ Telegram", url=f"https://t.me/{tg_username.lstrip('@')}")
        )
    elif clean_phone:
        contact_row.append(
            InlineKeyboardButton(text="✈️ Telegram", url=f"https://t.me/+{clean_phone}")
        )

    if clean_phone:
        contact_row.append(
            InlineKeyboardButton(text="💬 WhatsApp", url=f"https://wa.me/{clean_phone}")
        )

    if contact_row:
        button_rows.append(contact_row)

    button_rows.append([
        InlineKeyboardButton(text="✅ Взял в работу", callback_data=f"lead:claim:{Date_now()}")
    ])
    return InlineKeyboardMarkup(inline_keyboard=button_rows)


def save_admin_ids_to_files(ids: list[str]):
    """Сохраняет список ADMIN_CHAT_ID в .env и website/config.js."""
    global ADMIN_IDS
    ADMIN_IDS = ids
    joined = ",".join(ids)
    primary_id = ids[0] if ids else ""

    # 1. Обновляем .env
    env_path = Path(".env")
    if env_path.exists():
        content = env_path.read_text(encoding="utf-8")
        if "ADMIN_CHAT_ID=" in content:
            lines = []
            for line in content.splitlines():
                if line.startswith("ADMIN_CHAT_ID="):
                    lines.append(f"ADMIN_CHAT_ID={joined}")
                else:
                    lines.append(line)
            env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            env_path.write_text(content.strip() + f"\nADMIN_CHAT_ID={joined}\n", encoding="utf-8")

    # 2. Обновляем website/config.js
    cfg_js_path = Path("website/config.js")
    if cfg_js_path.exists():
        js_content = cfg_js_path.read_text(encoding="utf-8")
        import re
        new_js = re.sub(r'ADMIN_CHAT_ID:\s*".*?"', f'ADMIN_CHAT_ID: "{primary_id}"', js_content)
        cfg_js_path.write_text(new_js, encoding="utf-8")


async def sync_bot_commands():
    """Настраивает видимость команд: клиентам — только /start, админам — персональное меню."""
    if not bot_instance:
        return

    # Обычные клиенты видят ТОЛЬКО /start
    client_commands = [
        BotCommand(command="start", description="Записаться на сеанс / Мои записи"),
    ]
    await bot_instance.set_my_commands(client_commands, scope=BotCommandScopeDefault())

    # Администраторы видят панель и выгрузку Excel
    admin_commands = [
        BotCommand(command="start", description="Меню клиента"),
        BotCommand(command="admin", description="Панель администратора"),
        BotCommand(command="excel", description="Скачать таблицу Excel"),
    ]
    owner_commands = admin_commands + [
        BotCommand(command="admins", description="Список администраторов"),
        BotCommand(command="addadmin", description="Добавить админа (/addadmin ID)"),
        BotCommand(command="deladmin", description="Удалить админа (/deladmin ID)"),
    ]

    for idx, aid in enumerate(ADMIN_IDS):
        try:
            cmds = owner_commands if idx == 0 else admin_commands
            await bot_instance.set_my_commands(cmds, scope=BotCommandScopeChat(chat_id=int(aid)))
        except Exception as exc:
            logging.warning(f"Не удалось задать команды для админа {aid}: {exc}")


async def notify_all_admins(text: str, reply_markup: InlineKeyboardMarkup | None = None):
    """Отправляет уведомление всем назначенным администраторам."""
    for aid in ADMIN_IDS:
        try:
            await bot_instance.send_message(
                chat_id=aid,
                text=text,
                parse_mode="HTML",
                reply_markup=reply_markup,
            )
        except Exception as exc:
            logging.warning(f"Не удалось отправить уведомление админу {aid}: {exc}")


async def show_main_menu(target: Message | CallbackQuery, state: FSMContext, edit: bool = False):
    data = await get_user_data_safe(target.from_user.id, state)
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
    data = await get_user_data_safe(callback.from_user.id, state)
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


# ===================== КОМАНДА /admin И ПАНЕЛЬ РУКОВОДИТЕЛЯ =====================

def is_admin(user_id: int) -> bool:
    """Проверяет, входит ли пользователь в список администраторов."""
    return str(user_id) in ADMIN_IDS


def is_owner(user_id: int) -> bool:
    """Проверяет, является ли пользователь главным владельцем (первый ID в списке)."""
    return bool(ADMIN_IDS) and str(user_id) == ADMIN_IDS[0]


@dp.message(Command("myid"))
async def cmd_myid(message: Message):
    """Скрытая команда (не в меню) — позволяет новому сотруднику узнать свой ID."""
    await message.answer(
        f"🆔 Ваш Telegram ID: <code>{message.from_user.id}</code>\n\n"
        "Перешлите эти цифры руководителю, чтобы он добавил вас командой:\n"
        f"<code>/addadmin {message.from_user.id}</code>",
        parse_mode="HTML",
    )


@dp.message(Command("admin"))
async def cmd_admin(message: Message):
    """Открывает панель администратора (первый запуск привязывает владельца и закрывает доступ остальным)."""
    user_id = str(message.from_user.id)

    if not ADMIN_IDS:
        save_admin_ids_to_files([user_id])
        await sync_bot_commands()
        intro = f"🆔 Вы назначены главным владельцем (ID: <code>{user_id}</code>).\n\n"
    elif not is_admin(message.from_user.id):
        await message.answer("⛔ Доступ запрещён. Эта команда доступна только администратору салона.")
        return
    else:
        role = "Главный владелец" if is_owner(message.from_user.id) else "Администратор"
        intro = f"🆔 {role}: <code>{user_id}</code> (уведомления активны)\n\n"

    await message.answer(
        "👑 <b>Панель руководителя / администратора</b>\n\n"
        f"{intro}"
        "🔔 Сюда мгновенно прилетают новые заявки с сайта и из бота.\n"
        "Выберите действие:",
        parse_mode="HTML",
        reply_markup=kb.admin_panel_keyboard(),
    )


def _format_admins_list_text() -> str:
    if not ADMIN_IDS:
        return "Список администраторов пуст."
    lines = ["👥 <b>Команда администраторов:</b>\n"]
    for idx, aid in enumerate(ADMIN_IDS):
        role = "👑 Главный владелец" if idx == 0 else "👤 Администратор"
        lines.append(f"• {role}: <code>{aid}</code>")
    lines.append(
        "\n<b>Как добавить сотрудника:</b>\n"
        "1. Попросите сотрудника зайти в бота и написать скрытую команду <code>/myid</code> (она не отображается в меню клиентов).\n"
        "2. Отправьте боту: <code>/addadmin ID_сотрудника</code>\n"
        "3. Чтобы убрать доступ: <code>/deladmin ID_сотрудника</code>"
    )
    return "\n".join(lines)


@dp.message(Command("admins"))
async def cmd_admins(message: Message):
    if not is_owner(message.from_user.id):
        await message.answer("⛔ Управление списком администраторов доступно только главному владельцу.")
        return
    await message.answer(_format_admins_list_text(), parse_mode="HTML")


@dp.message(Command("addadmin"))
async def cmd_addadmin(message: Message):
    if not is_owner(message.from_user.id):
        await message.answer("⛔ Добавлять администраторов может только главный владелец.")
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].lstrip("-").isdigit():
        await message.answer(
            "Укажите Telegram ID сотрудника после команды, например:\n"
            "<code>/addadmin 123456789</code>\n\n"
            "Сотрудник может узнать свой ID, написав боту скрытую команду <code>/myid</code>.",
            parse_mode="HTML",
        )
        return

    new_id = parts[1].strip()
    if new_id in ADMIN_IDS:
        await message.answer(f"Пользователь <code>{new_id}</code> уже является администратором.", parse_mode="HTML")
        return

    save_admin_ids_to_files(ADMIN_IDS + [new_id])
    await sync_bot_commands()
    await message.answer(
        f"✅ Администратор <code>{new_id}</code> добавлен!\n\n"
        "Ему автоматически открылось личное меню /admin и /excel, а все новые заявки будут приходить вам обоим.",
        parse_mode="HTML",
    )

    try:
        await bot_instance.send_message(
            chat_id=new_id,
            text="👑 Руководитель назначил вас администратором салона!\n\nНажмите /admin, чтобы открыть панель управления.",
        )
    except Exception:
        pass


@dp.message(Command("deladmin"))
async def cmd_deladmin(message: Message):
    if not is_owner(message.from_user.id):
        await message.answer("⛔ Удалять администраторов может только главный владелец.")
        return

    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Укажите ID администратора: <code>/deladmin 123456789</code>", parse_mode="HTML")
        return

    target_id = parts[1].strip()
    if target_id == ADMIN_IDS[0]:
        await message.answer("⚠️ Нельзя удалить главного владельца.")
        return
    if target_id not in ADMIN_IDS:
        await message.answer(f"ID <code>{target_id}</code> не найден в списке администраторов.", parse_mode="HTML")
        return

    updated = [aid for aid in ADMIN_IDS if aid != target_id]
    save_admin_ids_to_files(updated)

    try:
        await bot_instance.delete_my_commands(scope=BotCommandScopeChat(chat_id=int(target_id)))
    except Exception:
        pass
    await sync_bot_commands()

    await message.answer(f"❌ Администратор <code>{target_id}</code> удалён и лишён доступа.", parse_mode="HTML")


@dp.callback_query(F.data == "adm:admins")
async def adm_admins_callback(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ только для администратора", show_alert=True)
        return
    await callback.answer()
    await callback.message.edit_text(
        _format_admins_list_text(),
        parse_mode="HTML",
        reply_markup=kb.admin_panel_keyboard(),
    )


async def _format_day_schedule(date_str: str, title: str) -> str:
    rows = await asyncio.to_thread(sheets.get_bookings_for_date, date_str)
    pretty = format_date_ru(date_str)
    if not rows:
        return f"📅 <b>{title} ({pretty})</b>\n\nЗаписей пока нет — все слоты свободны."

    lines = [f"📅 <b>{title} ({pretty})</b>\nВсего записей: <b>{len(rows)}</b>\n"]
    for r in rows:
        svc = html.escape(str(r[1]))
        t = html.escape(str(r[3]))
        client = html.escape(str(r[4]))
        tg = html.escape(str(r[5]))
        lines.append(f"• <b>{t}</b> — {client} ({tg})\n  <i>{svc}</i>")
    return "\n".join(lines)


@dp.callback_query(F.data == "adm:today")
async def adm_today(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ только для администратора", show_alert=True)
        return
    await callback.answer("Загружаю расписание...")
    today_str = datetime.now().strftime("%Y-%m-%d")
    text = await _format_day_schedule(today_str, "Записи на сегодня")
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb.admin_panel_keyboard())


@dp.callback_query(F.data == "adm:tomorrow")
async def adm_tomorrow(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ только для администратора", show_alert=True)
        return
    await callback.answer("Загружаю расписание...")
    from datetime import timedelta
    tmrw_str = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    text = await _format_day_schedule(tmrw_str, "Записи на завтра")
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb.admin_panel_keyboard())


@dp.callback_query(F.data == "adm:stats")
async def adm_stats(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ только для администратора", show_alert=True)
        return
    await callback.answer("Считаю статистику...")
    stats = await asyncio.to_thread(sheets.get_salon_stats)
    text = (
        "📊 <b>Сводка по салону</b>\n\n"
        f"• Записей на сегодня: <b>{stats['today']}</b>\n"
        f"• Записей на завтра: <b>{stats['tomorrow']}</b>\n"
        f"• Всего в расписании: <b>{stats['total']}</b>\n\n"
        f"🌐 Через сайт: <b>{stats['from_site']}</b>\n"
        f"✈️ Через Telegram: <b>{stats['from_bot']}</b>\n\n"
        f"⭐ Самая популярная услуга:\n<i>{html.escape(stats['top_service'])}</i>"
    )
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb.admin_panel_keyboard())


@dp.callback_query(F.data == "adm:excel")
async def adm_excel(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ только для администратора", show_alert=True)
        return
    await callback.answer("Готовлю файл...")
    if not sheets.LOCAL_FILE_PATH.exists():
        await asyncio.to_thread(sheets.sync_from_yandex)
    if sheets.LOCAL_FILE_PATH.exists():
        await callback.message.answer_document(
            FSInputFile(sheets.LOCAL_FILE_PATH),
            caption="📊 Актуальная таблица записей салона"
        )
    else:
        await callback.message.answer("Таблица пока пуста — записей ещё не было.")


# ===================== СТАРТ И МЕНЮ =====================

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    data = await get_user_data_safe(message.from_user.id, state)
    saved_name = data.get("client_name")
    saved_phone = data.get("client_phone")
    await state.clear()

    if saved_name and saved_phone:
        await save_user_data(message.from_user.id, state, client_name=saved_name, client_phone=saved_phone)
        await show_main_menu(message, state, edit=False)
    elif saved_name:
        await save_user_data(message.from_user.id, state, client_name=saved_name)
        await state.set_state(BookingState.entering_phone)
        await message.answer(
            "Пожалуйста, укажите ваш номер телефона (нажмите кнопку ниже или введите вручную):",
            reply_markup=kb.phone_request_keyboard(),
        )
    else:
        await state.set_state(BookingState.entering_name)
        await message.answer(
            "👋 Добро пожаловать в салон массажа «Релакс»!\n\n"
            "Для записи, пожалуйста, введите ваше <b>имя и фамилию</b>:",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )


@dp.message(BookingState.entering_name)
async def process_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("⚠️ Пожалуйста, введите корректное имя (минимум 2 символа).")
        return

    data = await save_user_data(
        message.from_user.id,
        state,
        tg_identifier=get_tg_identifier(message.from_user),
        client_name=name,
    )

    if not data.get("client_phone"):
        await state.set_state(BookingState.entering_phone)
        await message.answer(
            f"Приятно познакомиться, <b>{html.escape(name)}</b>!\n\n"
            "Теперь укажите ваш <b>номер телефона</b> для подтверждения записи "
            "(нажмите кнопку ниже или напишите цифрами):",
            parse_mode="HTML",
            reply_markup=kb.phone_request_keyboard(),
        )
        return

    await state.set_state(None)
    await show_main_menu(message, state, edit=False)


@dp.message(BookingState.entering_phone)
async def process_phone(message: Message, state: FSMContext):
    raw_phone = message.contact.phone_number if message.contact else (message.text or "").strip()
    digits = "".join(filter(str.isdigit, raw_phone))

    if len(digits) < 7:
        await message.answer(
            "⚠️ Пожалуйста, введите корректный номер телефона (или нажмите кнопку «Поделиться номером»)."
        )
        return

    if digits.startswith("8") and len(digits) == 11:
        digits = "7" + digits[1:]
    formatted_phone = f"+{digits}"

    await save_user_data(
        message.from_user.id,
        state,
        tg_identifier=get_tg_identifier(message.from_user),
        client_phone=formatted_phone,
    )
    await state.set_state(None)

    await message.answer("Номер сохранён!", reply_markup=ReplyKeyboardRemove())
    await show_main_menu(message, state, edit=False)


@dp.callback_query(F.data == "back:mainmenu")
async def back_to_main_menu(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await get_user_data_safe(callback.from_user.id, state)
    saved_name = data.get("client_name")
    saved_phone = data.get("client_phone")
    await state.set_state(None)
    await save_user_data(callback.from_user.id, state, client_name=saved_name, client_phone=saved_phone)
    await show_main_menu(callback, state, edit=True)


@dp.callback_query(F.data == "menu:book")
async def menu_book(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await get_user_data_safe(callback.from_user.id, state)
    if not data.get("client_name"):
        await state.set_state(BookingState.entering_name)
        await callback.message.edit_text(
            "Пожалуйста, введите ваше <b>имя и фамилию</b> ответным сообщением:",
            parse_mode="HTML",
        )
        return

    if not data.get("client_phone"):
        await state.set_state(BookingState.entering_phone)
        await callback.message.answer(
            "Пожалуйста, отправьте ваш номер телефона для подтверждения записи:",
            reply_markup=kb.phone_request_keyboard(),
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
    upcoming_slots = []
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
                upcoming_slots.append((date_str, time_str))
            else:
                past_lines.append(line)
        except Exception:
            upcoming_lines.append(line)
            upcoming_slots.append((date_str, time_str))

    parts = ["📋 <b>Ваши записи:</b>\n"]
    if upcoming_lines:
        parts.append("🟢 <b>Предстоящие:</b>\n" + "\n".join(upcoming_lines))
    if past_lines:
        parts.append("\n⚪ <b>Прошедшие:</b>\n" + "\n".join(past_lines[-5:]))

    await callback.message.edit_text(
        "\n".join(parts),
        parse_mode="HTML",
        reply_markup=kb.my_bookings_keyboard(upcoming_slots),
    )


@dp.callback_query(F.data.startswith("cancel_slot:"))
async def handle_cancel_slot(callback: CallbackQuery):
    """Клиент сам отменяет свой предстоящий визит, слот сразу освобождается."""
    payload = callback.data.split(":", 1)[1]
    date_str, time_str = payload.split("|", 1)
    tg_id = get_tg_identifier(callback.from_user)

    await callback.answer("Отменяю запись...")
    removed, removed_service = await asyncio.to_thread(sheets.cancel_booking, tg_id, date_str, time_str)

    if not removed:
        await callback.message.edit_text(
            "⚠️ Эта запись уже была отменена или не найдена.",
            reply_markup=kb.main_menu_keyboard(),
        )
        return

    pretty_date = format_date_ru(date_str)
    await callback.message.edit_text(
        f"❌ <b>Запись отменена</b>\n\n"
        f"• Услуга: {html.escape(removed_service)}\n"
        f"• Дата: {pretty_date} в {time_str}\n\n"
        "Время снова свободно. Будем рады видеть вас в другой день!",
        parse_mode="HTML",
        reply_markup=kb.my_bookings_keyboard(),
    )

    if ADMIN_IDS:
        await notify_all_admins(
            "⚠️ <b>ОТМЕНА ЗАПИСИ КЛИЕНТОМ</b>\n\n"
            f"👤 Клиент: {html.escape(callback.from_user.full_name or '')} ({html.escape(tg_id)})\n"
            f"💆 Услуга: {html.escape(removed_service)}\n"
            f"📅 Дата: {pretty_date} в {time_str}\n\n"
            "Окно автоматически освобождено на сайте и в боте."
        )


@dp.callback_query(F.data.startswith("rem_ok:"))
async def handle_reminder_confirm(callback: CallbackQuery):
    """Клиент подтвердил, что придёт на сеанс по напоминанию."""
    await callback.answer("Спасибо! Ждём вас!")
    await callback.message.edit_text(
        f"{callback.message.html_text}\n\n✅ <b>Визит подтверждён. Ждём вас в студии!</b>",
        parse_mode="HTML",
    )


# ===================== ШАГИ БРОНИРОВАНИЯ =====================

@dp.callback_query(F.data.startswith("svc:"))
async def process_service(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    idx = int(callback.data.split(":")[1])
    service = SERVICES[idx]
    data = await save_user_data(callback.from_user.id, state, service=service)
    await state.set_state(BookingState.choosing_month)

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
    data = await get_user_data_safe(callback.from_user.id, state)
    name = html.escape(data.get("client_name", ""))
    await state.set_state(BookingState.choosing_service)
    await callback.message.edit_text(
        f"👤 <b>Клиент:</b> {name}\n\n"
        "💆 <b>Выберите вид услуги:</b>",
        parse_mode="HTML",
        reply_markup=kb.services_keyboard(),
    )


@dp.callback_query(F.data.startswith("month:"))
async def process_month(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    year_str, month_str = callback.data.split(":")[1].split("-")
    year, month = int(year_str), int(month_str)
    data = await save_user_data(callback.from_user.id, state, year=year, month=month)
    await state.set_state(BookingState.choosing_day)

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
    data = await get_user_data_safe(callback.from_user.id, state)
    await state.set_state(BookingState.choosing_month)
    await callback.message.edit_text(
        f"👤 <b>Клиент:</b> {html.escape(data.get('client_name', ''))}\n"
        f"💆 <b>Услуга:</b> {html.escape(data.get('service', ''))}\n\n"
        "📆 <b>Выберите месяц:</b>",
        parse_mode="HTML",
        reply_markup=kb.months_keyboard(),
    )


@dp.callback_query(F.data.startswith("day:"))
async def process_day(callback: CallbackQuery, state: FSMContext):
    date_str = callback.data.split(":")[1]
    await save_user_data(callback.from_user.id, state, date_str=date_str)
    await callback.answer("Проверяю расписание...")
    await show_time_selection(callback, state, date_str)


@dp.callback_query(F.data == "back:days")
async def back_to_days(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await get_user_data_safe(callback.from_user.id, state)
    year = data.get("year")
    month = data.get("month")
    if not year or not month:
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


@dp.callback_query(F.data.startswith("time:"))
async def process_time(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    time_str = callback.data.split(":", 1)[1]
    data = await get_user_data_safe(callback.from_user.id, state)
    if not data.get("date_str") or not data.get("service"):
        await callback.message.edit_text(
            "Сессия обновилась. Нажмите, чтобы начать запись заново:",
            reply_markup=kb.main_menu_keyboard(),
        )
        return

    data = await save_user_data(callback.from_user.id, state, time_str=time_str)
    await state.set_state(BookingState.confirming)

    pretty_date = format_date_ru(data["date_str"])

    await callback.message.edit_text(
        "📋 <b>Проверьте детали вашей записи:</b>\n\n"
        f"👤 <b>Имя:</b> {html.escape(data.get('client_name', ''))}\n"
        f"📱 <b>Телефон:</b> {html.escape(data.get('client_phone', 'Не указан'))}\n"
        f"💆 <b>Услуга:</b> {html.escape(data['service'])}\n"
        f"📅 <b>Дата:</b> {pretty_date}\n"
        f"⏰ <b>Время:</b> {time_str}\n\n"
        "Всё верно?",
        parse_mode="HTML",
        reply_markup=kb.confirm_keyboard(),
    )


@dp.callback_query(F.data == "back:times")
async def back_to_times(callback: CallbackQuery, state: FSMContext):
    data = await get_user_data_safe(callback.from_user.id, state)
    date_str = data.get("date_str")
    if not date_str:
        await callback.answer()
        await back_to_months(callback, state)
        return

    await callback.answer("Обновляю слоты...")
    await show_time_selection(callback, state, date_str)


@dp.callback_query(F.data == "confirm:yes")
async def confirm_booking(callback: CallbackQuery, state: FSMContext):
    data = await get_user_data_safe(callback.from_user.id, state)
    if not data.get("date_str") or not data.get("time_str") or not data.get("service"):
        await callback.answer("Данные не найдены — начните заново", show_alert=True)
        await show_main_menu(callback, state, edit=True)
        return

    date_str = data["date_str"]
    time_str = data["time_str"]
    service = data["service"]
    client_name = data.get("client_name", callback.from_user.full_name or "Без имени")
    client_phone = data.get("client_phone", "")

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
        excel_client_label = f"{client_name} ({client_phone})" if client_phone else client_name

        await asyncio.to_thread(
            sheets.add_booking,
            service=service,
            date_str=date_str,
            time_str=time_str,
            client_name=excel_client_label,
            tg_username=tg_username,
        )

        # Оповещаем всех администраторов о новой записи в боте
        if ADMIN_IDS:
            phone_line = f"📱 <b>Телефон:</b> {html.escape(client_phone)}\n" if client_phone else ""
            admin_keyboard = build_admin_lead_keyboard(client_phone, tg_username)
            await notify_all_admins(
                "⚡ <b>НОВАЯ ЗАПИСЬ ЧЕРЕЗ TELEGRAM-БОТА!</b>\n\n"
                f"👤 <b>Клиент:</b> {html.escape(client_name)} ({html.escape(tg_username)})\n"
                f"{phone_line}"
                f"💆 <b>Услуга:</b> {html.escape(service)}\n"
                f"📅 <b>Дата:</b> {format_date_ru(date_str)}\n"
                f"⏰ <b>Время:</b> {time_str}\n\n"
                "Запись уже внесена в расписание на Яндекс Диске.",
                reply_markup=admin_keyboard,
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
    await state.update_data(client_name=client_name, client_phone=client_phone)
    pretty_date = format_date_ru(date_str)

    await callback.message.edit_text(
        "✅ <b>Вы успешно записаны!</b>\n\n"
        f"👤 <b>Имя:</b> {html.escape(client_name)}\n"
        f"📱 <b>Телефон:</b> {html.escape(client_phone or 'Не указан')}\n"
        f"💆 <b>Услуга:</b> {html.escape(service)}\n"
        f"📅 <b>Дата:</b> {pretty_date}\n"
        f"⏰ <b>Время:</b> {time_str}\n\n"
        "Запись сохранена в расписании. Ждём вас! 🙌",
        parse_mode="HTML",
        reply_markup=kb.my_bookings_keyboard(),
    )


# ===================== ОБРАБОТКА ЗАЯВОК С САЙТА (АДМИНКА) =====================

@dp.callback_query(F.data.startswith("lead:claim:"))
async def handle_claim_lead(callback: CallbackQuery):
    """Когда администратор нажимает 'Взял в работу'."""
    await callback.answer("Заявка взята в работу!")
    admin_name = html.escape(callback.from_user.full_name or f"@{callback.from_user.username}")
    original_text = callback.message.html_text or ""

    if "ВЗЯТО В РАБОТУ" in original_text:
        return

    new_text = (
        f"{original_text}\n\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"✅ <b>ВЗЯТО В РАБОТУ</b>\n"
        f"Ответственный менеджер: <b>{admin_name}</b>\n"
        f"Время ответа: {datetime.now().strftime('%H:%M:%S')}"
    )

    # Убираем кнопку «Взял в работу», оставляем только кнопки связи
    existing_rows = callback.message.reply_markup.inline_keyboard if callback.message.reply_markup else []
    contact_rows = [row for row in existing_rows if any(btn.url for btn in row)]
    new_markup = InlineKeyboardMarkup(inline_keyboard=contact_rows) if contact_rows else None

    await callback.message.edit_text(
        new_text,
        parse_mode="HTML",
        reply_markup=new_markup
    )


@dp.callback_query(F.data == "ignore")
async def ignore_callback(callback: CallbackQuery):
    await callback.answer()


@dp.callback_query(F.data == "cancel")
async def cancel_booking(callback: CallbackQuery, state: FSMContext):
    await callback.answer("Запись отменена")
    data = await state.get_data()
    saved_name = data.get("client_name")
    saved_phone = data.get("client_phone")
    await state.clear()
    await state.update_data(client_name=saved_name, client_phone=saved_phone)
    await show_main_menu(callback, state, edit=True)


# ===================== ВЕБ-СЕРВЕР ДЛЯ ПРИЕМА ЛИДОВ С САЙТА =====================

async def handle_lead_api(request: web.Request) -> web.Response:
    """Принимает POST-запрос с сайта и моментально отправляет карточку в Telegram админа."""
    # Обработка CORS preflight
    if request.method == "OPTIONS":
        return web.Response(headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        })

    try:
        data = await request.json()
    except Exception:
        return web.Response(text="Invalid JSON", status=400)

    name = data.get("name", "Не указано")
    phone = data.get("phone", "Не указано")
    service = data.get("service", "Не выбрано")
    booking_date = (data.get("booking_date") or "").strip() or datetime.now().strftime("%Y-%m-%d")
    booking_time = (data.get("time") or "").strip() or "10:00"

    # Проверяем, не занято ли выбранное время (если передан конкретный часовой слот)
    try:
        booked_slots = await asyncio.to_thread(sheets.get_booked_slots, booking_date)
        if booking_time in booked_slots:
            return web.json_response(
                {"status": "conflict", "message": "Это время уже занято. Выберите другой слот."},
                status=409,
                headers={"Access-Control-Allow-Origin": "*"},
            )
    except Exception as exc:
        logging.warning(f"Не удалось проверить слоты при записи с сайта: {exc}")

    clean_phone = "".join(filter(str.isdigit, phone))
    clickable_phone = f"+{clean_phone}" if clean_phone else html.escape(phone)
    pretty_date = format_date_ru(booking_date)

    message_text = (
        "🔥 <b>НОВАЯ ЗАЯВКА С САЙТА!</b>\n\n"
        f"👤 <b>Клиент:</b> {html.escape(name)}\n"
        f"📱 <b>Телефон:</b> {clickable_phone}\n"
        f"💆 <b>Услуга:</b> {html.escape(service)}\n"
        f"📅 <b>Дата записи:</b> {pretty_date}\n"
        f"⏰ <b>Время:</b> {html.escape(booking_time)}"
    )

    keyboard = build_admin_lead_keyboard(phone)

    if ADMIN_IDS:
        await notify_all_admins(message_text, reply_markup=keyboard)
        logging.info(f"Лид от {name} отправлен администраторам: {ADMIN_IDS}")

    # Сохраняем заявку с сайта в нашу Excel-таблицу на точную дату и время!
    try:
        await asyncio.to_thread(
            sheets.add_booking,
            service=f"[САЙТ] {service}",
            date_str=booking_date,
            time_str=booking_time,
            client_name=name,
            tg_username=f"тел: {phone}",
        )
    except Exception as e:
        logging.warning(f"Ошибка сохранения лида с сайта в таблицу: {e}")

    return web.json_response(
        {"status": "ok", "message": "Lead received"},
        headers={"Access-Control-Allow-Origin": "*"}
    )


async def handle_slots_api(request: web.Request) -> web.Response:
    """Возвращает занятые и свободные слоты на выбранную дату (YYYY-MM-DD)."""
    if request.method == "OPTIONS":
        return web.Response(headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        })

    date_str = request.query.get("date", "").strip()
    if not date_str:
        date_str = datetime.now().strftime("%Y-%m-%d")

    try:
        booked = await asyncio.to_thread(sheets.get_booked_slots, date_str)
    except Exception as exc:
        logging.warning(f"Ошибка чтения слотов для сайта: {exc}")
        booked = []

    free = [slot for slot in WORK_SLOTS if slot not in booked]
    return web.json_response(
        {"date": date_str, "all": WORK_SLOTS, "booked": booked, "free": free},
        headers={"Access-Control-Allow-Origin": "*"},
    )


def Date_now() -> int:
    import time
    return int(time.time())


async def start_web_server():
    """Запускает фоновый локальный веб-сервер aiohttp на порту 8080."""
    app = web.Application()
    app.router.add_post("/api/lead", handle_lead_api)
    app.router.add_options("/api/lead", handle_lead_api)
    app.router.add_get("/api/slots", handle_slots_api)
    app.router.add_options("/api/slots", handle_slots_api)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", WEB_PORT)
    await site.start()
    logging.info(f"Веб-сервер приема заявок с сайта запущен на порту {WEB_PORT}")


@dp.message(Command("excel"))
async def cmd_excel(message: Message):
    """Отправляет актуальный файл Excel прямо в Telegram (только администратору)."""
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Доступ запрещён. Выгрузка таблицы доступна только администратору.")
        return

    if not sheets.LOCAL_FILE_PATH.exists():
        await asyncio.to_thread(sheets.sync_from_yandex)

    if sheets.LOCAL_FILE_PATH.exists():
        await message.answer_document(
            FSInputFile(sheets.LOCAL_FILE_PATH),
            caption="📊 Актуальная таблица записей салона"
        )
    else:
        await message.answer("Таблица пока пуста — записей ещё не было.")


async def yandex_retry_worker():
    """Фоновая задача: каждые 15 секунд проверяет, нужно ли дослать файл на Яндекс Диск."""
    while True:
        await asyncio.sleep(15)
        if sheets.has_pending_upload():
            ok = await asyncio.to_thread(sheets.retry_pending_upload)
            if ok:
                logging.info("Отложенная выгрузка на Яндекс Диск успешно выполнена!")


REMINDERS_FILE = Path("reminders_sent.json")


def _load_sent_reminders() -> set[str]:
    if REMINDERS_FILE.exists():
        try:
            return set(json.loads(REMINDERS_FILE.read_text(encoding="utf-8")))
        except Exception:
            return set()
    return set()


def _save_sent_reminders(keys: set[str]) -> None:
    try:
        REMINDERS_FILE.write_text(json.dumps(sorted(keys)[-500:]), encoding="utf-8")
    except Exception:
        pass


async def reminder_worker():
    """Анти-неявка: за 1.5–2.5 часа до визита напоминает клиенту в Telegram."""
    while True:
        await asyncio.sleep(60)
        try:
            now = datetime.now()
            rows = await asyncio.to_thread(sheets.get_all_bookings_snapshot)
            sent = _load_sent_reminders()
            changed = False

            for r in rows:
                if len(r) < 6:
                    continue
                service = str(r[1]).strip()
                date_str = str(r[2]).strip()
                time_str = str(r[3]).strip()
                tg_id = str(r[5]).strip()

                try:
                    visit_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
                except Exception:
                    continue

                minutes_left = (visit_dt - now).total_seconds() / 60.0
                # Напоминаем, если до визита осталось от 15 до 130 минут
                if 15 <= minutes_left <= 130:
                    key = f"{date_str}|{time_str}|{tg_id}"
                    if key in sent:
                        continue
                    chat_id = find_chat_id_by_tg_identifier(tg_id)
                    if chat_id and bot_instance:
                        try:
                            await bot_instance.send_message(
                                chat_id=chat_id,
                                text=(
                                    "⏰ <b>Напоминание о записи</b>\n\n"
                                    f"Ждём вас сегодня в <b>{time_str}</b> на сеанс:\n"
                                    f"💆 <i>{html.escape(service)}</i>\n\n"
                                    "📍 Адрес: Невский проспект, 100\n\n"
                                    "Подтвердите, пожалуйста, ваш визит:"
                                ),
                                parse_mode="HTML",
                                reply_markup=kb.reminder_keyboard(date_str, time_str),
                            )
                            sent.add(key)
                            changed = True
                        except Exception as e:
                            logging.warning(f"Не удалось отправить напоминание {tg_id}: {e}")

            if changed:
                _save_sent_reminders(sent)
        except Exception as exc:
            logging.warning(f"Ошибка в reminder_worker: {exc}")


# ===================== ТОЧКА ВХОДА =====================

async def main():
    global bot_instance
    if not BOT_TOKEN:
        raise ValueError("Не задан BOT_TOKEN в файле .env")

    bot_instance = Bot(token=BOT_TOKEN)

    # Настраиваем видимость команд (клиентам — только /start, админам — админка)
    try:
        await sync_bot_commands()
    except Exception as e:
        logging.warning(f"Не удалось обновить меню команд: {e}")

    # 1. Запускаем встроенный веб-сервер для сайта
    try:
        await start_web_server()
    except Exception as e:
        logging.warning(f"Веб-сервер не запустился (возможно, порт занят): {e}")

    # 2. Запускаем фоновую автодоотправку на Яндекс Диск (если файл был заблокирован)
    asyncio.create_task(yandex_retry_worker())

    # 3. Запускаем модуль напоминаний «Анти-неявка»
    asyncio.create_task(reminder_worker())

    logging.info("Бот запущен и готов к работе...")
    await dp.start_polling(bot_instance)


if __name__ == "__main__":
    asyncio.run(main())
