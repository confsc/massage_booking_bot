import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

# Токен Яндекс Диска
YANDEX_DISK_TOKEN = os.getenv("YANDEX_DISK_TOKEN", "").strip()

# Имя файла на Яндекс Диске и локально
EXCEL_FILE_NAME = os.getenv("EXCEL_FILE_NAME", "Записи_салона.xlsx").strip()

# ID чата администратора (куда приходят заявки с сайта)
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "").strip()

# Порт локального веб-сервера для приема заявок с сайта
WEB_PORT = int(os.getenv("WEB_PORT", "8080"))

# Доступные виды массажа
SERVICES = [
    "Классический массаж (60 мин)",
    "Расслабляющий массаж (60 мин)",
    "Спортивный массаж (60 мин)",
    "Массаж спины и шеи (60 мин)",
]

# Рабочие слоты: каждый час с 10:00 до 19:00
WORK_SLOTS = [f"{hour:02d}:00" for hour in range(10, 20)]

MONTHS_RU = {
    1: "Январь",
    2: "Февраль",
    3: "Март",
    4: "Апрель",
    5: "Май",
    6: "Июнь",
    7: "Июль",
    8: "Август",
    9: "Сентябрь",
    10: "Октябрь",
    11: "Ноябрь",
    12: "Декабрь",
}
