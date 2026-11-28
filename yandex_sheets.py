from datetime import datetime
from pathlib import Path
import logging
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
import requests

from config import EXCEL_FILE_NAME, YANDEX_DISK_TOKEN

HEADERS = [
    "Дата создания",
    "Услуга",
    "Дата записи",
    "Время",
    "Имя клиента",
    "Telegram",
]

LOCAL_FILE_PATH = Path(EXCEL_FILE_NAME)


def _ensure_local_file_exists() -> None:
    """Создает локальный файл Excel с красивой шапкой, если его еще нет."""
    if LOCAL_FILE_PATH.exists():
        return

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Записи клиентов"

    # Стили для шапки
    header_fill = PatternFill(start_color="4F81BD", end_color="4F81BD", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    align_center = Alignment(horizontal="center", vertical="center")

    ws.append(HEADERS)
    for col_idx in range(1, len(HEADERS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = align_center

    # Ширина колонок
    col_widths = [20, 30, 15, 12, 25, 20]
    for idx, width in enumerate(col_widths, start=1):
        col_letter = openpyxl.utils.get_column_letter(idx)
        ws.column_dimensions[col_letter].width = width

    wb.save(LOCAL_FILE_PATH)
    logging.info(f"Создан новый файл Excel: {LOCAL_FILE_PATH.resolve()}")


def sync_from_yandex() -> None:
    """Скачивает последнюю версию файла с Яндекс Диска, если он там есть."""
    if not YANDEX_DISK_TOKEN:
        _ensure_local_file_exists()
        return

    headers = {"Authorization": f"OAuth {YANDEX_DISK_TOKEN}"}
    disk_path = f"/{EXCEL_FILE_NAME}"

    try:
        # Запрашиваем ссылку на скачивание
        resp = requests.get(
            "https://cloud-api.yandex.net/v1/disk/resources/download",
            params={"path": disk_path},
            headers=headers,
            timeout=10,
        )
        if resp.status_code == 200:
            download_url = resp.json().get("href")
            file_resp = requests.get(download_url, timeout=15)
            if file_resp.status_code == 200:
                with open(LOCAL_FILE_PATH, "wb") as f:
                    f.write(file_resp.content)
                logging.info(f"Успешно синхронизирован файл с Яндекс Диска: {disk_path}")
                return
    except Exception as exc:
        logging.warning(f"Не удалось скачать с Яндекс Диска (используем локальный): {exc}")

    _ensure_local_file_exists()


def upload_to_yandex() -> None:
    """Загружает локальный файл Excel на Яндекс Диск (заменяя старую версию)."""
    if not YANDEX_DISK_TOKEN or not LOCAL_FILE_PATH.exists():
        return

    headers = {"Authorization": f"OAuth {YANDEX_DISK_TOKEN}"}
    disk_path = f"/{EXCEL_FILE_NAME}"

    try:
        # Запрашиваем URL для загрузки (с перезаписью)
        resp = requests.get(
            "https://cloud-api.yandex.net/v1/disk/resources/upload",
            params={"path": disk_path, "overwrite": "true"},
            headers=headers,
            timeout=10,
        )
        if resp.status_code == 200:
            upload_url = resp.json().get("href")
            with open(LOCAL_FILE_PATH, "rb") as f:
                upload_resp = requests.put(upload_url, data=f, timeout=20)
            if upload_resp.status_code in (200, 201):
                logging.info(f"Файл успешно сохранен на Яндекс Диск: {disk_path}")
            else:
                logging.error(f"Ошибка загрузки на Яндекс Диск: {upload_resp.status_code}")
        else:
            logging.error(f"Не удалось получить ссылку на загрузку Яндекс Диска: {resp.text}")
    except Exception as exc:
        logging.exception(f"Исключение при выгрузке на Яндекс Диск: {exc}")


def get_booked_slots(date_str: str) -> list[str]:
    """Возвращает список занятых слотов на указанную дату (YYYY-MM-DD)."""
    sync_from_yandex()

    if not LOCAL_FILE_PATH.exists():
        return []

    wb = openpyxl.load_workbook(LOCAL_FILE_PATH, data_only=True)
    ws = wb.active

    booked = set()
    # Пропускаем строку 1 (заголовки)
    for row in ws.iter_rows(min_row=2, values_only=True):
        if len(row) >= 4:
            row_date = str(row[2]).strip() if row[2] else ""
            row_time = str(row[3]).strip() if row[3] else ""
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
    """Добавляет запись в Excel-таблицу и моментально отправляет обновленный файл на Яндекс Диск."""
    sync_from_yandex()

    wb = openpyxl.load_workbook(LOCAL_FILE_PATH)
    ws = wb.active

    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    new_row = [created_at, service, date_str, time_str, client_name, tg_username]
    ws.append(new_row)

    # Выравниваем добавленные ячейки
    last_row = ws.max_row
    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")

    for col_idx in range(1, len(new_row) + 1):
        cell = ws.cell(row=last_row, column=col_idx)
        cell.alignment = align_center if col_idx in (1, 3, 4) else align_left

    wb.save(LOCAL_FILE_PATH)

    # Синхронизируем на Яндекс Диск
    upload_to_yandex()
