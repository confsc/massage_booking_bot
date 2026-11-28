from datetime import datetime
from pathlib import Path
import logging
import threading
import time
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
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

_lock = threading.Lock()
_pending_upload = False

# --------------- СТИЛИ ---------------

def _thin_border():
    side = Side(style="thin", color="C9D6E3")
    return Border(left=side, right=side, top=side, bottom=side)

def _header_style():
    return {
        "font": Font(name="Calibri", size=11, bold=True, color="FFFFFF"),
        "fill": PatternFill(start_color="2E4057", end_color="2E4057", fill_type="solid"),
        "alignment": Alignment(horizontal="center", vertical="center", wrap_text=True),
        "border": _thin_border(),
    }

def _date_group_style(color_hex: str):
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
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    weekday = WEEKDAYS_RU[dt.weekday()]
    return f"  {weekday}, {dt.day} {MONTHS_RU_GEN[dt.month]} {dt.year}"


COL_WIDTHS = [22, 32, 15, 10, 28, 22]


def _apply_style(cell, style: dict):
    for attr, val in style.items():
        setattr(cell, attr, val)


# --------------- ЧТЕНИЕ / ЗАПИСЬ ДАННЫХ ---------------

def _read_all_bookings(file_path: Path = LOCAL_FILE_PATH) -> list[tuple]:
    if not file_path.exists():
        return []

    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active
    rows = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row and row[0] and len([v for v in row if v]) >= 4:
            date_val = str(row[2]).strip() if row[2] else ""
            if "-" in date_val and len(date_val) == 10:
                rows.append(tuple(row))
    return rows


def _rebuild_sheet(all_bookings: list[tuple]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Записи клиентов"
    ws.freeze_panes = "A2"

    for idx, width in enumerate(COL_WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    ws.row_dimensions[1].height = 30
    ws.append(HEADERS)
    header_style = _header_style()
    for col_idx in range(1, len(HEADERS) + 1):
        _apply_style(ws.cell(row=1, column=col_idx), header_style)

    def sort_key(r):
        try:
            date_str = str(r[2]).strip()
            time_str = str(r[3]).strip()
            return datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        except Exception:
            return datetime.min

    sorted_bookings = sorted(all_bookings, key=sort_key)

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

        ws.append([""] * len(HEADERS))
        ws.row_dimensions[row_counter].height = 22
        date_label = _format_date_label(date_key) if "-" in date_key else date_key

        ws.merge_cells(
            start_row=row_counter, start_column=1,
            end_row=row_counter, end_column=2
        )
        ws.cell(row=row_counter, column=1).value = date_label
        group_style = _date_group_style(color)
        for col_idx in range(1, len(HEADERS) + 1):
            _apply_style(ws.cell(row=row_counter, column=col_idx), group_style)

        row_counter += 1

        for record in records:
            ws.row_dimensions[row_counter].height = 20
            display = [
                str(record[0]) if record[0] else "",
                str(record[1]) if record[1] else "",
                str(record[2]) if record[2] else "",
                str(record[3]) if record[3] else "",
                str(record[4]) if record[4] else "",
                str(record[5]) if record[5] else "",
            ]
            ws.append(display)

            style = _row_style_even() if is_even_row else _row_style_odd()
            for col_idx in range(1, len(HEADERS) + 1):
                cell = ws.cell(row=row_counter, column=col_idx)
                _apply_style(cell, style)
                if col_idx in (2, 5):
                    cell.alignment = Alignment(horizontal="left", vertical="center")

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


def _sync_from_yandex_unlocked() -> None:
    """
    Скачивает файл с Яндекс Диска, ТОЛЬКО если нет неотправленных локальных изменений
    и на Диске больше или столько же записей. Иначе — сохраняет локальные данные.
    """
    global _pending_upload
    if not YANDEX_DISK_TOKEN:
        return

    # Если у нас есть локальные записи, ожидающие выгрузки, не затираем их старым файлом с Диска!
    if _pending_upload and LOCAL_FILE_PATH.exists():
        _upload_to_yandex_unlocked()
        if _pending_upload:
            return

    disk_path = f"/{EXCEL_FILE_NAME}"
    temp_path = Path(f"tmp_{EXCEL_FILE_NAME}")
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
                temp_path.write_bytes(file_resp.content)
                remote_rows = _read_all_bookings(temp_path)
                local_rows = _read_all_bookings(LOCAL_FILE_PATH)

                if len(local_rows) > len(remote_rows):
                    # Локально записей больше — не перезаписываем, пробуем дослать на Диск
                    _pending_upload = True
                    temp_path.unlink(missing_ok=True)
                    _upload_to_yandex_unlocked()
                    return

                temp_path.replace(LOCAL_FILE_PATH)
                logging.info("Файл синхронизирован с Яндекс Диска")
    except Exception as exc:
        logging.warning(f"Не удалось скачать с Яндекс Диска: {exc}")
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)


def _upload_to_yandex_unlocked() -> bool:
    """Отправляет файл на Яндекс Диск. Возвращает True при успехе."""
    global _pending_upload
    if not YANDEX_DISK_TOKEN or not LOCAL_FILE_PATH.exists():
        return False

    disk_path = f"/{EXCEL_FILE_NAME}"
    for attempt in range(2):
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
                if upload_resp.status_code in (200, 201, 202):
                    _pending_upload = False
                    logging.info("Файл успешно отправлен на Яндекс Диск")
                    return True
                else:
                    logging.error(f"Ошибка загрузки файла на Яндекс Диск: HTTP {upload_resp.status_code} {upload_resp.text}")
            elif resp.status_code == 423:
                logging.warning(
                    "Яндекс Диск заблокировал файл (423 Locked — возможно, таблица открыта в браузере). "
                    "Запись сохранена локально и отправится автоматически, как только файл освободится."
                )
                if attempt == 0:
                    time.sleep(1.5)
                    continue
            else:
                logging.error(f"Ошибка получения ссылки загрузки на Яндекс Диск: HTTP {resp.status_code} {resp.text}")
        except Exception as exc:
            logging.exception(f"Ошибка при загрузке на Яндекс Диск: {exc}")
        break

    _pending_upload = True
    return False


def has_pending_upload() -> bool:
    return _pending_upload


def sync_from_yandex() -> None:
    """Потокобезопасная синхронизация с Яндекс Диском."""
    with _lock:
        _sync_from_yandex_unlocked()


def retry_pending_upload() -> bool:
    """Вызывается фоновой задачей для доотправки заблокированного ранее файла."""
    with _lock:
        if not _pending_upload:
            return True
        return _upload_to_yandex_unlocked()


# --------------- ОСНОВНЫЕ ФУНКЦИИ ---------------

def get_user_bookings(tg_identifier: str) -> list[tuple]:
    with _lock:
        _sync_from_yandex_unlocked()
        all_bookings = _read_all_bookings()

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
    with _lock:
        _sync_from_yandex_unlocked()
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
) -> bool:
    """Добавляет запись и пытается выгрузить на Яндекс Диск. Возвращает True, если выгружено сразу."""
    with _lock:
        _sync_from_yandex_unlocked()
        all_bookings = _read_all_bookings()

        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        all_bookings.append((created_at, service, date_str, time_str, client_name, tg_username))

        _rebuild_sheet(all_bookings)
        return _upload_to_yandex_unlocked()


def cancel_booking(tg_identifier: str, date_str: str, time_str: str) -> tuple[bool, str]:
    """
    Удаляет запись конкретного пользователя на указанную дату и время.
    Возвращает (успех, название_услуги).
    """
    with _lock:
        _sync_from_yandex_unlocked()
        all_bookings = _read_all_bookings()

        new_bookings = []
        removed_service = ""
        found = False

        for record in all_bookings:
            r_date = str(record[2]).strip() if len(record) > 2 and record[2] else ""
            r_time = str(record[3]).strip() if len(record) > 3 and record[3] else ""
            r_tg = str(record[5]).strip() if len(record) > 5 and record[5] else ""

            if not found and r_tg == tg_identifier and r_date == date_str and r_time == time_str:
                found = True
                removed_service = str(record[1]) if len(record) > 1 and record[1] else ""
                continue
            new_bookings.append(record)

        if not found:
            return False, ""

        _rebuild_sheet(new_bookings)
        _upload_to_yandex_unlocked()
        return True, removed_service


def get_bookings_for_date(date_str: str) -> list[tuple]:
    """Возвращает все записи на конкретную дату, отсортированные по времени."""
    with _lock:
        _sync_from_yandex_unlocked()
        all_bookings = _read_all_bookings()

    day_rows = [
        r for r in all_bookings
        if len(r) >= 4 and str(r[2]).strip() == date_str
    ]
    return sorted(day_rows, key=lambda r: str(r[3]).strip())


def get_all_bookings_snapshot() -> list[tuple]:
    """Возвращает все записи без повторного скачивания (для фоновых проверок)."""
    with _lock:
        return _read_all_bookings()


def get_salon_stats() -> dict:
    """Собирает ключевую статистику для панели руководителя."""
    from datetime import timedelta
    with _lock:
        _sync_from_yandex_unlocked()
        all_bookings = _read_all_bookings()

    today_str = datetime.now().strftime("%Y-%m-%d")
    tomorrow_str = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    today_count = 0
    tomorrow_count = 0
    site_count = 0
    bot_count = 0
    service_counts: dict[str, int] = {}

    for r in all_bookings:
        service = str(r[1]).strip() if len(r) > 1 and r[1] else ""
        r_date = str(r[2]).strip() if len(r) > 2 and r[2] else ""

        if r_date == today_str:
            today_count += 1
        elif r_date == tomorrow_str:
            tomorrow_count += 1

        if service.startswith("[САЙТ]"):
            site_count += 1
            clean_svc = service.replace("[САЙТ]", "").strip()
        else:
            bot_count += 1
            clean_svc = service

        if clean_svc:
            service_counts[clean_svc] = service_counts.get(clean_svc, 0) + 1

    top_service = max(service_counts, key=service_counts.get) if service_counts else "Пока нет данных"

    return {
        "total": len(all_bookings),
        "today": today_count,
        "tomorrow": tomorrow_count,
        "from_site": site_count,
        "from_bot": bot_count,
        "top_service": top_service,
    }
