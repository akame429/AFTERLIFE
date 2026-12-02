import os
import json
import hmac
import hashlib
import sqlite3
import secrets
import logging
from urllib.parse import parse_qsl
from functools import wraps

from flask import Flask, request, jsonify, render_template
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

# ---------------------------------------------------------
# AFTERLIFE — Flask + Telegram Mini App
# ---------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)
log = logging.getLogger("afterlife")

app = Flask(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "AfterllfeBot").lstrip("@")
WEBAPP_URL = os.getenv(
    "WEBAPP_URL",
    "https://afterlife-taag.onrender.com"
).rstrip("/")
OWNER_ID = 9160182053
DB_PATH = os.getenv("DATABASE_PATH", "/tmp/afterlife.db")

bot = telebot.TeleBot(BOT_TOKEN, threaded=False) if BOT_TOKEN else None


# ------------------------- DATABASE ----------------------

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS players(
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                faction TEXT DEFAULT 'UNBOUND',
                level INTEGER DEFAULT 1,
                xp INTEGER DEFAULT 0,
                coins INTEGER DEFAULT 100,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS invites(
                code TEXT PRIMARY KEY,
                uses_left INTEGER DEFAULT 1,
                active INTEGER DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS missions(
                user_id INTEGER,
                mission_key TEXT,
                completed_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, mission_key)
            )
        """)
        c.execute("""
            INSERT OR IGNORE INTO invites(code, uses_left, active)
            VALUES('AFTERLIFE-START', 999999, 1)
        """)


init_db()


# --------------------- TELEGRAM AUTH ---------------------

def verify_init_data(raw):
    if not BOT_TOKEN or not raw:
        return None

    try:
        pairs = dict(parse_qsl(raw, keep_blank_values=True))
        received_hash = pairs.pop("hash", None)

        if not received_hash:
            return None

        # Telegram requires real newline characters between fields.
        check_string = "\n".join(
            f"{key}={value}" for key, value in sorted(pairs.items())
        )

        secret_key = hmac.new(
            b"WebAppData",
            BOT_TOKEN.encode("utf-8"),
            hashlib.sha256
        ).digest()

        calculated = hmac.new(
            secret_key,
            check_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(calculated, received_hash):
            return None

        user = json.loads(pairs.get("user", "{}"))
        if not user.get("id"):
            return None

        return user

    except Exception:
        log.exception("Telegram initData verification failed")
        return None


def telegram_user():
    raw = request.headers.get("X-Telegram-Init-Data", "")
    return verify_init_data(raw)


def player_dict(row):
    return dict(row) if row else None


def get_player(uid):
    with db() as c:
        return c.execute(
            "SELECT * FROM players WHERE user_id=?",
            (uid,)
        ).fetchone()


def ensure_owner(user):
    if int(user["id"]) == OWNER_ID and not get_player(OWNER_ID):
        with db() as c:
            c.execute("""
                INSERT OR IGNORE INTO players
                (user_id, username, first_name, faction, coins)
                VALUES (?, ?, ?, ?, ?)
            """, (
                OWNER_ID,
                user.get("username", ""),
                user.get("first_name", "ADMIN"),
                "VOID",
                9999
            ))


def auth_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = telegram_user()

        if not user:
            return jsonify(
                error="Открой AFTERLIFE через Telegram-бота."
            ), 401

        ensure_owner(user)
        request.tg_user = user
        return fn(*args, **kwargs)

    return wrapped


def response_for(user):
    player = get_player(int(user["id"]))
    return {
        "player": player_dict(player),
        "is_owner": int(user["id"]) == OWNER_ID
    }


# -------------------------- PAGES ------------------------

@app.get("/")
def home():
    return render_template("index.html", bot_username=BOT_USERNAME)


@app.get("/health")
def health():
    return jsonify(
        status="ok",
        app="AFTERLIFE",
        bot_configured=bool(BOT_TOKEN),
        webhook_url=f"{WEBAPP_URL}/telegram/webhook"
    )


# --------------------------- API -------------------------

@app.get("/api/me")
@auth_required
def me():
    data = response_for(request.tg_user)

    if not data["player"]:
        return jsonify(
            error="Нужен код приглашения для входа.",
            joined=False
        ), 403

    return jsonify(data)


@app.post("/api/enter")
@auth_required
def enter():
    user = request.tg_user
    uid = int(user["id"])

    if get_player(uid):
        return jsonify(response_for(user))

    body = request.get_json(silent=True) or {}
    code = str(body.get("invite", "")).strip().upper()

    with db() as c:
        invite = c.execute("""
            SELECT * FROM invites
            WHERE code=? AND active=1 AND uses_left>0
        """, (code,)).fetchone()

        if not invite:
            return jsonify(
                error="Код не найден или больше недействителен."
            ), 400

        c.execute(
            "UPDATE invites SET uses_left=uses_left-1 WHERE code=?",
            (code,)
        )

        c.execute("""
            INSERT INTO players(user_id, username, first_name, faction)
            VALUES(?, ?, ?, 'UNBOUND')
        """, (
            uid,
            user.get("username", ""),
            user.get("first_name", "PLAYER")
        ))

    return jsonify(response_for(user))


@app.post("/api/faction")
@auth_required
def faction():
    uid = int(request.tg_user["id"])

    if not get_player(uid):
        return jsonify(error="Сначала войди по приглашению."), 403

    name = str(
        (request.get_json(silent=True) or {}).get("faction", "")
    ).upper()

    if name not in ("VOID", "REBORN", "ECLIPSE"):
        return jsonify(error="Неизвестная фракция."), 400

    with db() as c:
        c.execute(
            "UPDATE players SET faction=? WHERE user_id=?",
            (name, uid)
        )

    return jsonify(response_for(request.tg_user))


@app.post("/api/mission")
@auth_required
def mission():
    uid = int(request.tg_user["id"])

    if not get_player(uid):
        return jsonify(error="Нет доступа."), 403

    key = str(
        (request.get_json(silent=True) or {}).get("key", "")
    )

    if key not in ("first_step", "choose_faction", "daily_signal"):
        return jsonify(error="Миссия не найдена."), 400

    with db() as c:
        exists = c.execute("""
            SELECT 1 FROM missions
            WHERE user_id=? AND mission_key=?
        """, (uid, key)).fetchone()

        if exists:
            return jsonify(error="Эта миссия уже выполнена."), 400

        c.execute(
            "INSERT INTO missions(user_id, mission_key) VALUES(?, ?)",
            (uid, key)
        )

        c.execute("""
            UPDATE players
            SET xp=xp+100,
                coins=coins+25,
                level=1+(xp+100)/500
            WHERE user_id=?
        """, (uid,))

    return jsonify(response_for(request.tg_user))


@app.get("/api/leaderboard")
@auth_required
def leaderboard():
    with db() as c:
        rows = c.execute("""
            SELECT first_name, username, faction, level, xp
            FROM players
            ORDER BY xp DESC
            LIMIT 50
        """).fetchall()

    return jsonify(players=[dict(row) for row in rows])


@app.get("/api/admin")
@auth_required
def admin():
    if int(request.tg_user["id"]) != OWNER_ID:
        return jsonify(error="Недостаточно прав."), 403

    with db() as c:
        count = c.execute(
            "SELECT COUNT(*) n FROM players"
        ).fetchone()["n"]

        invites = c.execute("""
            SELECT code, uses_left, active
            FROM invites
            ORDER BY created_at DESC
            LIMIT 20
        """).fetchall()

    return jsonify(
        players=count,
        invites=[dict(item) for item in invites]
    )


@app.post("/api/admin/invite")
@auth_required
def create_invite():
    if int(request.tg_user["id"]) != OWNER_ID:
        return jsonify(error="Недостаточно прав."), 403

    body = request.get_json(silent=True) or {}

    code = str(
        body.get("code") or ("AFTER-" + secrets.token_hex(3).upper())
    ).strip().upper()

    try:
        uses = max(1, min(10000, int(body.get("uses", 10))))
    except Exception:
        uses = 10

    if len(code) < 4 or len(code) > 32:
        return jsonify(
            error="Код должен быть длиной 4–32 символа."
        ), 400

    try:
        with db() as c:
            c.execute("""
                INSERT INTO invites(code, uses_left, active)
                VALUES(?, ?, 1)
            """, (code, uses))
    except sqlite3.IntegrityError:
        return jsonify(error="Такой код уже существует."), 409

    return jsonify(code=code, uses=uses)


# --------------------- TELEGRAM BOT ----------------------

if bot:

    @bot.message_handler(commands=["start"])
    def start(message):
        log.info(
            "START command received: chat_id=%s user_id=%s",
            message.chat.id,
            message.from_user.id if message.from_user else "unknown"
        )

        keyboard = InlineKeyboardMarkup()
        keyboard.add(
            InlineKeyboardButton(
                "ОТКРЫТЬ AFTERLIFE ↗",
                web_app=WebAppInfo(url=WEBAPP_URL)
            )
        )

        try:
            bot.send_message(
                message.chat.id,
                "✦ AFTERLIFE SYSTEM ONLINE\n\n"
                "Твоя жизнь. Твои правила.\n"
                "Мир начинается за пределами привычного.",
                reply_markup=keyboard
            )
            log.info("START reply sent to chat_id=%s", message.chat.id)
        except Exception:
            log.exception("Failed to send /start reply")


@app.post("/telegram/webhook")
def telegram_webhook():
    if not bot:
        log.error("Webhook called, but BOT_TOKEN is missing")
        return "Bot not configured", 503

    try:
        raw_update = request.get_data(as_text=True)
        update = telebot.types.Update.de_json(raw_update)

        message = getattr(update, "message", None)
        if message:
            log.info(
                "Telegram update: message chat_id=%s text=%r",
                message.chat.id,
                message.text
            )
        else:
            log.info("Telegram update received: update_id=%s", update.update_id)

        bot.process_new_updates([update])
        return "ok", 200

    except Exception:
        log.exception("Webhook processing failed")
        return "error", 400


# ------------------- WEBHOOK REGISTRATION ----------------

def configure_webhook():
    if not bot:
        log.error("BOT_TOKEN is empty. Telegram bot is disabled.")
        return

    webhook_url = f"{WEBAPP_URL}/telegram/webhook"

    try:
        me = bot.get_me()
        log.info("Telegram bot connected: @%s (id=%s)", me.username, me.id)

        result = bot.set_webhook(url=webhook_url)
        log.info("Webhook registration result: %s", result)

        info = bot.get_webhook_info()
        log.info(
            "Webhook active: url=%s pending=%s last_error=%s",
            info.url,
            info.pending_update_count,
            info.last_error_message
        )

    except Exception:
        log.exception("Could not configure Telegram webhook")


configure_webhook()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5000))
    )
