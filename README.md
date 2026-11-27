# Telegram-бот для записи в массажный салон (с Google Таблицей)

Учебный проект автоматизации на **Python + aiogram 3 + Google Sheets API**.

## Что умеет бот
1. Предлагает выбрать **вид массажа** (из списка в `config.py`).
2. Предлагает выбрать **месяц** (текущий и 2 следующих).
3. Рисует **календарь дней** (прошедшие дни автоматически заблокированы).
4. Проверяет выбранную дату в **Google Таблице**, показывает списком **уже занятое время** и выводит кнопки **только со свободными слотами**.
5. Перед сохранением делает повторную проверку слота (чтобы два клиента не записались на одно и то же время).
6. Сохраняет запись в Google Таблицу.

---

## Пошаговая инструкция по запуску

### Шаг 1. Подготовьте окружение Python
Откройте терминал в папке `massage_booking_bot` и выполните:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Шаг 2. Получите токен бота в Telegram
1. Напишите [@BotFather](https://t.me/BotFather) команду `/newbot`.
2. Укажите имя и юзернейм бота (должен заканчиваться на `bot`).
3. Скопируйте полученный **HTTP API Token**.

### Шаг 3. Настройте Google Таблицу и сервисный аккаунт
1. Создайте Google Таблицу (можно на аккаунте руководителя).
2. Скопируйте **ID таблицы** из ссылки в браузере:
   `https://docs.google.com/spreadsheets/d/`**`ВОТ_ЭТОТ_ID`**`/edit`
3. Зайдите в [Google Cloud Console](https://console.cloud.google.com/):
   - Создайте проект.
   - В разделе **APIs & Services → Library** включите **Google Sheets API** и **Google Drive API**.
   - В разделе **APIs & Services → Credentials** нажмите **Create Credentials → Service Account**.
   - Откройте созданный аккаунт → вкладка **Keys → Add Key → Create new key → JSON**.
   - Переименуйте скачанный файл в `credentials.json` и положите его в папку `massage_booking_bot`.
4. Откройте `credentials.json`, найдите поле `"client_email"` и дайте этому email права **Редактора (Editor)** в вашей Google Таблице через кнопку **Поделиться (Share)**.

### Шаг 4. Создайте файл `.env`
Скопируйте `.env.example`, переименуйте в `.env` и заполните своими данными:

```env
BOT_TOKEN=123456789:ABCdef...
SPREADSHEET_ID=1BxiMVs0XRA5...
CREDENTIALS_FILE=credentials.json
```

### Шаг 5. Запустите бота
```powershell
python bot.py
```

Откройте вашего бота в Telegram и отправьте команду `/start`.
При первой записи бот сам создаст шапку колонок в первой строке Google Таблицы.
