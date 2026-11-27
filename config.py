import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID", "").strip()
CREDENTIALS_FILE = os.getenv("CREDENTIALS_FILE", "credentials.json").strip()

# Доступные виды массажа
SERVICES = [
    "Классический массаж (60 мин)",
    "Расслабляющий массаж (60 мин)",
    "Спортивный массаж (60 мин)",
    "Массаж спины и шеи (60 мин)",
]

# Рабочие слоты: каждый час с 10:00 до 19:00 (салон работает до 20:00)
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
