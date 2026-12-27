"""Standalone Arizona Payday Mini App. Never starts a Telegram polling consumer."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import parse_qsl
from urllib.request import Request, urlopen
from contextlib import contextmanager

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

TOKEN = os.getenv("PAYDAY_BOT_TOKEN", "").strip()
DB = os.getenv("PAYDAY_DB_PATH", "payday.sqlite3")
ADMIN_IDS = {int(v) for v in os.getenv("PAYDAY_ADMIN_IDS", "").split(",") if v.strip().isdigit()}
INGEST_KEY = os.getenv("PAYDAY_INGEST_KEY", "")
GROUP_ID = os.getenv("PAYDAY_GROUP_ID", "").strip()
TOPIC_MAP_RAW = os.getenv("PAYDAY_GROUP_TOPIC_IDS", "")
DELIVERY_ENABLED = os.getenv("PAYDAY_ENABLE_DELIVERY", "").strip() == "1"
SERVER_COUNT = 36
COOLDOWN_MS = 15 * 60 * 1000
PRIZES = (5, 10, 15, 25, 5, 10, 50, 20)
CATEGORIES = ("payday", "business", "auction", "discount", "case", "stash", "reward", "news")
DEFAULT_FILTERS = {key: key == "payday" for key in CATEGORIES}
DAY_MS = 24 * 60 * 60 * 1000
ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Arizona Payday", docs_url=None, redoc_url=None)

def now_ms():
    return int(time.time() * 1000)

def validate_init_data(raw: str, token: str, now: float | None = None):
    """Telegram WebApp HMAC, strict field uniqueness and 24h expiration."""
    if not token or not raw or len(raw) > 16384:
        raise HTTPException(401, "Откройте приложение внутри Telegram")
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError()
        received = fields.pop("hash")
        auth_date = int(fields["auth_date"])
        current = time.time() if now is None else now
        if not 0 <= current - auth_date <= 86400:
            raise ValueError()
        check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
        key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        expected = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received):
            raise ValueError()
        user = json.loads(fields["user"])
        if type(user["id"]) is not int or user["id"] <= 0:
            raise ValueError()
        return user
    except (ValueError, KeyError, TypeError):
        raise HTTPException(401, "Подпись Telegram недействительна или устарела") from None

@contextmanager
def db(write=False):
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        if write:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, nick TEXT NOT NULL DEFAULT '', uid TEXT NOT NULL DEFAULT '',
            server INTEGER NOT NULL DEFAULT 0, filters TEXT NOT NULL,
            balance INTEGER NOT NULL DEFAULT 0, last_spin INTEGER NOT NULL DEFAULT 0,
            snow INTEGER NOT NULL DEFAULT 1, haptics INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS spins(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL, at INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS spin_by_user ON spins(user_id, at DESC);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, source_id TEXT UNIQUE NOT NULL,
            server INTEGER NOT NULL, category TEXT NOT NULL, message TEXT NOT NULL, at INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS events_by_server ON events(server, at DESC);
        """)

@app.on_event("startup")
def startup():
    if os.getenv("RAILWAY_ENVIRONMENT") and (not TOKEN or not os.path.isabs(DB)):
        raise RuntimeError("Set PAYDAY_BOT_TOKEN and persistent PAYDAY_DB_PATH before deployment")
    init_db()
    if DELIVERY_ENABLED:
        verify_delivery_configuration()

def group_topics(raw=None):
    """An explicit category→forum topic mapping; never fall back to General."""
    raw = TOPIC_MAP_RAW if raw is None else raw
    try:
        result = json.loads(raw)
        if (not isinstance(result, dict) or set(result) != set(CATEGORIES)
                or any(type(v) is not int or v <= 1 for v in result.values())):
            raise ValueError()
        return result
    except (TypeError, ValueError):
        raise RuntimeError("Set PAYDAY_GROUP_TOPIC_IDS to all eight category keys with verified topic IDs > 1") from None

def telegram_request(method, body):
    if not TOKEN:
        return None
    payload = json.dumps(body).encode()
    try:
        with urlopen(Request("https://api.telegram.org/bot" + TOKEN + "/" + method,
                             data=payload, headers={"Content-Type": "application/json"}), timeout=10) as res:
            data = json.load(res)
            return data.get("result") if data.get("ok") else None
    except Exception:
        return None  # Never log URLs, tokens or chat identifiers.

def verify_delivery_configuration():
    """Read-only preflight; never sends test messages to real recipients."""
    bot = telegram_request("getMe", {})
    if not isinstance(bot, dict) or bot.get("username", "").lower() != "payday_arz_bot":
        raise RuntimeError("Delivery requires the existing @payday_arz_bot token")
    if GROUP_ID:
        group_topics()
        chat = telegram_request("getChat", {"chat_id": GROUP_ID})
        if not isinstance(chat, dict) or chat.get("title") != "Arizona Payday" or chat.get("type") != "supergroup" or not chat.get("is_forum"):
            raise RuntimeError("Configured group must be the exact Arizona Payday forum")
        member = telegram_request("getChatMember", {"chat_id": GROUP_ID, "user_id": bot["id"]})
        if not isinstance(member, dict) or member.get("status") not in ("creator", "administrator", "member", "restricted"):
            raise RuntimeError("The bot is not a confirmed group member")
        if member.get("status") == "restricted" and (not member.get("is_member") or not member.get("can_send_messages")):
            raise RuntimeError("The bot cannot post in the configured group")
        if member.get("status") == "member" and chat.get("permissions", {}).get("can_send_messages") is False:
            raise RuntimeError("The bot cannot post in the configured group")

def ensure_user(conn, user_id):
    conn.execute("INSERT OR IGNORE INTO users(id,filters) VALUES(?,?)",
                 (user_id, json.dumps(DEFAULT_FILTERS)))
    return conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()

def data(conn, user_id):
    row = ensure_user(conn, user_id)
    history = [dict(r) for r in conn.execute(
        "SELECT amount,at FROM spins WHERE user_id=? ORDER BY id DESC LIMIT 100", (user_id,))]
    return {"nick": row["nick"], "uid": row["uid"], "server": row["server"],
            "filters": {**DEFAULT_FILTERS, **{k: v for k, v in json.loads(row["filters"]).items() if k in CATEGORIES}}, "balance": row["balance"],
            "lastSpin": row["last_spin"], "history": history, "snow": bool(row["snow"]),
            "haptics": bool(row["haptics"]), "admin": user_id in ADMIN_IDS}

class Profile(BaseModel):
    nick: str = Field(default="", max_length=32)
    uid: str = Field(default="", max_length=15, pattern=r"^[0-9]*$")
    server: int = Field(default=0, ge=0, le=SERVER_COUNT)
    filters: dict[str, bool] = Field(default_factory=lambda: dict(DEFAULT_FILTERS))
    snow: bool = True
    haptics: bool = True

class Event(BaseModel):
    source_id: str = Field(min_length=1, max_length=120)
    server: int = Field(ge=1, le=SERVER_COUNT)
    category: str
    message: str = Field(min_length=1, max_length=3500)

def send_message(chat, message, thread_id=None):
    if not DELIVERY_ENABLED:
        return False
    body = {"chat_id": chat, "text": message}
    if thread_id is not None:
        body["message_thread_id"] = thread_id
    return telegram_request("sendMessage", body) is not None

@app.get("/health")
def health():
    with db() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"ok": True}

@app.get("/api/config")
def config():
    return {"app": "arizona-payday", "telegramConfigured": bool(TOKEN), "serverCount": SERVER_COUNT,
            "categories": list(CATEGORIES), "sourceConfigured": bool(INGEST_KEY),
            "deliveryEnabled": DELIVERY_ENABLED, "forumConfigured": bool(GROUP_ID and TOPIC_MAP_RAW)}

@app.get("/api/state")
def get_state(x_telegram_init_data: str = Header(default="")):
    user = validate_init_data(x_telegram_init_data, TOKEN)
    with db(True) as conn:
        return {**data(conn, user["id"]), "telegramUser": {"id": user["id"], "first_name": user.get("first_name", ""), "last_name": user.get("last_name", "")}}

@app.put("/api/profile")
def profile(p: Profile, x_telegram_init_data: str = Header(default="")):
    user = validate_init_data(x_telegram_init_data, TOKEN)
    filters = {k: bool(p.filters.get(k, False)) for k in CATEGORIES}
    with db(True) as conn:
        ensure_user(conn, user["id"])
        conn.execute("""UPDATE users SET nick=?,uid=?,server=?,filters=?,snow=?,haptics=? WHERE id=?""",
            (p.nick.strip(), p.uid, p.server, json.dumps(filters), int(p.snow), int(p.haptics), user["id"]))
        return data(conn, user["id"])

def award(conn, user_id, now=None):
    current = now_ms() if now is None else now
    row = ensure_user(conn, user_id)
    if row["last_spin"] and current - row["last_spin"] < COOLDOWN_MS:
        raise HTTPException(429, "Следующее вращение ещё недоступно")
    index = secrets.randbelow(len(PRIZES))
    amount = PRIZES[index]
    conn.execute("UPDATE users SET balance=balance+?,last_spin=? WHERE id=?", (amount,current,user_id))
    conn.execute("INSERT INTO spins(user_id,amount,at) VALUES(?,?,?)", (user_id,amount,current))
    return {"index": index, "amount": amount, "state": data(conn,user_id)}

@app.post("/api/spin")
def spin(x_telegram_init_data: str = Header(default="")):
    user = validate_init_data(x_telegram_init_data, TOKEN)
    with db(True) as conn:
        return award(conn, user["id"])

@app.get("/api/events")
def events(x_telegram_init_data: str = Header(default=""),
           category: str = Query(default="all", max_length=20),
           days: int = Query(default=7, ge=1, le=30),
           limit: int = Query(default=30, ge=1, le=100),
           before: int | None = Query(default=None, ge=1)):
    """Selected server's actual observed reports. Filter independent of DM subscriptions."""
    if category != "all" and category not in CATEGORIES:
        raise HTTPException(400, "Неизвестная категория")
    user = validate_init_data(x_telegram_init_data, TOKEN)
    with db(True) as conn:
        row = ensure_user(conn, user["id"])
        if not row["server"]:
            return []
        where = ["server=?", "at>=?"]
        values = [row["server"], now_ms() - days * DAY_MS]
        if category != "all":
            where.append("category=?")
            values.append(category)
        if before is not None:
            where.append("id<?")
            values.append(before)
        values.append(limit)
        return [dict(r) for r in conn.execute(
            "SELECT id,server,category,message,at FROM events WHERE " + " AND ".join(where) +
            " ORDER BY id DESC LIMIT ?", values)]

@app.get("/api/summary")
def summary(x_telegram_init_data: str = Header(default=""), days: int = Query(default=7, ge=1, le=30)):
    """Counts of received reports, not estimated income or server-wide activity."""
    user = validate_init_data(x_telegram_init_data, TOKEN)
    with db(True) as conn:
        row = ensure_user(conn, user["id"])
        counts = {key: 0 for key in CATEGORIES}
        last = None
        if row["server"]:
            for entry in conn.execute("SELECT category,count(*) AS total FROM events WHERE server=? AND at>=? GROUP BY category",
                                      (row["server"], now_ms() - days * DAY_MS)):
                if entry["category"] in counts:
                    counts[entry["category"]] = entry["total"]
            last = conn.execute("SELECT max(at) FROM events WHERE server=?", (row["server"],)).fetchone()[0]
        return {"server": row["server"], "days": days, "counts": counts,
                "total": sum(counts.values()), "lastReceivedAt": last,
                "sourceConfigured": bool(INGEST_KEY)}

def publish(event):
    if event.category not in CATEGORIES or not event.message.strip():
        raise HTTPException(400, "Некорректное событие")
    with db(True) as conn:
        existing = conn.execute("SELECT server,category,message FROM events WHERE source_id=?", (event.source_id,)).fetchone()
        if existing:
            if (existing["server"], existing["category"], existing["message"]) != (event.server, event.category, event.message.strip()):
                raise HTTPException(409, "Идентификатор уже принадлежит другому отчёту")
            return {"duplicate": True, "sent": 0, "failed": 0, "groupSent": None, "deliveryEnabled": DELIVERY_ENABLED}
        conn.execute("INSERT INTO events(source_id,server,category,message,at) VALUES(?,?,?,?,?)",
                     (event.source_id,event.server,event.category,event.message.strip(),now_ms()))
        targets = [r["id"] for r in conn.execute("SELECT id,filters FROM users WHERE server=?",
                   (event.server,)) if json.loads(r["filters"]).get(event.category)]
    message = f"Arizona Payday | Сервер #{event.server:02}\n\n{event.message}"
    if not DELIVERY_ENABLED:
        return {"duplicate": False, "sent": 0, "failed": 0, "groupSent": None, "deliveryEnabled": False}
    sent = sum(send_message(target,message) for target in targets)
    group_ok = None
    if GROUP_ID:
        # Never route to the group's General topic by accident.
        try:
            thread_id = group_topics()[event.category]
        except RuntimeError:
            group_ok = False
        else:
            group_ok = send_message(GROUP_ID, message, thread_id)
    return {"duplicate": False, "sent": sent, "failed": len(targets)-sent,
            "groupSent": group_ok, "deliveryEnabled": True}

@app.post("/api/admin/events")
def admin_event(event: Event, x_telegram_init_data: str = Header(default="")):
    user = validate_init_data(x_telegram_init_data, TOKEN)
    if user["id"] not in ADMIN_IDS:
        raise HTTPException(403, "Нет доступа")
    return publish(event)

@app.post("/api/ingest")
def ingest(event: Event, x_ingest_key: str = Header(default="")):
    if not INGEST_KEY or not hmac.compare_digest(INGEST_KEY, x_ingest_key):
        raise HTTPException(403, "Нет доступа")
    return publish(event)

app.mount("/", StaticFiles(directory=ROOT / "miniapp", html=True), name="miniapp")
