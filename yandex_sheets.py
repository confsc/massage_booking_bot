from datetime import datetime
from pathlib import Path
import logging
import openpyxl
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side, GradientFill
)
from openpyxl.utils import get_column_letter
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

# --------------- СТИЛИ ---------------

def _header_style():
    """Стиль для строки заголовков."""
    return {
        "font": Font(name="Calibri", size=11, bold=True, color="FFFFFF"),
        "fill": PatternFill(start_color="2E4057", end_color="2E4057", fill_type="solid"),
        "alignment": Alignment(horizontal="center", vertical="center", wrap_text=True),
        "border": _thin_border(),
    }

def _date_group_style(color_hex: str):
    """Стиль для строки-разделителя дня (например, «── 29 ноября 2026 ──»)."""
    return {
        "font": Font(name="Calibri", size=10, bold=True, color="FFFFFF"),
        "fill": PatternFill(start_color=color_hex, end_color=color_hex, fill_type="solid"),
        "alignment": Alignment(horizontal="left", vertical="center"),
        "border": _thin_border(),
    }

def _row_style_even():
    return {
        "font": Font(name="Calibri", size=10, color="1A1A2E"),
        "fill": PatternFill(start_color="EBF4FF", end_color="EBF4FF", fill_type="solid"),
        "alignment": Alignment(horizontal="center", vertical="center"),
        "border": _thin_border(),
    }

def _row_style_odd():
    return {
        "font": Font(name="Calibri", size=10, color="1A1A2E"),
        "fill": PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid"),
        "alignment": Alignment(horizontal="center", vertical="center"),
        "border": _thin_border(),
    }

def _thin_border():
    side = Side(style="thin", color="C9D6E3")
    return Border(left=side, right=side, top=side, bottom=side)

# Цвета для дней недели / групп дат
_GROUP_COLORS = [
    "048A81", "1A936F", "2176AE", "5E60CE",
    "C77DFF", "E05C5C", "F4A261", "2A9D8F",
]

MONTHS_RU_GEN = {
    1: "января", 2: "февраля", 3: "марта", 4: "апреля",
    5: "мая", 6: "июня", 7: "июля", 8: "августа",
    9: "сентября", 10: "октября", 11: "ноября", 12: "декабря",
}

WEEKDAYS_RU = ["Понедельник", "Вторник", "Среда",
               "Четверг", "Пятница", "Суббота", "Воскресенье"]


def _format_date_label(date_str: str) -> str:
    """'2026-11-29' → 'Суббота, 29 ноября 2026'"""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    weekday = WEEKDAYS_RU[dt.weekday()]
    return f"  {weekday}, {dt.day} {MONTHS_RU_GEN[dt.month]} {dt.year}"


COL_WIDTHS = [22, 32, 15, 10, 25, 22]


def _apply_style(cell, style: dict):
    for attr, val in style.items():
        setattr(cell, attr, val)


# --------------- ЧТЕНИЕ / ЗАПИСЬ ДАННЫХ ---------------

def _read_all_bookings() -> list[tuple]:
    """
    Читает все записи из Excel.
    Возвращает список кортежей (created_at, service, date_str, time_str, name, tg).
    """
    if not LOCAL_FILE_PATH.exists():
        return []

    wb = openpyxl.load_workbook(LOCAL_FILE_PATH, data_only=True)
    ws = wb.active
    rows = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        # Пропускаем строки-разделители (они содержат только одно значение в первой колонке)
        if row and row[0] and len([v for v in row if v]) >= 4:
            # Убеждаемся, что это запись, а не разделитель (разделитель — строка с merged cells)
            # Признак реальной записи: date_str (col 3) содержит "-"
            date_val = str(row[2]) if row[2] else ""
            if "-" in date_val and len(date_val) == 10:
                rows.append(tuple(row))
    return rows


def _rebuild_sheet(all_bookings: list[tuple]) -> None:
    """
    Пересоздает лист Excel с нуля: группирует по датам, сортирует по дате+времени,
    разделяет дни цветными заголовками.
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Записи клиентов"
    ws.freeze_panes = "A2"  # Закрепляем шапку

    # Устанавливаем ширину колонок
    for idx, width in enumerate(COL_WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    # Высота строки заголовка
    ws.row_dimensions[1].height = 30

    # --- Заголовок ---
    ws.append(HEADERS)
    header_style = _header_style()
    for col_idx in range(1, len(HEADERS) + 1):
        _apply_style(ws.cell(row=1, column=col_idx), header_style)

    # --- Сортировка: по дате записи, затем по времени ---
    def sort_key(r):
        try:
            date_str = str(r[2]).strip()
            time_str = str(r[3]).strip()
            return datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        except Exception:
            return datetime.min

    sorted_bookings = sorted(all_bookings, key=sort_key)

    # --- Группируем по дате ---
    groups: dict[str, list[tuple]] = {}
    for record in sorted_bookings:
        date_key = str(record[2]).strip() if record[2] else "Нет даты"
        groups.setdefault(date_key, []).append(record)

    row_counter = 2
    color_idx = 0
    is_even_row = True

    for date_key in sorted(groups.keys()):
        records = groups[date_key]
        color = _GROUP_COLORS[color_idx % len(_GROUP_COLORS)]
        color_idx += 1

        # --- Строка-разделитель дня ---
        ws.append([""] * len(HEADERS))
        ws.row_dimensions[row_counter].height = 22
        date_label = _format_date_label(date_key) if "-" in date_key else date_key

        # Объединяем первые 2 ячейки для метки дня, остальные тоже красим
        ws.merge_cells(
            start_row=row_counter, start_column=1,
            end_row=row_counter, end_column=2
        )
        ws.cell(row=row_counter, column=1).value = date_label
        group_style = _date_group_style(color)
        for col_idx in range(1, len(HEADERS) + 1):
            _apply_style(ws.cell(row=row_counter, column=col_idx), group_style)

        row_counter += 1

        # --- Записи этого дня ---
        for record in records:
            ws.row_dimensions[row_counter].height = 20
            # Выводим: время | услуга | дата | время | имя | tg
            display = [
                str(record[0]) if record[0] else "",  # Дата создания
                str(record[1]) if record[1] else "",  # Услуга
                str(record[2]) if record[2] else "",  # Дата записи
                str(record[3]) if record[3] else "",  # Время
                str(record[4]) if record[4] else "",  # Имя
                str(record[5]) if record[5] else "",  # Telegram
            ]
            ws.append(display)

            style = _row_style_even() if is_even_row else _row_style_odd()
            # Выравнивание: услуга и имя — влево, остальные — по центру
            for col_idx in range(1, len(HEADERS) + 1):
                cell = ws.cell(row=row_counter, column=col_idx)
                _apply_style(cell, style)
                if col_idx in (2, 5):  # Услуга, Имя
                    cell.alignment = Alignment(
                        horizontal="left", vertical="center"
                    )

            is_even_row = not is_even_row
            row_counter += 1

    wb.save(LOCAL_FILE_PATH)
    logging.info(f"Таблица пересоздана, всего записей: {len(all_bookings)}")


# --------------- ЯНДЕКС ДИСК ---------------

def _yandex_headers() -> dict:
    return {
        "Authorization": f"OAuth {YANDEX_DISK_TOKEN}",
        "Accept": "application/json",
    }


def sync_from_yandex() -> None:
    """Скачивает актуальную версию файла с Яндекс Диска."""
    if not YANDEX_DISK_TOKEN:
        return

    disk_path = f"/{EXCEL_FILE_NAME}"
    try:
        resp = requests.get(
            "https://cloud-api.yandex.net/v1/disk/resources/download",
            params={"path": disk_path},
            headers=_yandex_headers(),
            timeout=10,
        )
        if resp.status_code == 200:
            download_url = resp.json().get("href")
            file_resp = requests.get(download_url, timeout=15)
            if file_resp.status_code == 200:
                with open(LOCAL_FILE_PATH, "wb") as f:
                    f.write(file_resp.content)
                logging.info("Файл синхронизирован с Яндекс Диска")
                return
    except Exception as exc:
        logging.warning(f"Не удалось скачать с Яндекс Диска: {exc}")


def upload_to_yandex() -> None:
    """Отправляет обновленный файл на Яндекс Диск."""
    if not YANDEX_DISK_TOKEN or not LOCAL_FILE_PATH.exists():
        return

    disk_path = f"/{EXCEL_FILE_NAME}"
    try:
        resp = requests.get(
            "https://cloud-api.yandex.net/v1/disk/resources/upload",
            params={"path": disk_path, "overwrite": "true"},
            headers=_yandex_headers(),
            timeout=10,
        )
        if resp.status_code == 200:
            upload_url = resp.json().get("href")
            with open(LOCAL_FILE_PATH, "rb") as f:
                upload_resp = requests.put(upload_url, data=f, timeout=20)
            if upload_resp.status_code in (200, 201):
                logging.info("Файл отправлен на Яндекс Диск")
    except Exception as exc:
        logging.exception(f"Ошибка при загрузке на Яндекс Диск: {exc}")


# --------------- ОСНОВНЫЕ ФУНКЦИИ ---------------

def get_user_bookings(tg_identifier: str) -> list[tuple]:
    """
    Возвращает все будущие и прошедшие записи конкретного пользователя.
    tg_identifier — строка вида '@username' или 'id:123456'
    Результат отсортирован по дате и времени (ближайшие вверху).
    """
    sync_from_yandex()
    all_bookings = _read_all_bookings()
    now = datetime.now()

    user_records = []
    for record in all_bookings:
        if len(record) < 6:
            continue
        tg_col = str(record[5]).strip() if record[5] else ""
        if tg_col == tg_identifier:
            user_records.append(record)

    def sort_key(r):
        try:
            return datetime.strptime(f"{r[2]} {r[3]}", "%Y-%m-%d %H:%M")
        except Exception:
            return datetime.min

    return sorted(user_records, key=sort_key)


def get_booked_slots(date_str: str) -> list[str]:
    """Возвращает список занятых слотов на указанную дату."""
    sync_from_yandex()
    all_bookings = _read_all_bookings()

    booked = set()
    for record in all_bookings:
        if len(record) >= 4:
            row_date = str(record[2]).strip() if record[2] else ""
            row_time = str(record[3]).strip() if record[3] else ""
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
    """
    Добавляет новую запись, пересортировывает всю таблицу
    и загружает обновленный файл на Яндекс Диск.
    """
    sync_from_yandex()

    # Читаем все существующие записи
    all_bookings = _read_all_bookings()

    # Добавляем новую
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    all_bookings.append((created_at, service, date_str, time_str, client_name, tg_username))

    # Пересоздаем файл с нуля в правильном порядке
    _rebuild_sheet(all_bookings)

    # Загружаем на Яндекс Диск
    upload_to_yandex()
