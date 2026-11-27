from datetime import datetime
from pathlib import Path
import gspread

from config import CREDENTIALS_FILE, SPREADSHEET_ID

HEADERS = [
    "Дата создания",
    "Услуга",
    "Дата записи",
    "Время",
    "Имя клиента",
    "Telegram",
]

_worksheet = None


def _get_worksheet():
    """Подключается к Google Таблице и возвращает первый лист (с кешированием)."""
    global _worksheet
    if _worksheet is not None:
        return _worksheet

    if not SPREADSHEET_ID:
        raise ValueError("Не задан SPREADSHEET_ID в файле .env")

    cred_path = Path(CREDENTIALS_FILE)
    if not cred_path.exists():
        raise FileNotFoundError(
            f"Файл ключа '{CREDENTIALS_FILE}' не найден. "
            "Положите credentials.json в папку с ботом."
        )

    client = gspread.service_account(filename=str(cred_path))
    spreadsheet = client.open_by_key(SPREADSHEET_ID)
    worksheet = spreadsheet.sheet1

    # Если таблица пустая, автоматически добавляем шапку
    if not worksheet.row_values(1):
        worksheet.append_row(HEADERS)

    _worksheet = worksheet
    return _worksheet


def get_booked_slots(date_str: str) -> list[str]:
    """
    Возвращает отсортированный список уже занятых слотов (например, ['10:00', '14:00'])
    на указанную дату в формате YYYY-MM-DD.
    """
    worksheet = _get_worksheet()
    rows = worksheet.get_all_values()

    booked = set()
    # Пропускаем первую строку (заголовки)
    for row in rows[1:]:
        if len(row) >= 4:
            row_date = row[2].strip()
            row_time = row[3].strip()
            if row_date == date_str and row_time:
                booked.add(row_time)

    return sorted(booked)


def add_booking(
    service: str,
    date_str: str,
    time_str: str,
    client_name: str,
    tg_username: str,
) -> None:
    """Добавляет новую запись о клиенте в Google Таблицу."""
    worksheet = _get_worksheet()
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row = [created_at, service, date_str, time_str, client_name, tg_username]
    worksheet.append_row(row)
