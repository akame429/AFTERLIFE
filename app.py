import os, json, hmac, hashlib, time, secrets, sqlite3
from urllib.parse import parse_qsl
from functools import wraps
from flask import Flask, request, jsonify, render_template
import telebot

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_USERNAME = os.getenv("BOT_USERNAME", "").lstrip("@")
WEBAPP_URL = os.getenv("WEBAPP_URL", "").rstrip("/")
DATABASE = os.getenv("DATABASE_PATH", "afterlife.db")
OWNER_ID = 9160182053
OWNER_USERNAME = "rip_TOBl"

app = Flask(__name__)
bot = telebot.TeleBot(BOT_TOKEN) if BOT_TOKEN else None

def db():
    con = sqlite3.connect(DATABASE)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS players(
          id INTEGER PRIMARY KEY, username TEXT DEFAULT '', name TEXT DEFAULT '',
          level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0, coins INTEGER DEFAULT 250,
          faction TEXT DEFAULT '', bio TEXT DEFAULT 'Новая душа в AFTERLIFE',
          created INTEGER NOT NULL, last_seen INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS invites(
          code TEXT PRIMARY KEY, uses_left INTEGER DEFAULT 1, created_by INTEGER,
          created INTEGER NOT NULL, active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS redemptions(
          player_id INTEGER, code TEXT, redeemed INTEGER NOT NULL,
          PRIMARY KEY(player_id, code)
        );
        CREATE TABLE IF NOT EXISTS completed(
          player_id INTEGER, mission_id TEXT, completed INTEGER NOT NULL,
          PRIMARY KEY(player_id, mission_id)
        );
        CREATE TABLE IF NOT EXISTS inventory(
          player_id INTEGER, item_id TEXT, bought INTEGER NOT NULL,
          PRIMARY KEY(player_id, item_id)
        );
        """)
        # Owner is pre-authorized; invitation gate does not block the project owner.
        con.execute("""INSERT OR IGNORE INTO players(id,username,name,level,xp,coins,faction,bio,created,last_seen)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (OWNER_ID, OWNER_USERNAME, "AKAME", 1, 0, 2500, "VOID",
                     "Создатель AFTERLIFE.", int(time.time()), int(time.time())))
        con.execute("INSERT OR IGNORE INTO invites(code,uses_left,created_by,created,active) VALUES(?,?,?,?,1)",
                    ("AFTERLIFE-START", 9999, OWNER_ID, int(time.time())))

init_db()

def verify_init_data(raw):
    if not BOT_TOKEN or not raw:
        return None
    try:
        data = dict(parse_qsl(raw, keep_blank_values=True))
        received = data.pop("hash", "")
        auth_date = int(data.get("auth_date", "0"))
        if not received or abs(time.time() - auth_date) > 86400:
            return None
        check = "\n".join(f"{k}={v}" for k,v in sorted(data.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received):
            return None
        user = json.loads(data.get("user", "{}"))
        return user if user.get("id") else None
    except Exception:
        return None

def current_user():
    user = verify_init_data(request.headers.get("X-Telegram-Init-Data", ""))
    # Development preview must be explicitly enabled; never enable on production.
    if not user and os.getenv("ALLOW_DEV_USER") == "1":
        user = {"id": OWNER_ID, "first_name": "AKAME", "username": OWNER_USERNAME}
    return user

def auth_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            return jsonify(error="Открой AFTERLIFE через Telegram"), 401
        request.tg_user = user
        return fn(*args, **kwargs)
    return wrapped

def is_owner(user=None):
    user = user or getattr(request, "tg_user", None)
    return bool(user and int(user.get("id", 0)) == OWNER_ID)

def player_row(uid):
    with db() as con:
        return con.execute("SELECT * FROM players WHERE id=?", (uid,)).fetchone()

def ensure_player(user):
    uid = int(user["id"])
    now = int(time.time())
    with db() as con:
        row = con.execute("SELECT * FROM players WHERE id=?", (uid,)).fetchone()
        if row:
            con.execute("UPDATE players SET username=?,name=?,last_seen=? WHERE id=?",
                        (user.get("username",""), user.get("first_name","Player"), now, uid))
            return dict(con.execute("SELECT * FROM players WHERE id=?", (uid,)).fetchone())
    return None

def player_data(uid):
    with db() as con:
        p = con.execute("SELECT * FROM players WHERE id=?", (uid,)).fetchone()
        if not p: return None
        done = [r["mission_id"] for r in con.execute("SELECT mission_id FROM completed WHERE player_id=?", (uid,))]
        items = [r["item_id"] for r in con.execute("SELECT item_id FROM inventory WHERE player_id=?", (uid,))]
        rank = con.execute("SELECT COUNT(*)+1 n FROM players WHERE level>? OR (level=? AND xp>?)",
                           (p["level"],p["level"],p["xp"])).fetchone()["n"]
        d = dict(p)
        d.update(completed=done, inventory=items, rank=rank, is_admin=(uid==OWNER_ID))
        return d

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/health")
def health():
    return {"status":"ok","app":"AFTERLIFE"}

@app.post("/api/enter")
def enter():
    user = current_user()
    if not user: return jsonify(error="Telegram authentication failed"), 401
    uid = int(user["id"])
    if player_row(uid):
        ensure_player(user)
        return jsonify(ok=True, player=player_data(uid))
    code = (request.json or {}).get("invite","").strip().upper()
    with db() as con:
        inv = con.execute("SELECT * FROM invites WHERE code=? AND active=1 AND uses_left>0", (code,)).fetchone()
        if not inv: return jsonify(error="Нужен действующий код приглашения"), 403
        con.execute("INSERT INTO players(id,username,name,created,last_seen) VALUES(?,?,?,?,?)",
                    (uid,user.get("username",""),user.get("first_name","Player"),int(time.time()),int(time.time())))
        con.execute("UPDATE invites SET uses_left=uses_left-1 WHERE code=?", (code,))
        con.execute("INSERT INTO redemptions VALUES(?,?,?)", (uid,code,int(time.time())))
    return jsonify(ok=True,player=player_data(uid))

@app.get("/api/me")
@auth_required
def me():
    uid=int(request.tg_user["id"])
    p=ensure_player(request.tg_user)
    if not p: return jsonify(needs_invite=True),403
    return jsonify(player_data(uid))

MISSIONS = {
 "awakening": ("Пробуждение", "Войди в новый мир", 75, 30),
 "choose_side": ("Выбор стороны", "Присоединись к одной из фракций", 125, 50),
 "first_purchase": ("Первая покупка", "Приобрети предмет в магазине", 100, 40),
 "veteran": ("Путь ветерана", "Достигни 2 уровня", 250, 100)
}
SHOP = {
 "neon_frame": {"name":"NEON FRAME","desc":"Неоновая рамка профиля","price":180,"icon":"▣"},
 "void_badge": {"name":"VOID BADGE","desc":"Знак принадлежности к VOID","price":250,"icon":"◈"},
 "xp_boost": {"name":"XP CORE","desc":"Редкий артефакт коллекции","price":320,"icon":"✧"},
 "red_title": {"name":"RED PROTOCOL","desc":"Титул для профиля","price":500,"icon":"⟁"}
}

def grant_xp(con, uid, xp):
    con.execute("UPDATE players SET xp=xp+? WHERE id=?", (xp,uid))
    p=con.execute("SELECT level,xp FROM players WHERE id=?", (uid,)).fetchone()
    level,x=p["level"],p["xp"]
    while x >= level*100:
        x -= level*100
        level += 1
    con.execute("UPDATE players SET level=?,xp=? WHERE id=?", (level,x,uid))

@app.post("/api/mission")
@auth_required
def mission():
    uid=int(request.tg_user["id"])
    p=player_row(uid)
    if not p: return jsonify(error="Сначала введи приглашение"),403
    mid=(request.json or {}).get("id")
    if mid not in MISSIONS: return jsonify(error="Миссия не найдена"),404
    with db() as con:
        if con.execute("SELECT 1 FROM completed WHERE player_id=? AND mission_id=?",(uid,mid)).fetchone():
            return jsonify(error="Уже выполнено"),409
        name,desc,coins,xp=MISSIONS[mid]
        if mid=="choose_side" and not p["faction"]: return jsonify(error="Сначала выбери фракцию"),400
        if mid=="first_purchase" and not con.execute("SELECT 1 FROM inventory WHERE player_id=?",(uid,)).fetchone():
            return jsonify(error="Сначала купи предмет в магазине"),400
        if mid=="veteran" and p["level"]<2: return jsonify(error="Нужно достичь 2 уровня"),400
        con.execute("INSERT INTO completed VALUES(?,?,?)",(uid,mid,int(time.time())))
        con.execute("UPDATE players SET coins=coins+? WHERE id=?",(coins,uid))
        grant_xp(con,uid,xp)
    return jsonify(ok=True,player=player_data(uid))

@app.post("/api/faction")
@auth_required
def faction():
    uid=int(request.tg_user["id"]); p=player_row(uid)
    if not p: return jsonify(error="Сначала введи приглашение"),403
    name=(request.json or {}).get("name")
    if name not in ("VOID","REBORN","ECLIPSE"): return jsonify(error="Фракция не найдена"),400
    with db() as con: con.execute("UPDATE players SET faction=? WHERE id=?",(name,uid))
    return jsonify(ok=True,player=player_data(uid))

@app.get("/api/shop")
@auth_required
def shop():
    uid=int(request.tg_user["id"])
    return jsonify(items=[dict(id=k,**v,owned=k in (player_data(uid) or {}).get("inventory",[])) for k,v in SHOP.items()])

@app.post("/api/buy")
@auth_required
def buy():
    uid=int(request.tg_user["id"]); item=(request.json or {}).get("id")
    if item not in SHOP: return jsonify(error="Предмет не найден"),404
    with db() as con:
        if con.execute("SELECT 1 FROM inventory WHERE player_id=? AND item_id=?",(uid,item)).fetchone():
            return jsonify(error="Уже куплено"),409
        price=SHOP[item]["price"]
        p=con.execute("SELECT coins FROM players WHERE id=?",(uid,)).fetchone()
        if not p: return jsonify(error="Нет профиля"),403
        if p["coins"]<price: return jsonify(error="Недостаточно монет"),400
        con.execute("UPDATE players SET coins=coins-? WHERE id=?",(price,uid))
        con.execute("INSERT INTO inventory VALUES(?,?,?)",(uid,item,int(time.time())))
    return jsonify(ok=True,player=player_data(uid))

@app.get("/api/leaderboard")
@auth_required
def leaderboard():
    with db() as con:
        rows=con.execute("SELECT id,name,username,level,xp,faction FROM players ORDER BY level DESC,xp DESC LIMIT 30").fetchall()
    return jsonify(players=[dict(r) for r in rows])

@app.get("/api/admin")
@auth_required
def admin():
    if not is_owner(): return jsonify(error="Доступ запрещён"),403
    with db() as con:
        total=con.execute("SELECT COUNT(*) n FROM players").fetchone()["n"]
        invites=[dict(r) for r in con.execute("SELECT * FROM invites ORDER BY created DESC LIMIT 30")]
        people=[dict(r) for r in con.execute("SELECT id,name,username,level,coins,faction,last_seen FROM players ORDER BY last_seen DESC LIMIT 50")]
    return jsonify(total_players=total,invites=invites,players=people)

@app.post("/api/admin/invite")
@auth_required
def make_invite():
    if not is_owner(): return jsonify(error="Доступ запрещён"),403
    uses=max(1,min(1000,int((request.json or {}).get("uses",1))))
    code="AF-"+secrets.token_hex(3).upper()
    with db() as con:
        con.execute("INSERT INTO invites(code,uses_left,created_by,created,active) VALUES(?,?,?,?,1)",
                    (code,uses,OWNER_ID,int(time.time())))
    link=f"https://t.me/{BOT_USERNAME}?start={code}" if BOT_USERNAME else code
    return jsonify(code=code,link=link)

@app.post("/api/admin/invite/toggle")
@auth_required
def toggle_invite():
    if not is_owner(): return jsonify(error="Доступ запрещён"),403
    code=(request.json or {}).get("code","")
    with db() as con:
        con.execute("UPDATE invites SET active=CASE active WHEN 1 THEN 0 ELSE 1 END WHERE code=?",(code,))
    return jsonify(ok=True)

@app.post("/telegram/webhook")
def webhook():
    if not bot: return "Bot token missing",503
    update=telebot.types.Update.de_json(request.get_data().decode("utf-8"))
    bot.process_new_updates([update])
    return "OK"

if bot:
    @bot.message_handler(commands=["start"])
    def start(message):
        parts=message.text.split(maxsplit=1)
        code=parts[1] if len(parts)>1 else ""
        if WEBAPP_URL:
            url=WEBAPP_URL + (("?invite="+code) if code else "")
            markup=telebot.types.InlineKeyboardMarkup()
            markup.add(telebot.types.InlineKeyboardButton("ВОЙТИ В AFTERLIFE",web_app=telebot.types.WebAppInfo(url=url)))
            bot.send_message(message.chat.id,"⟁ AFTERLIFE\n\nТвой мир начинается после приглашения.",reply_markup=markup)
        else: bot.reply_to(message,"Настрой WEBAPP_URL в Render.")

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","10000")))
