import os
import json
import hmac
import hashlib
import time
import secrets
import sqlite3
import logging
from pathlib import Path
from contextlib import contextmanager
from urllib.parse import parse_qsl, quote
from functools import wraps

from flask import Flask, request, jsonify, render_template
import telebot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("afterlife")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "AfterllfeBot").lstrip("@")
WEBAPP_URL = os.getenv(
    "WEBAPP_URL", "https://afterlife-taag.onrender.com"
).rstrip("/")
DATABASE = os.getenv("DATABASE_PATH", "/tmp/afterlife.db")

OWNER_ID = 9160182053
OWNER_USERNAME = "rip_TOBl"

Path(DATABASE).parent.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
bot = telebot.TeleBot(BOT_TOKEN) if BOT_TOKEN else None


# DATABASE

@contextmanager
def db():
    con = sqlite3.connect(DATABASE, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS players(
            id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            name TEXT DEFAULT '',
            level INTEGER DEFAULT 1,
            xp INTEGER DEFAULT 0,
            coins INTEGER DEFAULT 250,
            faction TEXT DEFAULT '',
            bio TEXT DEFAULT 'Новая душа в AFTERLIFE',
            created INTEGER NOT NULL,
            last_seen INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS invites(
            code TEXT PRIMARY KEY,
            uses_left INTEGER DEFAULT 1,
            created_by INTEGER,
            created INTEGER NOT NULL,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS redemptions(
            player_id INTEGER,
            code TEXT,
            redeemed INTEGER NOT NULL,
            PRIMARY KEY(player_id, code)
        );

        CREATE TABLE IF NOT EXISTS completed(
            player_id INTEGER,
            mission_id TEXT,
            completed INTEGER NOT NULL,
            PRIMARY KEY(player_id, mission_id)
        );

        CREATE TABLE IF NOT EXISTS inventory(
            player_id INTEGER,
            item_id TEXT,
            bought INTEGER NOT NULL,
            PRIMARY KEY(player_id, item_id)
        );
        """)

        now = int(time.time())

        con.execute("""
            INSERT OR IGNORE INTO players
            (id, username, name, level, xp, coins, faction,
             bio, created, last_seen)
            VALUES (?, ?, ?, 1, 0, 2500, 'VOID', ?, ?, ?)
        """, (
            OWNER_ID,
            OWNER_USERNAME,
            "AKAME",
            "Создатель AFTERLIFE.",
            now,
            now
        ))

        con.execute("""
            INSERT OR IGNORE INTO invites
            (code, uses_left, created_by, created, active)
            VALUES (?, 9999, ?, ?, 1)
        """, ("AFTERLIFE-START", OWNER_ID, now))


init_db()


# TELEGRAM AUTHENTICATION

def verify_init_data(raw):
    if not BOT_TOKEN or not raw:
        return None

    try:
        data = dict(parse_qsl(raw, keep_blank_values=True))
        received_hash = data.pop("hash", "")

        if not received_hash:
            return None

        auth_date = int(data.get("auth_date", "0"))

        if auth_date <= 0 or abs(time.time() - auth_date) > 86400:
            return None

        check_string = "\n".join(
            f"{key}={value}"
            for key, value in sorted(data.items())
        )

        # Correct Telegram WebApp HMAC:
        # key = bot token, message = "WebAppData"
        secret_key = hmac.new(
            BOT_TOKEN.encode(),
            b"WebAppData",
            hashlib.sha256
        ).digest()

        calculated_hash = hmac.new(
            secret_key,
            check_string.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(calculated_hash, received_hash):
            return None

        user = json.loads(data.get("user", "{}"))

        if not user.get("id"):
            return None

        return user

    except Exception:
        log.exception("Telegram authentication error")
        return None


def current_user():
    raw = request.headers.get("X-Telegram-Init-Data", "")
    user = verify_init_data(raw)

    if not user and os.getenv("ALLOW_DEV_USER") == "1":
        user = {
            "id": OWNER_ID,
            "first_name": "AKAME",
            "username": OWNER_USERNAME
        }

    return user


def auth_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = current_user()

        if not user:
            return jsonify(
                ok=False,
                error="Открой AFTERLIFE через Telegram"
            ), 401

        request.tg_user = user
        return fn(*args, **kwargs)

    return wrapped


def is_owner(user=None):
    user = user or getattr(request, "tg_user", None)
    return bool(user and int(user.get("id", 0)) == OWNER_ID)


# PLAYER DATA

def player_row(uid):
    with db() as con:
        return con.execute(
            "SELECT * FROM players WHERE id=?",
            (uid,)
        ).fetchone()


def ensure_player(user):
    uid = int(user["id"])
    now = int(time.time())

    with db() as con:
        row = con.execute(
            "SELECT id FROM players WHERE id=?",
            (uid,)
        ).fetchone()

        if not row:
            return False

        con.execute("""
            UPDATE players
            SET username=?, name=?, last_seen=?
            WHERE id=?
        """, (
            user.get("username", ""),
            user.get("first_name", "Player"),
            now,
            uid
        ))

    return True


def player_data(uid):
    with db() as con:
        p = con.execute(
            "SELECT * FROM players WHERE id=?",
            (uid,)
        ).fetchone()

        if not p:
            return None

        done = [
            r["mission_id"]
            for r in con.execute(
                "SELECT mission_id FROM completed WHERE player_id=?",
                (uid,)
            )
        ]

        items = [
            r["item_id"]
            for r in con.execute(
                "SELECT item_id FROM inventory WHERE player_id=?",
                (uid,)
            )
        ]

        rank = con.execute("""
            SELECT COUNT(*)+1 AS n
            FROM players
            WHERE level>? OR (level=? AND xp>?)
        """, (
            p["level"],
            p["level"],
            p["xp"]
        )).fetchone()["n"]

        result = dict(p)
        result.update(
            user_id=uid,
            first_name=p["name"],
            completed=done,
            inventory=items,
            rank=rank,
            is_admin=(uid == OWNER_ID)
        )

        return result


def response_player(uid):
    return jsonify(
        ok=True,
        player=player_data(uid),
        is_owner=(uid == OWNER_ID)
    )


# PAGES

@app.get("/")
def home():
    return render_template("index.html")


@app.get("/health")
def health():
    return jsonify(
        status="ok",
        app="AFTERLIFE",
        bot_configured=bool(BOT_TOKEN)
    )


# ENTER

@app.post("/api/enter")
def enter():
    user = current_user()

    if not user:
        return jsonify(error="Telegram authentication failed"), 401

    uid = int(user["id"])

    if player_row(uid):
        ensure_player(user)
        return response_player(uid)

    data = request.get_json(silent=True) or {}
    code = str(data.get("invite", "")).strip().upper()

    if not code:
        return jsonify(error="Нужен код приглашения"), 403

    now = int(time.time())

    try:
        with db() as con:
            inv = con.execute("""
                SELECT * FROM invites
                WHERE code=? AND active=1 AND uses_left>0
            """, (code,)).fetchone()

            if not inv:
                return jsonify(
                    error="Недействительный код приглашения"
                ), 403

            con.execute("""
                INSERT INTO players
                (id, username, name, created, last_seen)
                VALUES (?, ?, ?, ?, ?)
            """, (
                uid,
                user.get("username", ""),
                user.get("first_name", "Player"),
                now,
                now
            ))

            con.execute("""
                UPDATE invites
                SET uses_left=uses_left-1
                WHERE code=? AND uses_left>0
            """, (code,))

            con.execute(
                "INSERT INTO redemptions VALUES(?,?,?)",
                (uid, code, now)
            )

    except sqlite3.IntegrityError:
        if not player_row(uid):
            return jsonify(error="Не удалось создать профиль"), 500

    return response_player(uid)


@app.get("/api/me")
@auth_required
def me():
    uid = int(request.tg_user["id"])

    if not ensure_player(request.tg_user):
        return jsonify(error="Нужен код приглашения"), 403

    return response_player(uid)


# MISSIONS

MISSIONS = {
    "first_signal": ("Первый сигнал", 50, 25),
    "dark_path": ("Тёмный путь", 100, 50),
    "awakening": ("Пробуждение", 150, 75)
}


def grant_xp(con, uid, xp):
    con.execute(
        "UPDATE players SET xp=xp+? WHERE id=?",
        (xp, uid)
    )

    p = con.execute(
        "SELECT level,xp FROM players WHERE id=?",
        (uid,)
    ).fetchone()

    if not p:
        return

    level = p["level"]
    points = p["xp"]

    while points >= level * 100:
        points -= level * 100
        level += 1

    con.execute(
        "UPDATE players SET level=?,xp=? WHERE id=?",
        (level, points, uid)
    )


@app.post("/api/mission")
@auth_required
def mission():
    uid = int(request.tg_user["id"])
    data = request.get_json(silent=True) or {}
    mid = data.get("key") or data.get("id")

    if mid not in MISSIONS:
        return jsonify(error="Миссия не найдена"), 404

    with db() as con:
        if con.execute("""
            SELECT 1 FROM completed
            WHERE player_id=? AND mission_id=?
        """, (uid, mid)).fetchone():
            return jsonify(error="Уже выполнено"), 409

        if not con.execute(
            "SELECT 1 FROM players WHERE id=?",
            (uid,)
        ).fetchone():
            return jsonify(error="Нет профиля"), 403

        name, coins, xp = MISSIONS[mid]
        now = int(time.time())

        con.execute(
            "INSERT INTO completed VALUES(?,?,?)",
            (uid, mid, now)
        )

        con.execute(
            "UPDATE players SET coins=coins+? WHERE id=?",
            (coins, uid)
        )

        grant_xp(con, uid, xp)

    return jsonify(ok=True, player=player_data(uid))


# FACTIONS

@app.post("/api/faction")
@auth_required
def faction():
    uid = int(request.tg_user["id"])
    data = request.get_json(silent=True) or {}
    name = data.get("faction") or data.get("name")

    if name not in ("VOID", "REBORN", "ECLIPSE"):
        return jsonify(error="Фракция не найдена"), 400

    if not player_row(uid):
        return jsonify(error="Сначала введи приглашение"), 403

    with db() as con:
        con.execute(
            "UPDATE players SET faction=? WHERE id=?",
            (name, uid)
        )

    return jsonify(ok=True, player=player_data(uid))


# SHOP

SHOP = {
    "neon_frame": {
        "name": "NEON FRAME",
        "desc": "Неоновая рамка профиля",
        "price": 180,
        "icon": "▣"
    },
    "void_badge": {
        "name": "VOID BADGE",
        "desc": "Знак принадлежности к VOID",
        "price": 250,
        "icon": "◈"
    },
    "xp_boost": {
        "name": "XP CORE",
        "desc": "Редкий артефакт коллекции",
        "price": 320,
        "icon": "✧"
    },
    "red_title": {
        "name": "RED PROTOCOL",
        "desc": "Титул для профиля",
        "price": 500,
        "icon": "⟁"
    }
}


@app.get("/api/shop")
@auth_required
def shop():
    uid = int(request.tg_user["id"])

    if not player_row(uid):
        return jsonify(error="Нет профиля"), 403

    inventory = (player_data(uid) or {}).get("inventory", [])

    return jsonify(items=[
        dict(id=key, **value, owned=key in inventory)
        for key, value in SHOP.items()
    ])


@app.post("/api/buy")
@auth_required
def buy():
    uid = int(request.tg_user["id"])
    data = request.get_json(silent=True) or {}
    item = data.get("id")

    if item not in SHOP:
        return jsonify(error="Предмет не найден"), 404

    with db() as con:
        if con.execute("""
            SELECT 1 FROM inventory
            WHERE player_id=? AND item_id=?
        """, (uid, item)).fetchone():
            return jsonify(error="Уже куплено"), 409

        p = con.execute(
            "SELECT coins FROM players WHERE id=?",
            (uid,)
        ).fetchone()

        if not p:
            return jsonify(error="Нет профиля"), 403

        price = SHOP[item]["price"]

        if p["coins"] < price:
            return jsonify(error="Недостаточно монет"), 400

        con.execute(
            "UPDATE players SET coins=coins-? WHERE id=?",
            (price, uid)
        )

        con.execute(
            "INSERT INTO inventory VALUES(?,?,?)",
            (uid, item, int(time.time()))
        )

    return jsonify(ok=True, player=player_data(uid))


# LEADERBOARD

@app.get("/api/leaderboard")
@auth_required
def leaderboard():
    with db() as con:
        rows = con.execute("""
            SELECT id,name,username,level,xp,faction
            FROM players
            ORDER BY level DESC,xp DESC
            LIMIT 30
        """).fetchall()

    players = []

    for row in rows:
        p = dict(row)
        p["first_name"] = p["name"]
        players.append(p)

    return jsonify(players=players)


# ADMIN

@app.get("/api/admin")
@auth_required
def admin():
    if not is_owner():
        return jsonify(error="Доступ запрещён"), 403

    with db() as con:
        total = con.execute(
            "SELECT COUNT(*) AS n FROM players"
        ).fetchone()["n"]

        invites = [
            dict(row)
            for row in con.execute("""
                SELECT * FROM invites
                ORDER BY created DESC LIMIT 30
            """)
        ]

        people = [
            dict(row)
            for row in con.execute("""
                SELECT id,name,username,level,coins,
                       faction,last_seen
                FROM players
                ORDER BY last_seen DESC LIMIT 50
            """)
        ]

    return jsonify(
        players=total,
        total_players=total,
        invites=invites,
        people=people
    )


@app.post("/api/admin/invite")
@auth_required
def make_invite():
    if not is_owner():
        return jsonify(error="Доступ запрещён"), 403

    data = request.get_json(silent=True) or {}

    try:
        uses = int(data.get("uses", 1))
    except (TypeError, ValueError):
        uses = 1

    uses = max(1, min(1000, uses))
    code = "AF-" + secrets.token_hex(3).upper()

    with db() as con:
        con.execute("""
            INSERT INTO invites
            (code,uses_left,created_by,created,active)
            VALUES(?,?,?,?,1)
        """, (
            code,
            uses,
            OWNER_ID,
            int(time.time())
        ))

    link = (
        f"https://t.me/{BOT_USERNAME}?start={quote(code)}"
        if BOT_USERNAME else code
    )

    return jsonify(
        ok=True,
        code=code,
        uses=uses,
        link=link
    )


@app.post("/api/admin/invite/toggle")
@auth_required
def toggle_invite():
    if not is_owner():
        return jsonify(error="Доступ запрещён"), 403

    data = request.get_json(silent=True) or {}
    code = str(data.get("code", "")).strip().upper()

    with db() as con:
        cur = con.execute("""
            UPDATE invites
            SET active=CASE active WHEN 1 THEN 0 ELSE 1 END
            WHERE code=?
        """, (code,))

        if cur.rowcount == 0:
            return jsonify(error="Приглашение не найдено"), 404

    return jsonify(ok=True)


# TELEGRAM /START

if bot:

    @bot.message_handler(commands=["start"])
    def start(message):
        log.info(
            "START HANDLER ENTERED: user=%s text=%r",
            message.from_user.id,
            message.text
        )

        try:
            parts = (message.text or "").split(maxsplit=1)
            code = parts[1].strip() if len(parts) > 1 else ""

            if not WEBAPP_URL:
                bot.send_message(
                    message.chat.id,
                    "Ошибка: WEBAPP_URL не настроен."
                )
                return

            url = WEBAPP_URL

            if code:
                url += "?invite=" + quote(code, safe="")

            markup = telebot.types.InlineKeyboardMarkup()

            markup.add(
                telebot.types.InlineKeyboardButton(
                    "⟁ ВОЙТИ В AFTERLIFE",
                    web_app=telebot.types.WebAppInfo(url=url)
                )
            )

            bot.send_message(
                message.chat.id,
                "⟁ AFTERLIFE\n\n"
                "Твой мир начинается после приглашения.",
                reply_markup=markup
            )

            log.info(
                "START MESSAGE SENT: chat=%s",
                message.chat.id
            )

        except Exception:
            log.exception("START HANDLER FAILED")


# TELEGRAM WEBHOOK

@app.post("/telegram/webhook")
def webhook():
    if not bot:
        log.error("BOT_TOKEN IS EMPTY")
        return "Bot token missing", 503

    try:
        raw = request.get_data(as_text=True)

        if not raw:
            return "Empty update", 400

        update = telebot.types.Update.de_json(raw)

        if not update:
            return "Invalid update", 400

        log.info(
            "TELEGRAM UPDATE RECEIVED: update_id=%s",
            update.update_id
        )

        if update.message:
            log.info(
                "MESSAGE RECEIVED: user=%s text=%r",
                update.message.from_user.id,
                update.message.text
            )

        # Official pyTelegramBotAPI update dispatcher.
        # It invokes the registered /start handler.
        bot.process_new_updates([update])

        return "OK", 200

    except Exception:
        log.exception("WEBHOOK PROCESSING FAILED")
        return "Webhook error", 500


# BOT CONNECTION

if bot and WEBAPP_URL:
    try:
        me = bot.get_me()

        log.info("BOT ACCOUNT: @%s", me.username)

        result = bot.set_webhook(
            url=WEBAPP_URL + "/telegram/webhook",
            allowed_updates=["message", "callback_query"]
        )

        log.info("WEBHOOK SET RESULT: %s", result)

        webhook_info = bot.get_webhook_info()

        log.info(
            "WEBHOOK INFO: url=%s pending=%s error=%s",
            webhook_info.url,
            webhook_info.pending_update_count,
            webhook_info.last_error_message
        )

    except Exception:
        log.exception("BOT CONNECTION ERROR")

elif not bot:
    log.error("BOT_TOKEN IS EMPTY")

else:
    log.error("WEBAPP_URL IS EMPTY")


# RUN

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "10000"))
    )
