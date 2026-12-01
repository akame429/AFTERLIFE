# AFTERLIFE — FULL MVP

Полноценная расширенная основа Telegram Mini App: Flask API, Telegram WebApp auth, бот на pyTelegramBotAPI (telebot), SQLite.

## Что уже реализовано
- Telegram WebApp initData: серверная HMAC-проверка подписи.
- Закрытый вход по инвайт-коду; владелец имеет доступ без кода.
- Владелец (OWNER) задан по Telegram ID `9160182053`.
- Профиль игрока, уровни, XP, монеты, глобальный рейтинг.
- Три фракции: VOID / REBORN / ECLIPSE.
- Миссии с проверками условий и выдачей наград.
- Магазин с покупкой предметов и инвентарём.
- Админ API: статистика, список игроков, создание инвайтов.
- Бот /start открывает Mini App кнопкой; поддерживает start-параметр инвайта.
- Адаптивный тёмный интерфейс для Telegram на телефоне.

## ВАЖНО: токен
Токен, ранее отправленный в переписку, нужно отозвать через @BotFather командой `/revoke`. Новый токен не присылай в чат и не добавляй в GitHub.

## Render: переменные окружения
В Render → Web Service → Environment добавь:
- `BOT_TOKEN` — новый токен от BotFather
- `BOT_USERNAME` — username бота без @
- `WEBAPP_URL` — публичный HTTPS URL сервиса Render
- `DATABASE_PATH` — `/var/data/afterlife.db` если подключён Persistent Disk; иначе `afterlife.db`

Если используешь `/var/data/afterlife.db`, подключи Persistent Disk с mount path `/var/data`. Без диска база может пропасть при redeploy/restart.

## Деплой
1. Загрузи содержимое архива в GitHub репозиторий.
2. Создай Render Web Service из репозитория.
3. Runtime: Python; Build: `pip install -r requirements.txt`; Start: `gunicorn app:app`.
4. Добавь переменные окружения.
5. После первого успешного деплоя установи webhook в браузере по адресу:
   `https://api.telegram.org/bot<ТОКЕН>/setWebhook?url=https://<ТВОЙ-ДОМЕН>/telegram/webhook`
   Вставь токен только в адресную строку своего браузера, не присылай URL никому.
6. В @BotFather настрой Menu Button или Web App URL на `WEBAPP_URL`, если хочешь постоянную кнопку меню.

## Инвайты
Владелец уже может войти по Telegram ID. Первый код для тестирования: `AFTERLIFE-START`.
После входа открой Профиль → OWNER CONTROL → создай коды на нужное число использований.
Для приглашения можно отправить человеку deep link вида `https://t.me/<BOT_USERNAME>?start=<КОД>`.

## Ограничения текущего MVP
Это не готовая MMO-платформа: нет realtime-чата, PvP, платежей, модерации и полноценного игрового мира. Это функциональный игровой MVP, который можно дальше расширять.
Бесплатный Render может усыплять сервис. Для стабильной работы и сохранения базы используй подходящий тариф и Persistent Disk.
