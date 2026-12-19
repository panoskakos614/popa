"""PopaGifts — Telegram-бот. Python 3.10+ без внешних пакетов.

Запуск
1. Положи main.py в корень репозитория. Команда запуска — python main.py.
2. В Railway добавь Volume с путём /data. Для одного бота нужна одна копия сервиса.
3. Укажи BOT_TOKEN из BotFather и свой числовой ADMIN_ID в переменных окружения.
   Если не знаешь ID, запусти только с токеном, напиши /id и задай ADMIN_ID.
   Для других администраторов укажи ADMIN_IDS через запятую, без @ и кавычек.
   Все имеют полный доступ, в том числе к балансам и заявкам на вывод.
   При нескольких администраторах заявка закрепляется за первым открывшим её.
   Если перевод не начат, её можно вернуть в очередь кнопкой «Освободить».
4. Для дополнительных заданий задай FLYER_API_KEY. Не записывай ключи в этот файл.
   Для обязательных подписок Tgrass укажи TGRASS_API_KEY из @tgrassbot.
   Ключ включит проверку при первом подключении. Переключатель и тест доступны
   в /admin → Каналы ОП → Tgrass. Выбор сохраняется между перезапусками.
5. В Telegram открой /admin. В «Каналы ОП» настраивается вход, в «Задания» —
   оплачиваемые подписки. Для своих каналов дай боту права администратора.
   Сначала бот проверяет твои каналы, затем спонсоров Tgrass. Если оба вида ОП
   выключены, вход свободный. В разделе заработка сначала открываются
   свои задания в порядке добавления, затем задания Flyer. Успешная проверка ведёт
   к следующей карточке. Пропущенные задания вернутся при новом входе в раздел.
   В «Профиль → Настройки» можно отключить Flyer. Ранее выбранный отказ сохраняется.
   Первоначальная цена Flyer — 1.00 балла, её можно менять в «Экономика · Flyer».
6. Название аккаунта и @ник настраиваются в BotFather. Реферальные ссылки
   формируются по реальному нику бота. Старые ссылки этого бота продолжают работать.
7. В /admin → Чеки создай ссылку на раздачу, укажи сумму на человека и лимит.
   Участник получает баллы после проверки подписок, один раз на каждый чек.
   Чек можно закрыть досрочно. Уже полученные баллы остаются у участников.
8. В /admin → Рассылка пришли текст или одно фото с подписью. Выбери разделы
   кнопками или пришли по одной строке на кнопку, например «Заработать | Задания»,
   «Позвать друга | Рефералы» и «Наш канал | https://t.me/канал».
   Проверь предпросмотр и подтверди отправку всем зарегистрированным участникам.
   В том же разделе доступны ход рассылки и остановка.

Подключение к Telegram
По умолчанию бот работает напрямую через api.telegram.org. Необязательная переменная
TELEGRAM_API_BASE задаёт корневой HTTPS-адрес доверенного сервера Bot API, включая
префикс пути, если он нужен. Не дописывай /bot, токен или название метода.
Через указанный сервер пойдут BOT_TOKEN, входящие сообщения и все действия бота,
включая админку и рассылки. Владелец сервера сможет управлять ботом.
Чтобы вернуться к прямому подключению, удали переменную и перезапусти сервис.
Если сервер уже получил токен, для отзыва доступа перевыпусти его в BotFather.

Баллы ⭐ ведутся внутри PopaGifts. В /admin → Рефералы меняются награда и число
заданий. По умолчанию за друга начисляется 12 ⭐ после 5 проверенных заданий.
При пороге 0 достаточно пройти обязательные подписки. При снижении порога
бот до подтверждения покажет сумму начислений за уже приглашённых друзей.
Ранее выданные награды сохраняются. Суммы от администратора не считаются
заработком. Баланс резервируется только после подтверждения заявки пользователем.
Выплаты и Premium администратор отправляет самостоятельно, затем отмечает заявку
в /admin → Выводы. Отказ возвращает резерв. Реальных переводов код не выполняет.

Команды пользователей — /start, /tasks, /invite, /profile, /withdraw, /top,
/help и /id. Администратору доступны /admin, /stats и /cancel.
База SQLite хранится на Volume, локально — в data. Не публикуй файл базы.
Периоды рейтингов — календарный день и неделя с понедельника по Киеву.
Если в системе отсутствует база часовых поясов, используется UTC.

Документация
https://core.telegram.org/bots/api
https://api.flyerhubs.com/redoc
https://pypi.org/project/flyerapi/1.3.3/
https://tgrass.space/integration
"""

import html
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from html import escape
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

log = logging.getLogger("PopaGifts")

# Небольшой клиент Telegram Bot API. Адрес с токеном не попадает в журнал.


class ApiError(Exception):
    def __init__(self, method, code, retry_after=0, *, unchanged=False):
        self.method = method
        self.code = code
        self.retry_after = retry_after
        self.unchanged = unchanged
        super().__init__(f"Telegram API {method}, код {code}")


def telegram_endpoint():
    """Токен добавляется только к проверенному по формату базовому адресу."""
    base = os.getenv("TELEGRAM_API_BASE", "").strip()
    if not base:
        return "api.telegram.org", ""
    try:
        url = urlsplit(base)
        prefix = url.path.removesuffix("/")
        if (
            url.scheme == "https"
            and re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", url.netloc)
            and url.hostname
            and url.port != 0
            and not any(ch.isspace() or ord(ch) < 32 or ch in "?#" for ch in base)
            and re.fullmatch(r"(?:/[A-Za-z0-9_-]+)*", prefix)
            and not prefix.lower().endswith("/bot")
        ):
            return url.netloc.lower(), prefix
    except ValueError:
        pass
    raise ValueError("Проверь TELEGRAM_API_BASE. Нужен HTTPS-адрес без /bot, токена и параметров.")


class Telegram:
    def __init__(self, token):
        if not re.fullmatch(r"[0-9]+:[a-zA-Z0-9_-]+", token):
            raise ValueError("Укажи BOT_TOKEN из @BotFather в Variables. Вставь его без кавычек.")
        self.token = token
        host, self.prefix = telegram_endpoint()
        self.external = host not in ("api.telegram.org", "api.telegram.org:443")
        self.session = HTTPSConnection(host, timeout=12)
        self.polling = HTTPSConnection(host, timeout=45)

    def __call__(self, method, **params):
        conn = self.polling if method == "getUpdates" else self.session
        for attempt in range(2):
            try:
                conn.request(
                    "POST",
                    f"{self.prefix}/bot{self.token}/{method}",
                    body=json.dumps(params).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                response = conn.getresponse()
                raw = response.read()
                status = getattr(response, "status", 200)
                if 300 <= status < 400:
                    # Не следуем перенаправлениям с токеном в пути запроса.
                    raise ApiError(method, status)
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ApiError(method, 0)
                if data.get("ok") is True and "result" in data:
                    return data["result"]
                code = data.get("error_code", status)
                params_info = data.get("parameters")
                retry = params_info.get("retry_after", 0) if isinstance(params_info, dict) else 0
                raise ApiError(
                    method,
                    code if type(code) is int and 400 <= code <= 599 else 0,
                    retry if type(retry) is int and 0 <= retry <= 86400 else 0,
                    unchanged="message is not modified" in str(data.get("description", "")),
                )
            except (OSError, HTTPException, ValueError):
                conn.close()
                if attempt or method in ("sendMessage", "sendPhoto"):
                    raise ApiError(method, 0) from None


def setup_commands(api):
    """Добавляем /start первым в меню личных чатов, сохраняя остальные команды."""
    scope = {"type": "all_private_chats"}
    try:
        current = api("getMyCommands", scope=scope) or api("getMyCommands")
        commands = [{"command": "start", "description": "Открыть главное меню"}]
        commands += [item for item in current if item["command"] not in ("start", "privacy")]
        api("setMyCommands", scope=scope, commands=commands[:100])
        api("setChatMenuButton", menu_button={"type": "commands"})
    except ApiError as exc:
        log.warning("Не удалось обновить меню /start. %s", exc)


# Кнопки и постраничные списки Telegram.


def button(label, action, style=None):
    result = {"text": label, "callback_data": action}
    if style:
        result["style"] = style
    return result


def link_button(label, url):
    return {"text": label, "url": url}


def page_of(items, page, action, size=6):
    last = max(0, (len(items) - 1) // size)
    page = min(max(page, 0), last)
    arrows = []
    if page:
        arrows.append(button("‹ Назад", f"{action}:{page - 1}"))
    if page < last:
        arrows.append(button("Далее ›", f"{action}:{page + 1}"))
    return items[page * size : (page + 1) * size], [arrows] if arrows else []


# Учёт приглашений. Один аккаунт Telegram занимает одну строку в базе.


class Referrals:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(path, timeout=10)
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                invited_by INTEGER REFERENCES users(id),
                joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                verified_at TEXT,
                CHECK (invited_by IS NULL OR invited_by <> id)
            );
            CREATE INDEX IF NOT EXISTS by_inviter ON users(invited_by, verified_at);
        """)

    def register(self, uid: int, payload: str = "") -> str:
        """Привязываем только первый вход и только к уже проверенному участнику."""
        with self.db:
            self.db.execute(
                """
                INSERT INTO users(id, code, invited_by)
                VALUES (?, ?, (SELECT id FROM users WHERE code = ? AND id <> ?
                               AND verified_at IS NOT NULL))
                ON CONFLICT(id) DO NOTHING
            """,
                (uid, secrets.token_urlsafe(12), payload, uid),
            )
            return self.db.execute("SELECT code FROM users WHERE id = ?", (uid,)).fetchone()[0]

    def verify(self, uid: int):
        with self.db:
            self.db.execute(
                """
                UPDATE users SET verified_at = CURRENT_TIMESTAMP
                WHERE id = ? AND verified_at IS NULL
            """,
                (uid,),
            )

    def counts(self, uid: int) -> tuple[int, int]:
        total, confirmed = self.db.execute(
            """
            SELECT COUNT(*), COUNT(verified_at) FROM users WHERE invited_by = ?
        """,
            (uid,),
        ).fetchone()
        return confirmed, total - confirmed

    def totals(self) -> tuple[int, int, int]:
        return self.db.execute("""
            SELECT COUNT(*), COUNT(verified_at),
                   COUNT(CASE WHEN verified_at IS NOT NULL THEN invited_by END)
            FROM users
        """).fetchone()

    def close(self):
        self.db.close()


# Каналы ОП. Проверки выполняются по стабильному числовому ID.


@dataclass(frozen=True)
class Channel:
    chat_id: int
    title: str
    url: str
    enabled: bool = True
    key: int | None = None


def channel_ref(raw):
    value = raw.strip().rstrip("/")
    post = re.fullmatch(r"(?:https://)?t\.me/c/([0-9]{1,12})/[0-9]+(?:/[0-9]+)?(?:[?].*)?", value)
    if post:
        value = str(-1_000_000_000_000 - int(post.group(1)))
    if re.fullmatch(r"-[0-9]{13}", value) and -1_997_852_516_352 <= int(value) < -1_000_000_000_000:
        return int(value)
    public = re.fullmatch(r"(?:@|https?://t\.me/|t\.me/)?([a-zA-Z][a-zA-Z0-9_]{0,31})(?:/[0-9]+)?", value)
    if public:
        return "@" + public.group(1)
    raise ValueError(
        "Пришли @ник, пересланный пост из канала, ссылку на пост или числовой ID. "
        "По одной ссылке-приглашению определить канал нельзя."
    )


def private_link(value):
    match = re.fullmatch(r"(?:https://)?t\.me/((?:\+|joinchat/)[a-zA-Z0-9_-]+)/?", value.strip())
    if not match:
        raise ValueError("Нужна ссылка для вступления вида https://t.me/+… из настроек этого канала.")
    return "https://t.me/" + match.group(1)


def inspect_channel(api, bot_id, ref):
    try:
        chat = api("getChat", chat_id=ref)
        if chat["type"] != "channel":
            raise ValueError("Это не канал. Выбери канал и добавь туда бота администратором.")
        own = api("getChatMember", chat_id=chat["id"], user_id=bot_id)
    except ApiError as exc:
        if exc.code in (401, 429):
            raise
        raise ValueError(
            "Не удалось проверить канал. Проверь адрес и права бота, затем повтори попытку."
        ) from None
    if own.get("status") != "administrator":
        raise ValueError("Сначала сделай бота администратором этого канала. Затем попробуй ещё раз.")
    url = f"https://t.me/{chat['username']}" if chat.get("username") else ""
    return Channel(chat["id"], chat["title"], url)


class Channels:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript("""
            CREATE TABLE IF NOT EXISTS channels(
                key INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL UNIQUE,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                enabled INTEGER NOT NULL CHECK (enabled IN (0, 1))
            );
            CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY);
        """)

    def listing(self, active=False):
        where = " WHERE enabled=1" if active else ""
        return [
            Channel(*row)
            for row in self.db.execute(
                "SELECT chat_id,title,url,enabled,key FROM channels" + where + " ORDER BY key"
            )
        ]

    def get(self, key):
        row = self.db.execute(
            "SELECT chat_id,title,url,enabled,key FROM channels WHERE key=?", (key,)
        ).fetchone()
        return Channel(*row) if row else None

    def _upsert(self, ch):
        if not ch.url:
            raise ValueError("У канала нет ссылки для вступления.")
        self.db.execute(
            """
            INSERT INTO channels(chat_id,title,url,enabled) VALUES(?,?,?,?)
            ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title,url=excluded.url,enabled=excluded.enabled
            """,
            (ch.chat_id, ch.title, ch.url, int(ch.enabled)),
        )
        return self.db.execute("SELECT key FROM channels WHERE chat_id=?", (ch.chat_id,)).fetchone()[0]

    def save(self, ch):
        with self.db:
            return self._upsert(ch)

    def remove(self, key):
        with self.db:
            self.db.execute("DELETE FROM channels WHERE key=?", (key,))

    def import_previous(self, api, bot_id, old_value, old_url):
        # Старый CHANNEL_ID читается один раз. Удалённые в панели каналы не возвращаются.
        if self.db.execute("SELECT 1 FROM migrations WHERE name='channel_v1'").fetchone():
            return
        with self.db:
            if old_value.strip() and not self.listing():
                channel = inspect_channel(api, bot_id, channel_ref(old_value))
                if not channel.url:
                    channel = replace(channel, url=private_link(old_url))
                self._upsert(channel)
            self.db.execute("INSERT INTO migrations VALUES ('channel_v1')")


# Учёт PopaGifts. Все суммы хранятся в сотых долях внутренней звезды.

try:
    KYIV = ZoneInfo("Europe/Kyiv")
except ZoneInfoNotFoundError:
    KYIV = timezone.utc
PAYOUTS = (15, 25, 50, 100)
PREMIUM = 350
OPTIONS = PAYOUTS + (PREMIUM,)
GIFT_CODE = r"[A-Za-z0-9_-]{24}"


def stars(n):
    return ("-" if n < 0 else "") + f"{abs(n) // 100}.{abs(n) % 100:02d}"


def price(text, signed=False):
    text = text.strip().replace(",", ".")
    if not re.fullmatch(("[+-]?" if signed else "") + r"[0-9]{1,6}(?:\.[0-9]{1,2})?", text):
        raise ValueError("Введи сумму цифрами, например 1 или 0.50.")
    a, _, b = text.lstrip("+-").partition(".")
    v = int(a) * 100 + int(b.ljust(2, "0"))
    if not v:
        raise ValueError("Сумма не может быть нулевой.")
    return -v if text.startswith("-") else v


def quantity(text, minimum=1):
    if not re.fullmatch(r"[0-9]{1,6}", text) or int(text) < minimum:
        raise ValueError(f"Введи целое число от {minimum} до 999999.")
    return int(text)


@dataclass(frozen=True)
class ReferralTerms:
    cents: int
    required: int

    @property
    def reward(self):
        return stars(self.cents).removesuffix(".00") + " ⭐"

    @property
    def condition(self):
        n = self.required
        if not n:
            return "пройти проверку при входе, без заданий"
        form = "заданий"
        if n % 100 not in (11, 12, 13, 14):
            if n % 10 == 1:
                form = "задание"
            elif n % 10 in (2, 3, 4):
                form = "задания"
        return f"выполнить {n} {form}"

    def summary(self):
        return f"За друга — <b>{self.reward}</b>. Ему нужно {self.condition}."


def beginning(period, now=None):
    if period == "all":
        return "0001-01-01"
    now = now or datetime.now(KYIV)
    local = now.astimezone(KYIV).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "week":
        local -= timedelta(days=local.weekday())
    return local.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class Economy:
    def __init__(self, connection):
        self.db = connection
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS settings(
              k TEXT PRIMARY KEY, v TEXT NOT NULL);
            INSERT OR IGNORE INTO settings VALUES ('flyer_price','100'), ('flyer_on','1'), ('tgrass_on','1');
            INSERT OR IGNORE INTO settings VALUES ('ref_bonus','1200'), ('ref_required','5');
            CREATE TABLE IF NOT EXISTS people(
              uid INTEGER PRIMARY KEY REFERENCES users(id), username TEXT NOT NULL DEFAULT '',
              hidden INTEGER NOT NULL DEFAULT 0, flyer_consent INTEGER NOT NULL DEFAULT -1,
              banned INTEGER NOT NULL DEFAULT 0);
            INSERT OR IGNORE INTO people(uid) SELECT id FROM users;
            CREATE TABLE IF NOT EXISTS jobs(
              id INTEGER PRIMARY KEY AUTOINCREMENT, src TEXT NOT NULL, owner INTEGER NOT NULL,
              resource TEXT NOT NULL, title TEXT NOT NULL, links TEXT NOT NULL, signature TEXT,
              cents INTEGER NOT NULL CHECK(cents>0), enabled INTEGER NOT NULL DEFAULT 1,
              updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(src,owner,resource));
            CREATE UNIQUE INDEX IF NOT EXISTS signature_once ON jobs(signature) WHERE signature IS NOT NULL;
            CREATE INDEX IF NOT EXISTS offers ON jobs(owner,enabled,src);
            CREATE TEMP TABLE IF NOT EXISTS task_skips(
              uid INTEGER NOT NULL, job INTEGER NOT NULL, PRIMARY KEY(uid,job)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS ledger(
              id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL REFERENCES users(id),
              kind TEXT NOT NULL, ref TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount<>0),
              created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(uid,kind,ref));
            CREATE UNIQUE INDEX IF NOT EXISTS referral_once ON ledger(ref) WHERE kind='ref';
            CREATE INDEX IF NOT EXISTS activity ON ledger(kind,created,uid);
            CREATE TABLE IF NOT EXISTS gift_checks(
              id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE, creator INTEGER NOT NULL,
              cents INTEGER NOT NULL CHECK(cents BETWEEN 1 AND 99999999),
              capacity INTEGER NOT NULL CHECK(capacity BETWEEN 1 AND 999999),
              closed INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE INDEX IF NOT EXISTS gift_claims ON ledger(ref) WHERE kind='gift';
            CREATE TABLE IF NOT EXISTS payouts(
              id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL REFERENCES users(id),
              username TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>0),
              ticket TEXT NOT NULL UNIQUE, state TEXT NOT NULL DEFAULT 'draft',
              created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, resolved TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON payouts(uid) WHERE state='pending';
            CREATE INDEX IF NOT EXISTS recent_requests ON payouts(uid,id);
        """)
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO settings VALUES ('start',?)",
                (datetime.now(KYIV).date().isoformat(),),
            )

    def rows(self, sql, params=()):
        cur = self.db.cursor()
        cur.row_factory = sqlite3.Row
        return cur.execute(sql, params)

    def one(self, sql, params=()):
        return self.rows(sql, params).fetchone()

    def setting(self, key):
        return self.one("SELECT v FROM settings WHERE k=?", (key,))[0]

    def set(self, key, value):
        with self.db:
            self.db.execute("UPDATE settings SET v=? WHERE k=?", (str(value), key))

    def ref_terms(self):
        return ReferralTerms(int(self.setting("ref_bonus")), int(self.setting("ref_required")))

    # Одно правило для обычного начисления и пересчёта при снижении порога.
    ELIGIBLE = """
        SELECT u.invited_by AS inviter, u.id AS friend
        FROM users u JOIN people p ON p.uid=u.id JOIN people a ON a.uid=u.invited_by
        WHERE u.verified_at IS NOT NULL AND NOT p.banned AND NOT a.banned
        AND NOT EXISTS (SELECT 1 FROM ledger WHERE kind='ref' AND ref=CAST(u.id AS TEXT))
        AND (?=0 OR (SELECT COUNT(*) FROM ledger WHERE uid=u.id AND kind='task')>=?)
    """

    def ref_preview(self, old, new):
        if new.required >= old.required:
            return 0
        return self.one(
            "SELECT COUNT(*) FROM (" + self.ELIGIBLE + ")", (new.required, new.required)
        )[0]

    def set_ref_terms(self, old, new, expected):
        if not (1 <= new.cents <= 99999999 and 0 <= new.required <= 999999):
            raise ValueError("Проверь сумму и количество заданий.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if old != self.ref_terms() or expected != self.ref_preview(old, new):
                raise ValueError("Условия или число начислений изменились. Проверь их ещё раз.")
            self.db.executemany(
                "UPDATE settings SET v=? WHERE k=?",
                [(str(new.cents), "ref_bonus"), (str(new.required), "ref_required")],
            )
            if expected:
                self.db.execute(
                    "INSERT INTO ledger(uid,kind,ref,amount) SELECT inviter,'ref',friend,? FROM ("
                    + self.ELIGIBLE
                    + ")",
                    (new.cents, new.required, new.required),
                )

    def _reward_inviter(self, uid, terms):
        eligible = self.one(self.ELIGIBLE + " AND u.id=?", (terms.required, terms.required, uid))
        if eligible:
            self._entry(eligible["inviter"], "ref", uid, terms.cents)
            return eligible["inviter"]
        return None

    def reward_at_entry(self, uid):
        if self.setting("ref_required") != "0":
            return None
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            terms = self.ref_terms()
            if terms.required == 0:
                return self._reward_inviter(uid, terms)
        return None

    # Каждая активация — одна запись в ledger. UNIQUE(uid,kind,ref) защищает от повторов.
    GIFTS = """
        SELECT g.*, (SELECT COUNT(*) FROM ledger WHERE kind='gift' AND ref=CAST(g.id AS TEXT)) AS used
        FROM gift_checks g
    """

    def gifts(self):
        return self.rows(self.GIFTS + " ORDER BY g.closed, (used>=g.capacity), g.id DESC").fetchall()

    def gift(self, key):
        return self.one(self.GIFTS + " WHERE g.id=?", (key,))

    def create_gift(self, actor, cents, capacity):
        if not (1 <= cents <= 99999999 and 1 <= capacity <= 999999):
            raise ValueError("Проверь сумму и число активаций.")
        with self.db:
            key = self.db.execute(
                "INSERT INTO gift_checks(code,creator,cents,capacity) VALUES (?,?,?,?)",
                (secrets.token_urlsafe(18), actor, cents, capacity),
            ).lastrowid
        return key

    def close_gift(self, key):
        with self.db:
            self.db.execute("UPDATE gift_checks SET closed=1 WHERE id=?", (key,))

    def redeem_gift(self, uid, code):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if not self.one(
                """SELECT 1 FROM users u JOIN people p ON p.uid=u.id
                   WHERE u.id=? AND u.verified_at IS NOT NULL AND NOT p.banned""",
                (uid,),
            ):
                raise ValueError("Сначала пройди проверку входа.")
            item = self.one(self.GIFTS + " WHERE g.code=?", (code,))
            if not item:
                raise ValueError("Чек не найден. Проверь ссылку.")
            if self.one(
                "SELECT 1 FROM ledger WHERE uid=? AND kind='gift' AND ref=?", (uid, str(item["id"]))
            ):
                raise ValueError("Ты уже получил награду по этому чеку.")
            if item["closed"]:
                raise ValueError("Администратор закрыл этот чек.")
            if item["used"] >= item["capacity"]:
                raise ValueError("Все активации этого чека уже разобрали.")
            self._entry(uid, "gift", item["id"], item["cents"])
            return item["cents"]

    def seen(self, uid, username):
        with self.db:
            self.db.execute(
                """INSERT INTO people(uid,username) VALUES(?,?)
                ON CONFLICT(uid) DO UPDATE SET username=excluded.username
                WHERE username<>excluded.username""",
                (uid, username or ""),
            )
        return self.person(uid)

    def person(self, uid):
        return self.one("SELECT * FROM people WHERE uid=?", (uid,))

    def flag(self, uid, col, value):
        if col not in ("hidden", "flyer_consent", "banned"):
            raise ValueError("Неизвестная настройка.")
        with self.db:
            self.db.execute(f"UPDATE people SET {col}=? WHERE uid=?", (int(value), uid))

    def wallet(self, uid):
        return self.one(
            """SELECT COALESCE(SUM(amount),0) AS balance,
           COALESCE(SUM(CASE WHEN kind IN ('task','ref') THEN amount ELSE 0 END),0) AS earned,
           COUNT(CASE WHEN kind='task' THEN 1 END) AS done,
           COUNT(CASE WHEN kind='ref' THEN 1 END) AS credited,
           (SELECT COUNT(*) FROM users WHERE invited_by=?) AS invited
           FROM ledger WHERE uid=?""",
            (uid, uid),
        )

    def overview(self):
        return self.one("""SELECT (SELECT COUNT(*) FROM users) AS users,
            (SELECT COALESCE(SUM(cents),0) FROM payouts WHERE state='paid') AS paid,
            (SELECT COUNT(*) FROM payouts WHERE state='pending') AS pending,
            (SELECT COUNT(*) FROM ledger WHERE kind='task') AS tasks,
            (SELECT COUNT(*) FROM ledger WHERE kind='ref') AS refs,
            (SELECT COALESCE(SUM(amount),0) FROM ledger) AS outstanding""")

    def leaders(self, metric, period):
        where, amount = {
            "balance": ("1", "SUM(l.amount)"),
            "refs": ("l.kind='ref'", "COUNT(*)"),
            "earned": ("l.kind IN ('ref','task')", "SUM(l.amount)"),
        }[metric]
        start = beginning("all" if metric == "balance" else period)
        return self.rows(
            f"""SELECT p.uid,p.username,p.hidden,{amount} AS score
            FROM people p JOIN ledger l ON p.uid=l.uid
            WHERE NOT p.banned AND l.created>=? AND {where}
            GROUP BY p.uid HAVING score>0 ORDER BY score DESC, p.uid LIMIT 10""",
            (start,),
        ).fetchall()

    def manual(self):
        return self.rows(
            "SELECT * FROM jobs WHERE src='manual' AND enabled>=0 ORDER BY id DESC"
        ).fetchall()

    def get_job(self, key):
        return self.one("SELECT * FROM jobs WHERE id=?", (key,))

    def add_manual(self, ch, cents):
        with self.db:
            self.db.execute(
                """INSERT INTO jobs(src,owner,resource,title,links,cents)
                VALUES('manual',0,?,?,?,?)
                ON CONFLICT(src,owner,resource) DO UPDATE SET
                title=excluded.title,links=excluded.links,cents=excluded.cents,enabled=1,updated=CURRENT_TIMESTAMP""",
                (str(ch.chat_id), ch.title, json.dumps([ch.url]), cents),
            )
            return self.one("SELECT * FROM jobs WHERE src='manual' AND resource=?", (str(ch.chat_id),))

    def switch_job(self, key, value):
        with self.db:
            self.db.execute(
                "UPDATE jobs SET enabled=? WHERE id=? AND src='manual' AND enabled>=0", (value, key)
            )

    def store_offers(self, uid, offers):
        cost = int(self.setting("flyer_price"))
        with self.db:
            for ref, title, links, signature in offers:
                # Не заменяем уже выданную подпись и цену, пока предложение активно.
                self.db.execute(
                    """INSERT OR IGNORE INTO jobs(src,owner,resource,title,links,signature,cents)
                    VALUES('flyer',?,?,?,?,?,?)""",
                    (uid, ref, title, json.dumps(links), signature, cost),
                )
                item = self.one(
                    "SELECT * FROM jobs WHERE src='flyer' AND owner=? AND resource=?", (uid, ref)
                )
                if item and item["enabled"] == 0:
                    self.db.execute(
                        """UPDATE OR IGNORE jobs SET enabled=1,signature=?,title=?,links=?,
                        cents=?,updated=CURRENT_TIMESTAMP WHERE id=? AND signature<>?
                        AND NOT EXISTS (SELECT 1 FROM ledger WHERE uid=? AND kind='task' AND ref=?)""",
                        (
                            signature,
                            title,
                            json.dumps(links),
                            cost,
                            item["id"],
                            signature,
                            uid,
                            str(item["id"]),
                        ),
                    )

    def restart_queue(self, uid):
        with self.db:
            self.db.execute("DELETE FROM task_skips WHERE uid=?", (uid,))

    def skip_job(self, uid, key):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO task_skips(uid,job) VALUES (?,?)", (uid, key))

    def next_job(self, uid, flyer):
        # Два независимых поиска по индексу offers. Сначала всегда свои задания.
        for src, owner in (("manual", 0), ("flyer", uid)):
            if src == "flyer" and not flyer:
                return None
            found = self.one(
                """
                SELECT j.* FROM jobs j
                WHERE j.owner=? AND j.src=? AND j.enabled=1
                AND NOT EXISTS (SELECT 1 FROM ledger
                                WHERE uid=? AND kind='task' AND ref=CAST(j.id AS TEXT))
                AND NOT EXISTS (SELECT 1 FROM task_skips WHERE uid=? AND job=j.id)
                ORDER BY j.id LIMIT 1
                """,
                (owner, src, uid, uid),
            )
            if found is not None:
                return found
        return None

    def has_task(self, uid, key):
        return bool(
            self.one("SELECT 1 FROM ledger WHERE uid=? AND kind='task' AND ref=?", (uid, str(key)))
        )

    def _entry(self, uid, kind, ref, cents):
        return self.db.execute(
            "INSERT INTO ledger(uid,kind,ref,amount) VALUES(?,?,?,?)", (uid, kind, str(ref), cents)
        )

    def complete(self, uid, key, quoted):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            j = self.get_job(key)
            if (
                not j
                or j["enabled"] != 1
                or j["owner"] not in (0, uid)
                or quoted != j["cents"]
                or self.has_task(uid, key)
                or self.person(uid)["banned"]
            ):
                return 0, None
            self._entry(uid, "task", key, quoted)
            if j["src"] == "flyer":
                self.dismiss_inside(uid, key)
            return quoted, self._reward_inviter(uid, self.ref_terms())

    def dismiss_inside(self, uid, key):
        self.db.execute("UPDATE jobs SET enabled=0 WHERE id=? AND src='flyer' AND owner=?", (key, uid))

    def adjust(self, uid, cents, token):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.wallet(uid)["balance"] + cents < 0:
                raise ValueError("Недостаточно средств для такого списания.")
            if self.one("SELECT 1 FROM ledger WHERE uid=? AND kind='admin' AND ref=?", (uid, token)):
                return False
            self._entry(uid, "admin", token, cents)
            return True

    def payouts(self, uid=None):
        if uid is None:
            return self.rows("SELECT * FROM payouts WHERE state='pending' ORDER BY id").fetchall()
        return self.rows(
            """SELECT * FROM payouts WHERE uid=? AND state IN ('pending','paid','rejected')
                          ORDER BY id DESC LIMIT 10""",
            (uid,),
        ).fetchall()

    def payout(self, key):
        return self.one("SELECT * FROM payouts WHERE id=?", (key,))

    def quote(self, uid, amount):
        if amount not in OPTIONS:
            raise ValueError("Выбери сумму из списка.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.one("SELECT 1 FROM payouts WHERE uid=? AND state='pending'", (uid,)):
                raise ValueError("У тебя уже есть заявка на рассмотрении.")
            if self.wallet(uid)["balance"] < amount * 100:
                raise ValueError("Недостаточно звёзд. Выполняй задания или приглашай друзей.")
            self.db.execute(
                "DELETE FROM payouts WHERE state='draft' AND (uid=? OR created<datetime('now','-1 day'))",
                (uid,),
            )
            token = secrets.token_hex(12)
            self.db.execute(
                "INSERT INTO payouts(uid,username,cents,ticket) VALUES(?,?,?,?)",
                (uid, self.person(uid)["username"], amount * 100, token),
            )
            return token

    def cancel_quote(self, uid):
        with self.db:
            self.db.execute("DELETE FROM payouts WHERE uid=? AND state='draft'", (uid,))

    def submit(self, uid, ticket):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.one(
                """SELECT * FROM payouts WHERE uid=? AND ticket=? AND state='draft'
                               AND created>=datetime('now','-10 minutes')""",
                (uid, ticket),
            )
            if not row or self.person(uid)["banned"]:
                raise ValueError("Заявка уже отправлена или устарела. Проверь историю.")
            if self.wallet(uid)["balance"] < row["cents"]:
                raise ValueError("Баланс изменился. Недостаточно звёзд.")
            self._entry(uid, "hold", row["id"], -row["cents"])
            self.db.execute(
                "UPDATE payouts SET state='pending',created=CURRENT_TIMESTAMP WHERE id=?", (row["id"],)
            )
            return self.payout(row["id"])

    def resolve(self, key, state):
        if state not in ("paid", "rejected"):
            raise ValueError("Неизвестный статус.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.payout(key)
            if not row or row["state"] != "pending":
                return None
            if state == "rejected":
                self._entry(row["uid"], "refund", key, row["cents"])
            self.db.execute(
                "UPDATE payouts SET state=?,resolved=CURRENT_TIMESTAMP WHERE id=?", (state, key)
            )
            return self.payout(key)


# Внешние сервисы. Ссылки проверяются до отправки кнопок в Telegram.


def safe_link(link):
    if not isinstance(link, str) or not 8 < len(link) <= 1200:
        return False
    if any(c.isspace() or ord(c) < 32 or c == "\x7f" for c in link):
        return False
    try:
        parts = urlsplit(link)
        return bool(parts.scheme == "https" and parts.hostname and "@" not in parts.netloc)
    except ValueError:
        return False


class FlyerUnavailable(Exception):
    pass


class Flyer:
    TYPES: ClassVar = {
        "start bot": "Запусти бота",
        "subscribe channel": "Подпишись на канал",
        "give boost": "Поддержи канал голосом",
        "follow link": "Перейди по ссылке",
        "perform action": "Выполни задание",
    }

    def __init__(self, key):
        self.key = key

    def request(self, method, **fields):
        if not self.key:
            raise FlyerUnavailable()
        conn = HTTPSConnection("api.flyerhubs.com", timeout=6)
        try:
            data = json.dumps(dict(key=self.key, **fields)).encode()
            conn.request("POST", "/" + method, body=data, headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise FlyerUnavailable()
            obj = json.loads(response.read(2_000_000))
            if not isinstance(obj, dict) or not obj or obj.get("error"):
                raise FlyerUnavailable()
            return obj
        except (OSError, HTTPException, ValueError, RecursionError):
            raise FlyerUnavailable() from None
        finally:
            conn.close()

    def offers(self, uid, lang):
        items = self.request("get_tasks", user_id=uid, language_code=lang or "ru", limit=5).get("result")
        if not isinstance(items, list):
            raise FlyerUnavailable()
        offers = []
        for t in items[:5]:
            if not isinstance(t, dict) or t.get("status") not in ("incomplete", "abort"):
                continue
            signature, links = t.get("signature"), t.get("links")
            if not isinstance(signature, str) or not 1 <= len(signature) <= 4096:
                continue
            if (
                not isinstance(links, list)
                or not 1 <= len(links) <= 6
                or not all(map(safe_link, links))
            ):
                continue
            action = str(t.get("task", ""))
            label = self.TYPES.get(action, "Выполни задание")
            name = t.get("name") or t.get("title") or ""
            title = label + (" · " + name[:60] if isinstance(name, str) and name else "")
            ref = str(t.get("task_id") or json.dumps(sorted(set(links))))
            offers.append((ref, title, links, signature))
        return offers

    def check(self, signature):
        result = self.request("check_task", signature=signature).get("result")
        if not isinstance(result, str):
            raise FlyerUnavailable()
        return result.strip().lower()


# Обязательные подписки Tgrass не создают оплачиваемых заданий.


class TgrassUnavailable(Exception):
    """Сообщение для администратора без ключа и содержимого ответа сервиса."""


class Tgrass:
    ACTIONS: ClassVar = {
        "bot": "Запустить бота",
        "channel": "Подписаться",
        "folder": "Открыть папку",
        "resource": "Перейти",
    }

    def __init__(self, key):
        self.key = key

    def request(self, sender):
        if not self.key or self.key == os.getenv("BOT_TOKEN", "").strip():
            raise TgrassUnavailable("Проверь TGRASS_API_KEY. Нужен ключ из @tgrassbot.")
        body = {
            "tg_user_id": sender["id"],
            "is_premium": sender.get("is_premium") is True,
            "lang": sender.get("language_code") or "ru",
        }
        conn = HTTPSConnection("tgrass.space", timeout=5)
        try:
            conn.request(
                "POST",
                "/offers",
                body=json.dumps(body).encode(),
                headers={"Auth": self.key, "Content-Type": "application/json"},
            )
            response = conn.getresponse()
            if response.status in (401, 403):
                raise TgrassUnavailable("Tgrass отклонил ключ. Проверь TGRASS_API_KEY в Railway.")
            if response.status != 200:
                raise TgrassUnavailable(f"Tgrass вернул ошибку HTTP {response.status}.")
            return json.loads(response.read(1_000_000))
        except (OSError, HTTPException, ValueError, RecursionError):
            raise TgrassUnavailable("Не удалось получить ответ Tgrass. Попробуй позже.") from None
        finally:
            conn.close()

    def pending(self, sender):
        data = self.request(sender)
        if not isinstance(data, dict) or data.get("error"):
            raise TgrassUnavailable("Ошибка ответа Tgrass. Проверь подключение и ключ.")
        status = data.get("status")
        if status in ("ok", "no_offers"):
            return []
        if status != "not_ok" or not isinstance(data.get("offers"), list):
            raise TgrassUnavailable("Не удалось определить статус подписок Tgrass.")
        links = {}
        for item in data["offers"]:
            if not isinstance(item, dict) or item.get("subscribed") is True:
                continue
            url = item.get("link")
            if not safe_link(url) or url in links:
                continue
            action = self.ACTIONS.get(str(item.get("type")), "Открыть")
            name = item.get("name")
            title = " ".join(name.split())[:40] if isinstance(name, str) else ""
            links[url] = action + (" · " + title if title else f" №{len(links) + 1}")
        if not links:
            raise TgrassUnavailable("Tgrass требует подписку, но не вернул доступных ссылок.")
        return [(label, url) for url, label in links.items()]


# Рассылки. Один процесс бота и один фоновый отправитель на базу SQLite.


def mail_post(api, uid, post):
    """Предпросмотр и рассылка используют одни и те же параметры Telegram."""
    params = {"chat_id": uid}
    if post.get("buttons"):
        params["reply_markup"] = {"inline_keyboard": post["buttons"]}
    if post.get("photo"):
        params["photo"] = post["photo"]
        if post["text"]:
            params["caption"] = post["text"]
            if post.get("entities"):
                params["caption_entities"] = post["entities"]
        return api("sendPhoto", **params)
    params["text"] = post["text"]
    if post.get("entities"):
        params["entities"] = post["entities"]
    params["link_preview_options"] = {"is_disabled": True}
    return api("sendMessage", **params)


def mail_status(job):
    name = {
        "running": "идёт отправка",
        "stopping": "остановка",
        "stopped": "остановлена",
        "done": "завершена",
    }[job["status"]]
    left = job["total"] - sum(job[k] for k in ("sent", "failed", "unknown", "skipped"))
    text = (
        f"📣 Рассылка №{job['id']} · {name}\n\n"
        f"Получателей — {job['total']}\n"
        f"✅ Отправлено — {job['sent']}\n"
        f"Не удалось отправить — {job['failed']}\n"
        f"Без подтверждения Telegram — {job['unknown']}\n"
        f"Пропущено — {job['skipped']}"
    )
    if left:
        text += f"\nОсталось — {left}"
    return text


class MailQueue:
    def __init__(self, db):
        self.db = db
        db.executescript("""
            CREATE TABLE IF NOT EXISTS mail_jobs(
                id INTEGER PRIMARY KEY AUTOINCREMENT, actor INTEGER NOT NULL,
                status TEXT NOT NULL, content TEXT, total INTEGER NOT NULL,
                sent INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,
                unknown INTEGER NOT NULL DEFAULT 0, skipped INTEGER NOT NULL DEFAULT 0,
                retry_at REAL NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS mail_queue(
                uid INTEGER PRIMARY KEY, in_flight INTEGER NOT NULL DEFAULT 0,
                retries INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS mail_sending ON mail_queue(uid) WHERE in_flight=1;
        """)

    def latest(self):
        cur = self.db.cursor()
        cur.row_factory = sqlite3.Row
        return cur.execute("SELECT * FROM mail_jobs ORDER BY id DESC LIMIT 1").fetchone()

    def audience(self):
        return self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def enqueue(self, actor, post):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            last = self.latest()
            if last and last["status"] in ("running", "stopping"):
                raise ValueError("Уже идёт рассылка. Дождись её окончания.")
            total = self.db.execute("INSERT INTO mail_queue(uid) SELECT id FROM users").rowcount
            if not total:
                raise ValueError("Пока нет получателей.")
            self.db.execute(
                "INSERT INTO mail_jobs(actor,status,content,total) VALUES (?,'running',?,?)",
                (actor, json.dumps(post, ensure_ascii=False), total),
            )
            return self.latest()

    def stop(self, key):
        with self.db:
            self.db.execute(
                "UPDATE mail_jobs SET status='stopping' WHERE id=? AND status='running'", (key,)
            )

    def step(self, api, admins):
        job = self.latest()
        if not job or job["status"] in ("done", "stopped"):
            return 1
        if job["status"] == "running" and job["actor"] in admins and job["retry_at"] > time.time():
            return 1
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            job = self.latest()
            key = job["id"]
            # После рестарта не дублируем отправку с неизвестным результатом.
            unclear = self.db.execute("DELETE FROM mail_queue WHERE in_flight=1").rowcount
            if unclear:
                self.db.execute("UPDATE mail_jobs SET unknown=unknown+? WHERE id=?", (unclear, key))
            stopping = job["status"] == "stopping" or job["actor"] not in admins
            target = self.db.execute("SELECT uid,retries FROM mail_queue ORDER BY uid LIMIT 1").fetchone()
            if stopping or not target:
                skipped = self.db.execute("DELETE FROM mail_queue").rowcount
                self.db.execute(
                    "UPDATE mail_jobs SET status=?, skipped=skipped+?, content=NULL WHERE id=?",
                    ("stopped" if stopping else "done", skipped, key),
                )
                report = self.latest()
            else:
                uid, retries = target
                if not self.db.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
                    self.db.execute("DELETE FROM mail_queue WHERE uid=?", (uid,))
                    self.db.execute("UPDATE mail_jobs SET skipped=skipped+1 WHERE id=?", (key,))
                    return 0.01
                self.db.execute("UPDATE mail_queue SET in_flight=1 WHERE uid=?", (uid,))
                report = None

        # Сетевые запросы не удерживают блокировку базы и не мешают основному боту.
        if report:
            if report["actor"] in admins:
                try:
                    api("sendMessage", chat_id=report["actor"], text=mail_status(report))
                except ApiError as exc:
                    log.warning("Отчёт доступен в админ-панели. %s", exc)
            return 1
        result, retry_at = "sent", 0
        try:
            mail_post(api, uid, json.loads(job["content"]))
        except ApiError as exc:
            if exc.code == 429:
                retry_at = time.time() + max(1, exc.retry_after)
                if retries < 4:
                    with self.db:
                        self.db.execute(
                            "UPDATE mail_queue SET in_flight=0,retries=retries+1 WHERE uid=?", (uid,)
                        )
                        self.db.execute("UPDATE mail_jobs SET retry_at=? WHERE id=?", (retry_at, key))
                    return 1
            if not exc.code or exc.code >= 500:
                result, retry_at = "unknown", time.time() + 3
            else:
                result = "failed"
                if exc.code in (401, 404):
                    self.stop(key)
        with self.db:
            self.db.execute("DELETE FROM mail_queue WHERE uid=?", (uid,))
            self.db.execute(
                f"UPDATE mail_jobs SET {result}={result}+1, retry_at=? WHERE id=?", (retry_at, key)
            )
        return 0.06


def run_mailer(path, token, admins, stop):
    db = sqlite3.connect(path, timeout=10)
    try:
        queue = MailQueue(db)
        api = Telegram(token)
        while not stop.is_set():
            try:
                delay = queue.step(api, admins)
            except sqlite3.Error as exc:
                log.warning("Рассылка ждёт доступа к базе. %s", exc)
                delay = 2
            stop.wait(delay)
    finally:
        db.close()


# Пользовательские экраны PopaGifts.

BACK = [[button("Назад", "home")]]
STATUS = {"paid": "выплачено", "rejected": "возвращено", "pending": "на проверке"}


def payout_title(cents):
    if cents == PREMIUM * 100:
        return f"Telegram Premium — {PREMIUM} ⭐"
    return f"{cents // 100} ⭐"


def user_label(username):
    return "@" + escape(username) if username else "без @ника"


class Menu:
    def __init__(self, bot):
        self.bot, self.e = bot, bot.eco

    def handle(self, uid, mid, action, sender, code):
        def send(text, rows=BACK):
            self.bot.screen(uid, mid, text, rows)

        e = self.e
        p, w = e.person(uid), e.wallet(uid)
        terms = e.ref_terms()
        amount = stars(w["balance"])
        url = f"https://t.me/{self.bot.username}?start={code}"
        if action == "invite":
            share = "https://t.me/share/url?" + urlencode({"url": url, "text": "Заходи в PopaGifts!"})
            send(
                "🔗 <b>Рефералы · PopaGifts</b>\n\n"
                f"За приглашённого друга — <b>{terms.reward}</b>.\n"
                "Друг должен впервые запустить бота по твоей ссылке и "
                f"<b>{terms.condition}</b>.\n\n"
                f"🔗 Твоя ссылка\n{url}\n\n"
                f"👥 Всего приглашено — {w['invited']}\n✅ Засчитано — {w['credited']}\n\n"
                f"💰 Баланс — <b>{amount} ⭐</b>\n\n"
                "⚠️ Награда за каждого друга начисляется один раз.",
                [
                    [link_button("Поделиться", share)],
                    [{"text": "Скопировать ссылку", "copy_text": {"text": url}}],
                ]
                + BACK,
            )
        elif action == "profile":
            name = (
                user_label(p["username"])
                if p["username"]
                else escape(sender.get("first_name") or "Участник")
            )
            send(
                f"🪪 <b>Профиль</b>\n\nНик — {name}\n\n"
                f"👥 Друзей приглашено — {w['invited']}\n"
                f"🏆 Заработано — {stars(w['earned'])} ⭐\n"
                f"💰 Баланс — <b>{amount} ⭐</b>\n"
                f"ID — <code>{uid}</code>\nЗаданий выполнено — {w['done']}",
                [[button("⚙️ Настройки", "prefs")]] + BACK,
            )
        elif action == "info":
            overview = e.overview()
            send(
                f"ℹ️ <b>Информация · PopaGifts</b>\n\n💫 Старт бота — {e.setting('start')}\n\n"
                f"👥 Всего пользователей — {overview['users']}\n\n"
                f"💰 Всего выплачено — {stars(overview['paid'])} ⭐",
                [
                    [button("💰 Топ по балансу", "top:balance:all")],
                    [
                        button("👥 Топ по рефералам", "top:refs:all"),
                        button("🏆 Топ по заработку", "top:earned:all"),
                    ],
                ]
                + BACK,
            )
        elif match := re.fullmatch(r"top:(balance|refs|earned):(day|week|all)", action):
            self.top(send, uid, match[1], match[2])
        elif action == "help":
            send(
                "❗ <b>Инструкция · PopaGifts</b>\n\n"
                "<b>Как заработать?</b>\nНажми «Заработать звезды». Открой задание, выполни его и нажми «Проверить». "
                "Следующее задание откроется автоматически. Сначала идут задания PopaGifts, потом Flyer. "
                "Пропущенные задания вернутся при новом входе. "
                "Обязательные подписки для входа не входят в число заданий.\n\n"
                "<b>Как активировать чек?</b>\nОткрой ссылку чека и нажми «Запустить». "
                "После проверки подписок звёзды попадут на баланс бота. Каждый чек доступен один раз, "
                "пока есть свободные активации. Чеки не засчитываются как задания.\n\n"
                f"<b>Как получить {terms.reward} за друга?</b>\nОткрой «Рефералы» и поделись ссылкой. "
                f"Друг должен впервые запустить бота по этой ссылке и {terms.condition}.\n\n"
                "<b>Почему баланс уменьшился, а выплаты нет?</b>\n"
                "При подтверждении заявки сумма резервируется. Её статус виден в разделе «Вывод». "
                "Администратор выполняет заявки вручную. При отказе звёзды вернутся на баланс.\n\n"
                "⭐ — внутренние баллы PopaGifts.",
                [[button("⚙️ Настройки", "prefs")]] + BACK,
            )
        elif action in ("prefs", "hide", "unhide", "flyeroff", "flyeron"):
            if action in ("hide", "unhide"):
                e.flag(uid, "hidden", action == "hide")
            if action in ("flyeroff", "flyeron"):
                e.flag(uid, "flyer_consent", action == "flyeron")
            p = e.person(uid)
            rows = [
                [
                    button(
                        "Показывать ник" if p["hidden"] else "Скрыть ник в топе",
                        "unhide" if p["hidden"] else "hide",
                    )
                ]
            ]
            if self.bot.flyer.key:
                active = p["flyer_consent"] != 0
                rows.append(
                    [
                        button(
                            "Отключить Flyer" if active else "Разрешить Flyer",
                            "flyeroff" if active else "flyeron",
                        )
                    ]
                )
            notice = ""
            if self.bot.tgrass_active:
                notice = (
                    "\n\nДля проверки обязательных подписок Tgrass получает твой Telegram ID, "
                    "код языка и статус Telegram Premium."
                )
            send(
                "⚙️ <b>Настройки</b>\n\nДля учёта заданий, рефералов и заявок бот сохраняет Telegram ID, "
                "@ник, историю действий и баланс. В топе можно скрыть ник. "
                "При загрузке заданий Flyer получает твой Telegram ID и код языка "
                "для подбора заданий. Выполнения проверяются по выданному сервисом коду." + notice,
                rows + BACK,
            )
        elif action == "withdraw" or action == "history" or action.startswith(("cash:", "sendcash:")):
            self.cash(send, uid, action, p, w)
        elif action in ("earn", "optin", "localonly", "refresh") or action.startswith(
            ("jobs:", "job:", "done:", "skip:")
        ):
            self.tasks(send, uid, action, sender, p)
        else:
            rows = [
                [button("Заработать звезды", "earn", "primary")],
                [button("Рефералы", "invite"), button("Профиль", "profile")],
                [button("Вывод", "withdraw"), button("Статистика", "info")],
                [button("Инструкция", "help")],
            ]
            if uid in self.bot.admins:
                rows.append([button("🛠 Админ-панель", "admin")])
            send(
                f"<b>PopaGifts</b>\n\n🔗 Получи личную ссылку — жми «Рефералы».\n\n👥 {terms.summary()}",
                rows,
            )

    def top(self, send, uid, metric, period):
        periods = {"day": "Сегодня", "week": "Неделя", "all": "Всё время"}
        labels = {"balance": "💰 Баланс", "refs": "👥 Рефералы", "earned": "🏆 Заработок"}
        titles = {
            "balance": "💰 Топ по балансу",
            "refs": "👥 Топ по рефералам",
            "earned": "🏆 Топ по заработку",
        }
        title = titles[metric]
        rows = []
        if metric != "balance":
            title += " · " + periods[period].lower()
            rows.append(
                [
                    button(v + (" ✓" if k == period else ""), f"top:{metric}:{k}")
                    for k, v in periods.items()
                ]
            )
        rows.append(
            [button(v + (" ✓" if k == metric else ""), f"top:{k}:{period}") for k, v in labels.items()]
        )
        ranking = self.e.leaders(metric, period)
        lines = [f"<b>{title}</b>", ""]
        place = None
        for i, row in enumerate(ranking, 1):
            if row["uid"] == uid:
                place = i
            name = "Участник" if row["hidden"] or not row["username"] else user_label(row["username"])
            score = str(row["score"]) if metric == "refs" else stars(row["score"]) + " ⭐"
            prefix = ["🥇", "🥈", "🥉"][i - 1] if i <= 3 else f"{i}."
            lines.append(f"{prefix} {name} — {score}")
        if not ranking:
            lines.append("Пока нет результатов.")
        lines += ["", f"Твоё место — {place}." if place else "⚠️ Тебя в этом топе пока нет."]
        send("\n".join(lines), rows + [[button("Назад", "info")]])

    def cash(self, send, uid, action, p, w):
        e = self.e
        back = [[button("Назад", "withdraw")]]
        if action == "history":
            lines = ["<b>Мои заявки</b>", ""]
            for item in e.payouts(uid):
                lines.append(f"№{item['id']} · {payout_title(item['cents'])} · {STATUS[item['state']]}")
            send("\n".join(lines) if len(lines) > 2 else "Заявок пока нет.", back)
            return
        if action == "withdraw":
            rows = [
                [button(str(n), f"cash:{n}") for n in PAYOUTS],
                [button(payout_title(PREMIUM * 100), f"cash:{PREMIUM}", "success")],
            ]
            if e.payouts(uid):
                rows.append([button("Мои заявки", "history")])
            send(
                f"💫 <b>Вывод звезд</b>\n\nБаланс — <b>{stars(w['balance'])} ⭐</b>\n\n"
                "Суммы — 15, 25, 50, 100.\n\n"
                "Ориентир — от 5 минут до 24 часов. Заявки обрабатывает администратор вручную.\n\n"
                "Выбери вариант или напиши сумму.",
                rows + BACK,
            )
            return
        try:
            if action.startswith("cash:"):
                if action[5:] not in map(str, OPTIONS):
                    raise ValueError("Выбери сумму из списка.")
                n = int(action[5:])
                ticket = e.quote(uid, n)
                send(
                    f"<b>Подтверди заявку</b>\n\n{payout_title(n * 100)}\n"
                    f"Получатель — {user_label(p['username'])} · <code>{uid}</code>\n\n"
                    f"Зарезервируем {n} ⭐ с твоего внутреннего баланса. При отказе вернём их.",
                    [
                        [button("Подтвердить", "sendcash:" + ticket, "success")],
                        [button("Отмена", "withdraw")],
                    ],
                )
                return
            item = e.submit(uid, action.partition(":")[2])
        except ValueError as err:
            send(escape(str(err)), [[button("Мои заявки", "history")]] + back)
            return
        for admin in self.bot.admins:
            self.bot.notify(
                admin,
                f"💸 <b>Новая заявка №{item['id']}</b>\n"
                f"{payout_title(item['cents'])} · {user_label(item['username'])}\nID — <code>{uid}</code>",
                [[button("Рассмотреть", f"mgr:view:{item['id']}")]],
            )
        send(
            f"✅ Заявка №{item['id']} отправлена администратору.\n\n"
            "Сумма зарезервирована. О ходе заявки можно узнать в разделе «Вывод».",
            [[button("Мои заявки", "history")]] + BACK,
        )

    def tasks(self, send, uid, action, sender, p):
        """Каждое действие открывает одну карточку в том же сообщении."""
        e, flyer = self.e, self.bot.flyer
        enabled = bool(flyer.key and e.setting("flyer_on") == "1")
        # Кнопки в старом, уже отправленном сообщении продолжают работать.
        if action in ("optin", "localonly"):
            e.flag(uid, "flyer_consent", action == "optin")
            p = e.person(uid)
        allow = enabled and p["flyer_consent"] != 0
        if action in ("earn", "optin", "localonly"):
            e.restart_queue(uid)

        note = ""
        job = e.next_job(uid, allow)
        event = re.fullmatch(r"(done|skip):([0-9]{1,18})(?::([0-9]{1,10}))?", action)
        if event:
            cmd, key = event[1], int(event[2])
            # Старое нажатие никогда не проверяет и не пропускает следующую карточку.
            if job is None or job["id"] != key:
                if job is not None:
                    self.task_card(send, job)
                    return
                if e.has_task(uid, key):
                    send(
                        "✅ Награда уже начислена.\n\nЗаданий пока нет — загляни позже.",
                        [[button("↻ Обновить", "refresh")]] + BACK,
                    )
                    return
            elif cmd == "skip":
                e.skip_job(uid, key)
                job = e.next_job(uid, allow)
            elif event[3] != str(job["cents"]):
                self.task_card(
                    send, job, "Условия изменились. Проверь сумму и нажми «Проверить» ещё раз.\n\n"
                )
                return
            else:
                try:
                    if job["src"] == "manual":
                        ok = self.bot.subscribed(int(job["resource"]), uid)
                    else:
                        ok = flyer.check(job["signature"]) in ("complete", "completed")
                except (ApiError, FlyerUnavailable):
                    self.task_card(send, job, "Не удалось проверить задание. Попробуй ещё раз.\n\n")
                    return
                if not ok:
                    self.task_card(
                        send, job, "Пока нет подтверждения. Выполни задание и проверь ещё раз.\n\n"
                    )
                    return
                credit, inviter = e.complete(uid, key, job["cents"])
                if credit:
                    note = (
                        f"✅ <b>Начислено {stars(credit)} ⭐</b> · "
                        f"Баланс {stars(e.wallet(uid)['balance'])} ⭐\n\n"
                    )
                    if inviter:
                        self.bot.notify_referral(inviter, uid)
                job = e.next_job(uid, allow)

        # Пока есть задания владельца или сохранённые предложения, сеть не нужна.
        if job is None and allow:
            try:
                e.store_offers(uid, flyer.offers(uid, sender.get("language_code")))
                job = e.next_job(uid, True)
            except FlyerUnavailable:
                send(
                    note + "Задания Flyer сейчас недоступны. Попробуй обновить позже.",
                    [[button("↻ Обновить", "refresh")]] + BACK,
                )
                return
        if job is not None:
            self.task_card(send, job, note)
            return
        empty = "😴 Заданий пока нет — загляни позже."
        if enabled and not allow:
            empty += "\n\nТы отключил задания Flyer. Включить их можно в разделе «Профиль → Настройки»."
        send(note + empty, [[button("↻ Обновить", "refresh")]] + BACK)

    @staticmethod
    def task_card(send, job, note=""):
        links = json.loads(job["links"])
        local = job["src"] == "manual"
        task = ("Подпишись на канал " if local else "") + escape(job["title"])
        rows = []
        for i, url in enumerate(links, 1):
            label = "Подписаться" if local else ("Открыть" if len(links) == 1 else f"Открыть {i}")
            rows.append([dict(link_button(label, url), style="primary")])
        key = job["id"]
        rows.append([button("Проверить", f"done:{key}:{job['cents']}", "success")])
        rows.append([button("Пропустить", f"skip:{key}"), button("Назад", "home")])
        send(
            f"{note}<b>{task}</b>\n\nНаграда — <b>{stars(job['cents'])} ⭐</b>\n"
            "После выполнения нажми «Проверить».",
            rows,
        )


# В рассылку можно вставлять только переходы к пользовательским экранам.
MAIL_SECTIONS = {
    "earn": "Задания",
    "invite": "Рефералы",
    "profile": "Профиль",
    "withdraw": "Вывод",
    "info": "Статистика",
    "help": "Инструкция",
    "home": "Главное меню",
}
MAIL_ALIASES = {
    **{label.casefold(): key for key, label in MAIL_SECTIONS.items()},
    **{key: key for key in MAIL_SECTIONS},
    "tasks": "earn",
    "заработать звезды": "earn",
    "заработать звёзды": "earn",
    "referrals": "invite",
    "refs": "invite",
    "stats": "info",
    "top": "info",
    "start": "home",
    "меню": "home",
}


def mail_buttons(text, previous=()):
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split("|", 1) if "|" in line else re.split(r"\s+[—–-]\s+", line.strip(), maxsplit=1)
        target = MAIL_ALIASES.get(parts[-1].strip().casefold().removeprefix("/"))
        if target:
            title = parts[0].strip() if len(parts) == 2 else MAIL_SECTIONS[target]
            if not title:
                raise ValueError("Укажи подпись кнопки перед |.")
            rows.append([button(title, "open:" + target)])
            continue
        if len(parts) != 2 or not parts[0].strip():
            raise ValueError("Укажи раздел или напиши название и ссылку через |.")
        title, url = (part.strip() for part in parts)
        if re.fullmatch(r"@[a-zA-Z0-9_]{4,32}", url):
            url = "https://t.me/" + url[1:]
        elif url.startswith("t.me/"):
            url = "https://" + url
        if not safe_link(url):
            raise ValueError("Проверь название раздела, ссылку https:// или @ник.")
        rows.append([link_button(title, url)])
    if not rows:
        raise ValueError("Выбери разделы, пришли ссылки или нажми «Без кнопок».")
    # Явно заданная подпись заменяет стандартную кнопку того же раздела.
    targets = {row[0].get("callback_data") for row in rows}
    keep = [row for row in previous if "callback_data" in row[0] and row[0]["callback_data"] not in targets]
    return keep + rows


def mail_content(msg):
    if msg.get("media_group_id"):
        raise ValueError("Пришли одно фото отдельным сообщением, без альбома.")
    photo = msg.get("photo")
    if photo:
        file_id = max(photo, key=lambda p: p.get("width", 0) * p.get("height", 0))["file_id"]
        text, entities = msg.get("caption", ""), msg.get("caption_entities", [])
    else:
        file_id = None
        text, entities = msg.get("text", ""), msg.get("entities", [])
        if not text.strip():
            raise ValueError("Пришли текст или одно фото. При загрузке фото выбери отправку как изображение.")
    if len(text) > (1024 if photo else 4096):
        limit = "подпись до 1024" if photo else "текст до 4096"
        raise ValueError(f"Сократи {limit} символов.")
    return {"text": text, "entities": entities, "photo": file_id, "buttons": []}


class MailingPanel:
    MAIL_BACK = [[button("‹ Админ-панель", "admin")]]

    def mail_page(self, send):
        self.reset()
        queue = self.bot.mail
        job = queue.latest()
        if job and job["status"] in ("running", "stopping"):
            rows = [[button("Обновить", "mgr:mail")]]
            if job["status"] == "running":
                rows.append([button("Остановить", f"mgr:mail:stop:{job['id']}", "danger")])
            send(mail_status(job), rows + self.MAIL_BACK)
            return
        previous = "\n\n" + mail_status(job) if job else ""
        self.start_step("mail_post")
        send(
            f"📣 <b>Рассылка</b> · Получателей — {queue.audience()}\n\n"
            "Пришли текст или одно фото с подписью. Подпись можно добавить и следующим шагом. "
            "Затем добавь кнопки и проверь, как выглядит сообщение. "
            "Отправка начнётся только после подтверждения." + previous,
            self.MAIL_BACK,
        )

    def ask_buttons(self, post, send, error=""):
        self.start_step("mail_buttons", post)
        selected = {row[0].get("callback_data") for row in post["buttons"]}
        choices = [
            button(
                ("✅ " if "open:" + target in selected else "＋ ") + title,
                f"mgr:mail:pick:{target}:{self.nonce}",
            )
            for target, title in MAIL_SECTIONS.items()
        ]
        rows = [choices[i : i + 2] for i in range(0, len(choices), 2)]
        if post["buttons"]:
            rows.append([button("Предпросмотр", "mgr:mail:keep:" + self.nonce, "success")])
        rows.append([button("Без кнопок", "mgr:mail:skip:" + self.nonce)])
        if post["photo"]:
            rows.append([button("✏️ Изменить подпись", "mgr:mail:caption:" + self.nonce)])
        send(
            (f"⚠️ {escape(error)}\n\n" if error else "") +
            "🔗 <b>Кнопки под сообщением</b>\n\n"
            "Выбери разделы ниже и нажми «Предпросмотр». Повторное нажатие уберёт раздел.\n\n"
            "Для своих подписей и ссылок пришли список одним сообщением, по кнопке на строку.\n\n"
            "<code>Заработать ⭐ | Задания\n"
            "Пригласить друга | Рефералы\n"
            "Наш канал | https://t.me/example</code>\n\n"
            "Новый список заменит старые ссылки. Выбранные разделы сохранятся.",
            rows + [[button("Отмена", "admin")]],
        )

    def preview_mail(self, post):
        try:
            mail_post(self.bot.api, self.actor, post)
        except ApiError as exc:
            if exc.code == 429:
                msg = f"Подожди {max(1, exc.retry_after)} сек. и повтори предпросмотр."
            else:
                msg = "Не удалось показать пост. Проверь фото, текст и ссылки."
            self.start_step("mail_buttons", post)
            self.bot.screen(
                self.actor,
                None,
                "⚠️ " + msg + " Рассылка не запущена.",
                [
                    [button("Повторить предпросмотр", "mgr:mail:keep:" + self.nonce)],
                    [button("Изменить кнопки", "mgr:mail:buttons:" + self.nonce)],
                    [button("Начать заново", "mgr:mail"), button("Отмена", "admin")],
                ],
            )
            return
        self.start_step("mail_review", post)
        count = self.bot.mail.audience()
        rows = []
        if count:
            rows.append([button("📣 Отправить всем", "mgr:mail:send:" + self.nonce, "success")])
        rows.append([button("Изменить кнопки", "mgr:mail:buttons:" + self.nonce)])
        if post["photo"]:
            rows.append([button("Изменить подпись", "mgr:mail:caption:" + self.nonce)])
        rows.append([button("Заменить пост", "mgr:mail"), button("Отмена", "admin")])
        self.bot.screen(
            self.actor,
            None,
            "👆 <b>Предпросмотр</b>\n\n"
            f"Получателей сейчас — <b>{count}</b>. В список входят все пользователи бота, "
            "включая тех, кто в бане или раньше отключал рассылки. "
            "После запуска можно остановить оставшиеся отправки.",
            rows,
        )

    def mail_manager(self, action, msg, send):
        if action == "mgr:mail":
            self.mail_page(send)
            return
        if m := re.fullmatch(r"mgr:mail:(stop|confirm):([0-9]{1,18})", action):
            key = int(m[2])
            if m[1] == "stop":
                send(
                    f"Остановить рассылку №{key}? Уже отправленные сообщения останутся у получателей.",
                    [
                        [
                            button("Остановить", f"mgr:mail:confirm:{key}", "danger"),
                            button("Отмена", "mgr:mail"),
                        ]
                    ],
                )
            else:
                self.bot.mail.stop(key)
                self.mail_page(send)
            return
        stale = [[button("Открыть рассылку", "mgr:mail")]]
        if (self.step or "").startswith("mail_") and time.monotonic() >= self.expires:
            self.reset()
        if not (self.step or "").startswith("mail_"):
            send("Этот черновик уже недоступен.", stale)
            return
        post = self.draft
        if action == "mgr:input":
            try:
                if self.step == "mail_post":
                    self.ask_buttons(mail_content(msg), send)
                elif self.step == "mail_buttons":
                    rows = mail_buttons(msg.get("text", ""), post["buttons"])
                    self.preview_mail(dict(post, buttons=rows))
                elif self.step == "mail_caption":
                    caption = msg.get("text", "")
                    if not caption.strip() or len(caption) > 1024:
                        raise ValueError("Пришли текст подписи длиной от 1 до 1024 символов.")
                    self.ask_buttons(dict(post, text=caption, entities=msg.get("entities", [])), send)
                else:
                    send("Проверь предпросмотр и нажми кнопку под ним.", [[button("Отмена", "admin")]])
            except ValueError as exc:
                if self.step == "mail_buttons":
                    self.ask_buttons(post, send, str(exc))
                else:
                    send(escape(str(exc)), [[button("Отмена", "admin")]])
            return
        if pick := re.fullmatch(r"mgr:mail:pick:([a-z]+):([0-9a-f]{12})", action):
            target = pick[1]
            if self.step != "mail_buttons" or pick[2] != self.nonce or target not in MAIL_SECTIONS:
                send("Кнопка устарела. Используй последний список разделов.", stale)
                return
            data = "open:" + target
            rows = [row for row in post["buttons"] if row[0].get("callback_data") != data]
            if len(rows) == len(post["buttons"]):
                rows.append([button(MAIL_SECTIONS[target], data)])
            self.ask_buttons(dict(post, buttons=rows), send)
            return
        match = re.fullmatch(r"mgr:mail:(skip|keep|buttons|caption|clear|send):([0-9a-f]{12})", action)
        if not match or match[2] != self.nonce or post is None:
            send("Кнопка устарела. Используй последний предпросмотр.", stale)
            return
        cmd = match[1]
        if cmd == "send" and self.step == "mail_review":
            try:
                self.bot.mail.enqueue(self.actor, post)
            except ValueError as exc:
                send(escape(str(exc)), stale)
                return
            self.mail_page(send)
        elif cmd in ("skip", "keep") and self.step == "mail_buttons":
            self.preview_mail(post if cmd == "keep" else dict(post, buttons=[]))
        elif cmd == "buttons":
            self.ask_buttons(post, send)
        elif cmd == "caption" and post["photo"]:
            self.start_step("mail_caption", post)
            send(
                "Пришли новую подпись к фото одним текстовым сообщением.",
                [[button("Убрать подпись", "mgr:mail:clear:" + self.nonce)], [button("Отмена", "admin")]],
            )
        elif cmd == "clear" and self.step == "mail_caption":
            self.ask_buttons(dict(post, text="", entities=[]), send)
        else:
            send("Эта кнопка уже недоступна.", stale)


# Настройка спонсорских заданий, проверка заявок и балансов.


class Manager:
    def gift_list(self, page, send):
        items, arrows = page_of(self.bot.eco.gifts(), page, "mgr:gifts")
        rows = [[button("➕ Создать чек", "mgr:gift_new", "success")]]
        for item in items:
            used, limit = item["used"], item["capacity"]
            state = "🔴" if item["closed"] else "✅" if used >= limit else "🟢"
            label = f"{state} №{item['id']} · {stars(item['cents'])} ⭐ · {used}/{limit}"
            rows.append([button(label, f"mgr:gift:{item['id']}")])
        send(
            "🧾 <b>Чеки · PopaGifts</b>\n\n"
            "Создай чек и поделись ссылкой. Каждый участник может получить награду "
            "один раз после проверки подписок. Звёзды зачисляются на баланс в боте.\n\n"
            "🟢 Активен · ✅ Разобран · 🔴 Закрыт",
            rows + arrows + [[button("‹ Админ-панель", "admin")]],
        )

    def gift_card(self, key, send, action="gift"):
        e = self.bot.eco
        item = e.gift(key)
        back = [[button("‹ Чеки", "mgr:gifts")]]
        if not item:
            send("Чек не найден.", back)
            return
        if action == "gift_stop":
            send(
                f"Закрыть чек №{key}? Никто больше не сможет получить звёзды по этой ссылке. "
                "Уже начисленные награды сохранятся.",
                [
                    [
                        button("Закрыть чек", f"mgr:gift_close:{key}", "danger"),
                        button("Отмена", f"mgr:gift:{key}"),
                    ]
                ],
            )
            return
        if action == "gift_close":
            e.close_gift(key)
            item = e.gift(key)
        used, limit, cents = item["used"], item["capacity"], item["cents"]
        state = "🔴 Закрыт" if item["closed"] else "✅ Разобран" if used >= limit else "🟢 Активен"
        text = (
            f"🧾 <b>Чек №{key}</b> · {state}\n\n"
            f"На человека — <b>{stars(cents)} ⭐</b>\n"
            f"Активаций — <b>{used} из {limit}</b>\n"
            f"Начислено — {stars(used * cents)} ⭐\n"
            f"Создал администратор <code>{item['creator']}</code>"
        )
        rows = []
        if not item["closed"] and used < limit:
            url = f"https://t.me/{self.bot.username}?start=gift_{item['code']}"
            share = "https://t.me/share/url?" + urlencode(
                {"url": url, "text": f"🧾 Чек на {stars(cents)} ⭐ на баланс PopaGifts"}
            )
            text += f"\n\nСсылка для раздачи\n<code>{url}</code>"
            rows = [
                [link_button("Поделиться", share)],
                [{"text": "Скопировать ссылку", "copy_text": {"text": url}}],
                [button("Обновить", f"mgr:gift:{key}"), button("Закрыть чек", f"mgr:gift_stop:{key}")],
            ]
        send(text, rows + back)

    def gift_input(self, text, send):
        cancel = [[button("Отмена", "mgr:gifts")]]
        if self.step == "gift_amount":
            cents = price(text)
            self.start_step("gift_capacity", cents)
            send(
                f"Каждый получит <b>{stars(cents)} ⭐</b>. Сколько человек смогут активировать чек? "
                "Введи 1 для одноразового чека.",
                cancel,
            )
            return
        capacity = quantity(text)
        cents = self.draft
        self.start_step("gift_review", (cents, capacity))
        send(
            "🧾 <b>Проверь условия раздачи</b>\n\n"
            f"На человека — {stars(cents)} ⭐\nЛимит активаций — {capacity}\n"
            f"Общая сумма раздачи — <b>{stars(cents * capacity)} ⭐</b>.\n\n"
            "Бот начислит баллы при активации. С твоего баланса они не спишутся.",
            [[button("Создать чек", "mgr:commit:" + self.nonce, "success")]] + cancel,
        )

    def referrals(self, send, notice=""):
        terms = self.bot.eco.ref_terms()
        send(
            f"{notice}👥 <b>Рефералы</b>\n\n"
            f"За одного друга — <b>{terms.reward}</b>\n"
            f"Нужно заданий — <b>{terms.required}</b>\n\n"
            "Считаются выполненные задания PopaGifts и Flyer. При значении 0 достаточно "
            "войти в бот и пройти обязательные подписки, если они включены.\n\n"
            "Новые условия действуют и для уже приглашённых друзей. "
            "Выплаченные награды остаются без изменений.",
            [
                [button("💰 Награда за реферала", "mgr:ref_bonus")],
                [button("📝 Количество заданий", "mgr:ref_required")],
                [button("‹ Админ-панель", "admin")],
            ],
        )

    def review_terms(self, text, send):
        e = self.bot.eco
        old = self.draft
        if self.step == "ref_bonus":
            new = replace(old, cents=price(text))
        else:
            new = replace(old, required=quantity(text, minimum=0))
        count = e.ref_preview(old, new)
        note = ""
        if new.required < old.required:
            note = (
                f"\n\nДрузей, которые уже выполнили новые условия, — <b>{count}</b>. "
                f"При сохранении сразу начислится <b>{stars(count * new.cents)} ⭐</b>."
            )
        self.start_step("ref_review", (old, new, count))
        send(
            "👥 <b>Проверь новые условия</b>\n\n"
            f"Награда — {old.reward} → <b>{new.reward}</b>\n"
            f"Заданий — {old.required} → <b>{new.required}</b>{note}",
            [
                [
                    button(
                        "Сохранить и начислить" if count else "Сохранить",
                        "mgr:commit:" + self.nonce,
                        "success",
                    )
                ],
                [button("Отмена", "mgr:refs")],
            ],
        )

    def manager(self, action, msg, send):
        # Вызывается из Panel.handle только после сверки ADMIN_ID.
        e, f = self.bot.eco, self.bot.flyer
        root = [[button("‹ Админ-панель", "admin")]]
        jobs = [[button("‹ Задания", "mgr:jobs")]]
        pending = [[button("‹ Выводы", "mgr:cash")]]
        cancel = [[button("Отмена", "admin")]]
        if action == "mgr:input" or action.startswith("mgr:commit:"):
            if not self.step or time.monotonic() >= self.expires:
                self.reset()
                send("Время ввода истекло. Начни заново.", root)
                return
            try:
                if action.startswith("mgr:commit:"):
                    if action != f"mgr:commit:{self.nonce}":
                        send("Это подтверждение устарело.", root)
                        return
                    if self.step == "gift_review":
                        key = e.create_gift(self.actor, *self.draft)
                        self.reset()
                        self.gift_card(key, send)
                    elif self.step == "ref_review":
                        old, new, count = self.draft
                        self.reset()
                        try:
                            e.set_ref_terms(old, new, count)
                        except ValueError as err:
                            self.referrals(send, "⚠️ " + escape(str(err)) + "\n\n")
                            return
                        note = "✅ Условия сохранены."
                        if count:
                            note += f" Начислено {stars(count * new.cents)} ⭐. Приглашений — {count}."
                        self.referrals(send, note + "\n\n")
                    elif self.step == "job_review":
                        ch, value = self.draft
                        fresh = self.inspect(ch.chat_id)
                        if not fresh.url:
                            fresh = replace(fresh, url=private_link(ch.url))
                        if fresh != ch:
                            self.reset()
                            send("Канал изменился. Начни заново.", jobs)
                            return
                        job = e.add_manual(ch, value)
                        self.reset()
                        send(f"✅ Задание №{job['id']} включено. Награда — {stars(value)} ⭐.", jobs)
                    elif self.step == "adjust_review":
                        target, cents = self.draft
                        changed = e.adjust(target, cents, self.nonce)
                        self.reset()
                        if changed:
                            self.bot.notify(
                                target, f"Баланс скорректирован администратором на {stars(cents)} ⭐."
                            )
                        send(f"Баланс — {stars(e.wallet(target)['balance'])} ⭐.", root)
                    else:
                        send("Подтверждение устарело.", root)
                    return
                text = msg.get("text", "").strip()
                if self.step in ("gift_amount", "gift_capacity"):
                    self.gift_input(text, send)
                    return
                if self.step in ("ref_bonus", "ref_required"):
                    self.review_terms(text, send)
                    return
                if self.step == "job_channel":
                    origin = msg.get("forward_origin") or {}
                    if origin and origin.get("type") != "channel":
                        raise ValueError("Перешли пост из канала.")
                    ref = origin["chat"]["id"] if origin else channel_ref(text)
                    ch = self.inspect(ref)
                    if not ch.url:
                        self.start_step("job_link", ch)
                        send("Пришли постоянную ссылку для вступления в закрытый канал.", cancel)
                        return
                elif self.step == "job_link":
                    ch = replace(self.draft, url=private_link(text))
                elif self.step == "job_cost":
                    v = price(text)
                    ch = self.draft
                    self.start_step("job_review", (ch, v))
                    send(
                        f"<b>{escape(ch.title)}</b> · {stars(v)} ⭐ за подписку.\n\n"
                        "Если канал уже есть, обновится цена. Повторной награды за этот канал не будет.",
                        [
                            [link_button("Проверить ссылку", ch.url)],
                            [button("Сохранить и включить", "mgr:commit:" + self.nonce, "success")],
                        ]
                        + cancel,
                    )
                    return
                elif self.step == "flyer_price":
                    v = price(text)
                    e.set("flyer_price", v)
                    self.reset()
                    send(
                        f"Новые задания Flyer — {stars(v)} ⭐. В уже выданных заданиях цена сохранится.",
                        root,
                    )
                    return
                elif self.step == "lookup":
                    if not re.fullmatch(r"[0-9]{1,16}", text) or not e.person(int(text)):
                        raise ValueError("Такого ID пока нет в боте. Введи числовой ID ещё раз.")
                    self.reset()
                    self.account(int(text), send, root)
                    return
                elif self.step == "adjust":
                    v = price(text, signed=True)
                    target = self.draft
                    self.start_step("adjust_review", (target, v))
                    send(
                        f"Изменить баланс <code>{target}</code> на <b>{stars(v)} ⭐</b>?",
                        [[button("Подтвердить", "mgr:commit:" + self.nonce)]] + cancel,
                    )
                    return
                else:
                    send("Используй кнопки последнего сообщения или отмени действие.", cancel)
                    return
                self.start_step("job_cost", ch)
                send(
                    f"Канал <b>{escape(ch.title)}</b>. Сколько начислять за подписку? Например, 0.50 или 2.",
                    cancel,
                )
            except ValueError as err:
                send(escape(str(err)), cancel)
            return

        self.reset()
        if m := re.fullmatch(r"mgr:gifts(?::([0-9]{1,8}))?", action):
            self.gift_list(int(m[1] or 0), send)
        elif action == "mgr:gift_new":
            self.start_step("gift_amount")
            send(
                "🧾 <b>Новый чек</b>\n\nСколько звёзд получит каждый участник? "
                "Введи сумму, например 5 или 0,50.",
                [[button("Отмена", "mgr:gifts")]],
            )
        elif m := re.fullmatch(r"mgr:(gift|gift_stop|gift_close):([0-9]{1,18})", action):
            self.gift_card(int(m[2]), send, m[1])
        elif action == "mgr:refs":
            self.referrals(send)
        elif action in ("mgr:ref_bonus", "mgr:ref_required"):
            terms = e.ref_terms()
            self.start_step(action[4:], terms)
            prompt = (
                f"Сейчас за друга начисляется {terms.reward}. Введи новую сумму в ⭐, например 10 или 7,50."
                if action == "mgr:ref_bonus"
                else f"Сейчас нужно заданий — {terms.required}. Введи целое число. "
                "Укажи 0 для начисления сразу после проверки входа."
            )
            send(prompt, [[button("Отмена", "mgr:refs")]])
        elif action == "mgr:add":
            self.start_step("job_channel")
            send(
                "Добавь бота администратором канала спонсора. Пришли @ник, перешли пост или отправь "
                "ссылку на пост. Это задание с наградой. Обязательные подписки настраиваются отдельно.",
                cancel,
            )
        elif action == "mgr:price":
            self.start_step("flyer_price")
            send(
                "Какую награду указывать в новых заданиях Flyer? Введи сумму в ⭐, например 0.50.", cancel
            )
        elif action == "mgr:user":
            self.start_step("lookup")
            send("Введи числовой Telegram ID пользователя из его профиля.", cancel)
        elif action in ("mgr:flyer", "mgr:enable", "mgr:disable", "mgr:ping"):
            status = ""
            if action == "mgr:ping" and f.key:
                try:
                    f.request("get_me")
                    status = "✅ Flyer ответил на запрос.\n\n"
                except FlyerUnavailable:
                    status = "⚠️ Нет подтверждения. Проверь FLYER_API_KEY и доступность Flyer.\n\n"
            if action in ("mgr:enable", "mgr:disable"):
                e.set("flyer_on", int(action == "mgr:enable"))
            active = e.setting("flyer_on") == "1"
            setting = ("Включён" if active else "Отключён") if f.key else "Добавь FLYER_API_KEY в Railway"
            rows = [[button("👥 Рефералы", "mgr:refs")], [button("Изменить награду Flyer", "mgr:price")]]
            if f.key:
                rows += [
                    [
                        button(
                            "Отключить Flyer" if active else "Включить Flyer",
                            "mgr:disable" if active else "mgr:enable",
                        )
                    ],
                    [button("Проверить подключение", "mgr:ping")],
                ]
            send(
                f"{status}<b>Flyer · Экономика</b>\n\n{setting}\n"
                f"Награда за задание — {stars(int(e.setting('flyer_price')))} ⭐\n"
                f"{e.ref_terms().summary()}\n\n"
                "Награды являются внутренними баллами. Выплаты проводишь ты вручную.",
                rows + root,
            )
        elif m := re.fullmatch(r"mgr:(jobs|cash)(?::([0-9]{1,8}))?", action):
            manual = m[1] == "jobs"
            items = e.manual() if manual else e.payouts()
            subset, arrows = page_of(items, int(m[2] or 0), "mgr:" + m[1])
            if manual:
                rows = [
                    [button("➕ Добавить задание", "mgr:add", "success")],
                    [button("Flyer и размер награды", "mgr:flyer")],
                ]
                rows += [
                    [
                        button(
                            ("🟢 " if j["enabled"] else "⚪ ")
                            + j["title"][:24]
                            + " · "
                            + stars(j["cents"])
                            + " ⭐",
                            f"mgr:job:{j['id']}",
                        )
                    ]
                    for j in subset
                ]
                send(
                    f"📝 <b>Свои задания</b> · {len(items)}\n\nОдин канал — одно выполнение на участника.",
                    rows + arrows + root,
                )
            else:
                rows = [
                    [
                        button(
                            f"№{r['id']} · {payout_title(r['cents'])} · {user_label(r['username'])}",
                            f"mgr:view:{r['id']}",
                        )
                    ]
                    for r in subset
                ]
                send(
                    f"💸 <b>Заявки на вывод</b> · {len(items)}\n\n"
                    "Переводи награду вручную. Перед переводом проверь ID и статус заявки.",
                    rows + arrows + root,
                )
        elif m := re.fullmatch(r"mgr:(job|pause|resume|delete|drop):([0-9]{1,18})", action):
            cmd, key = m[1], int(m[2])
            item = e.get_job(key)
            if not item or item["src"] != "manual" or item["enabled"] < 0:
                send("Такого задания уже нет.", jobs)
                return
            if cmd == "delete":
                send(
                    "Убрать задание из списка? Начисленные награды сохранятся.",
                    [[button("Убрать", f"mgr:drop:{key}", "danger")]] + jobs,
                )
                return
            if cmd == "drop":
                e.switch_job(key, -1)
                send("Задание убрано.", jobs)
                return
            if cmd == "resume":
                try:
                    self.inspect(int(item["resource"]))
                except ValueError as exc:
                    send(escape(str(exc)), jobs)
                    return
            if cmd in ("pause", "resume"):
                e.switch_job(key, int(cmd == "resume"))
                item = e.get_job(key)
            toggle = (
                button("Отключить", f"mgr:pause:{key}")
                if item["enabled"]
                else button("Включить", f"mgr:resume:{key}")
            )
            done = e.one("SELECT COUNT(*) FROM ledger WHERE kind='task' AND ref=?", (str(key),))[0]
            send(
                f"<b>{escape(item['title'])}</b> · {stars(item['cents'])} ⭐\n"
                f"Выполнений — {done}. Для смены цены или ссылки добавь канал заново.",
                [[toggle, button("Убрать", f"mgr:delete:{key}", "danger")]] + jobs,
            )
        elif m := re.fullmatch(r"mgr:(view|release|pay|reject|paid|rejected):([0-9]{1,18})", action):
            cmd, key = m[1], int(m[2])
            r = e.payout(key)
            if not r or r["state"] != "pending":
                send("Заявка уже обработана или недоступна.", pending)
                return
            # Два администратора не должны одновременно проводить ручной перевод.
            with e.db:
                e.db.execute("BEGIN IMMEDIATE")
                current = e.one("SELECT admin FROM payout_handlers WHERE request=?", (key,))
                if current and current[0] not in self.bot.admins:
                    e.db.execute("DELETE FROM payout_handlers WHERE request=?", (key,))
                    current = None
                if cmd == "view" and not current:
                    e.db.execute("INSERT INTO payout_handlers VALUES (?,?)", (key, self.actor))
                    current = (self.actor,)
                assigned = current is not None and current[0] == self.actor
                if assigned and cmd == "release":
                    e.db.execute("DELETE FROM payout_handlers WHERE request=?", (key,))
            if not assigned and (len(self.bot.admins) > 1 or current):
                send(
                    "Заявка у другого администратора. Не выполняй перевод."
                    if current
                    else "Сначала открой заявку в очереди.",
                    pending,
                )
                return
            if cmd == "release":
                send("Заявка возвращена в очередь. Не выполняй перевод.", pending)
                return
            user = r["uid"]
            title = payout_title(r["cents"])
            details = (
                f"<b>Заявка №{key}</b> · {title}\n"
                f"Ник при создании — {user_label(r['username'])}\nID — <code>{user}</code>\n"
                f"Создана {r['created']} UTC\n"
            )
            if cmd == "view":
                send(
                    details + "\nСверь ID получателя и выполни перевод самостоятельно. "
                    "Кнопка выплаты только меняет статус заявки.",
                    [
                        [
                            button("Я выплатил", f"mgr:pay:{key}", "success"),
                            button("Отклонить", f"mgr:reject:{key}", "danger"),
                        ],
                        [button("Пользователь", f"mgr:person:{user}")],
                    ]
                    + (
                        [[button("Освободить · перевод не начат", f"mgr:release:{key}")]]
                        if len(self.bot.admins) > 1
                        else []
                    )
                    + pending,
                )
                return
            if cmd in ("pay", "reject"):
                pay = cmd == "pay"
                msg = (
                    "Подтверди, что уже отправил награду вручную."
                    if pay
                    else "Вернуть резерв на баланс пользователя?"
                )
                state = "paid" if pay else "rejected"
                send(
                    details + "\n" + msg,
                    [
                        [
                            button("Да, подтвердить", f"mgr:{state}:{key}"),
                            button("Отмена", f"mgr:view:{key}"),
                        ]
                    ],
                )
                return
            if e.resolve(key, cmd):
                note = (
                    "администратор отметил выплату."
                    if cmd == "paid"
                    else "отклонена. Сумма возвращена на баланс."
                )
                self.bot.notify(user, f"Заявка №{key} · {title} — {note}")
                send(f"Готово. Заявка №{key} — {note}", pending)
            else:
                send("Заявка уже обработана.", pending)
        elif m := re.fullmatch(r"mgr:(person|change|ban|unban):([0-9]{1,16})", action):
            key = int(m[2])
            if not e.person(key):
                send("ID не найден.", root)
            elif m[1] == "change":
                self.start_step("adjust", key)
                send("Введи изменение баланса, например 5 или -2.50. Потребуется подтверждение.", cancel)
            else:
                if m[1] in ("ban", "unban") and key not in self.bot.admins:
                    e.flag(key, "banned", m[1] == "ban")
                self.account(key, send, root)
        else:
            send("Открой панель заново.", root)

    def account(self, uid, send, root):
        p, w = self.bot.eco.person(uid), self.bot.eco.wallet(uid)
        rows = [[button("Изменить баланс", f"mgr:change:{uid}")]]
        if uid not in self.bot.admins:
            rows.append(
                [
                    button("Разбанить", f"mgr:unban:{uid}")
                    if p["banned"]
                    else button("Забанить", f"mgr:ban:{uid}")
                ]
            )
        send(
            f"{user_label(p['username'])} · <code>{uid}</code>\n"
            f"Баланс — {stars(w['balance'])} ⭐\nЗаработано — {stars(w['earned'])} ⭐\n"
            f"Заданий — {w['done']}\nЗасчитано друзей — {w['credited']} из {w['invited']}",
            rows + root,
        )


# Личная админ-панель. Ни один callback не даёт прав сам по себе.


class Panel(Manager, MailingPanel):
    def __init__(self, bot, actor):
        self.actor = actor
        self.bot = bot
        self.store = bot.channels
        self.reset()

    def reset(self):
        self.step = None
        self.draft = None
        self.nonce = None
        self.expires = 0

    def start_step(self, name, draft=None):
        self.step, self.draft = name, draft
        self.nonce = secrets.token_hex(6)
        self.expires = time.monotonic() + 600

    def inspect(self, ref):
        return inspect_channel(self.bot.api, self.bot.bot_id, ref)

    def tgrass_settings(self, send, action, sender, back):
        service = self.bot.tgrass
        rows = []
        if not service.key:
            info = (
                "⚪ Ключ пока не задан.\n\nПолучи ключ для своего бота в @tgrassbot. "
                "В Railway открой Variables сервиса бота и добавь <code>TGRASS_API_KEY</code>. "
                "Примени изменения через Deploy. Ключ в чат отправлять не нужно."
            )
        else:
            if action in ("op:tg_on", "op:tg_off"):
                self.bot.eco.set("tgrass_on", int(action == "op:tg_on"))
            active = self.bot.tgrass_active
            info = "🟢 Проверка включена." if active else "⚪ Проверка выключена."
            info += (
                "\n\nСначала проверяются твои каналы, затем спонсоры Tgrass. "
                "За обязательные подписки звёзды не начисляются.\n\n"
                "«Проверить подключение» запросит список спонсоров для твоего аккаунта."
            )
            if action == "op:tg_test":
                try:
                    pending = service.pending(sender)
                    info += f"\n\n✅ Tgrass ответил. Осталось выполнить — {len(pending)}."
                except TgrassUnavailable as exc:
                    info += "\n\n⚠️ " + escape(str(exc))
            rows.append([button("Проверить подключение", "op:tg_test")])
            if active:
                rows.append([button("Выключить Tgrass", "op:tg_off", "danger")])
            else:
                rows.append([button("Включить Tgrass", "op:tg_on", "success")])
        rows += [[link_button("Открыть @tgrassbot", "https://t.me/tgrassbot")], back]
        send("🌱 <b>Tgrass · Обязательные подписки</b>\n\n" + info, rows)

    def handle(self, uid, mid, action, msg, sender=None):
        def send(text, rows):
            self.bot.screen(uid, mid, text, rows)

        if uid != self.actor or uid not in self.bot.admins:
            send("Этот раздел доступен только администратору бота.", [[button("‹ В меню", "home")]])
            return

        if action.startswith("mgr:mail") or (
            action == "mgr:input" and (self.step or "").startswith("mail_")
        ):
            self.mail_manager(action, msg, send)
            return
        if action.startswith("mgr:"):
            self.manager(action, msg, send)
            return
        back = [button("‹ Каналы ОП", "op:list")]
        cancel = [button("Отмена", "op:list")]
        root = [button("‹ Админ-панель", "admin")]
        if action == "admin":
            self.reset()
            channels = self.store.listing()
            on = sum(ch.enabled for ch in channels)
            details = f"Обязательных каналов — <b>{on}</b> из {len(channels)}."
            if self.bot.tgrass_active:
                details += "\n🟢 Обязательные подписки Tgrass включены."
            elif not on:
                details = "Сейчас вход свободный. Добавь канал или подключи Tgrass в разделе «Каналы ОП»."
            o = self.bot.eco.overview()
            total_jobs = sum(j["enabled"] for j in self.bot.eco.manual())
            send(
                "🛠 <b>Админ-панель · PopaGifts</b>\n\n" + details,
                [
                    [button("📊 Статистика", "stats"), button("📢 Каналы ОП", "op:list")],
                    [
                        button(f"📝 Задания ({total_jobs})", "mgr:jobs"),
                        button(f"💸 Выводы ({o['pending']})", "mgr:cash"),
                    ],
                    [
                        button("📊 Экономика · Flyer", "mgr:flyer", "success"),
                        button("💰 Балансы", "mgr:user"),
                    ],
                    [button("👥 Рефералы", "mgr:refs"), button("🧾 Чеки", "mgr:gifts")],
                    [button("📣 Рассылка", "mgr:mail"), button("👤 Инфо и бан", "mgr:user")],
                    [button("‹ В меню бота", "home")],
                ],
            )
            return
        if action == "stats":
            self.reset()
            o = self.bot.eco.overview()
            send(
                "📊 <b>Статистика бота</b>\n\n"
                f"Участников — <b>{o['users']}</b>\nЗаданий выполнено — <b>{o['tasks']}</b>\n"
                f"Засчитано рефералов — <b>{o['refs']}</b>\n"
                f"На балансах — {stars(o['outstanding'])} ⭐\n"
                f"Выплачено — {stars(o['paid'])} ⭐\n"
                f"Заявок в очереди — {o['pending']}\n"
                f"Активных каналов ОП — <b>{len(self.store.listing(True))}</b>",
                [[button("↻ Обновить", "stats")], root],
            )
            return
        if action == "op:add":
            self.start_step("channel")
            send(
                "➕ <b>Добавить канал</b>\n\n"
                "1. Назначь бота администратором канала.\n"
                "2. Пришли сюда @ник канала, ссылку на пост, числовой ID или перешли пост из канала.\n\n"
                "Для закрытого канала я отдельно попрошу ссылку для вступления. "
                "Чтобы обновить ссылку, добавь тот же канал ещё раз.",
                [cancel],
            )
            return
        if action == "op:input" or action.startswith("op:save:"):
            if not self.step or time.monotonic() >= self.expires:
                self.reset()
                send(
                    "Время ввода истекло. Начни добавление заново.",
                    [[button("➕ Добавить канал", "op:add")], back],
                )
                return
            try:
                if action.startswith("op:save:"):
                    if self.step != "review" or action != f"op:save:{self.nonce}":
                        send("Это подтверждение устарело. Используй последнюю карточку.", [back])
                        return
                    fresh = self.inspect(self.draft.chat_id)
                    if not fresh.url:
                        if not self.draft.url.startswith(("https://t.me/+", "https://t.me/joinchat/")):
                            self.start_step("invite", fresh)
                            send("Канал стал закрытым. Пришли ссылку для вступления.", [cancel])
                            return
                        fresh = replace(fresh, url=private_link(self.draft.url))
                    if fresh != self.draft:
                        self.start_step("review", fresh)
                        self.review(send)
                        return
                    key = self.store.save(fresh)
                    self.reset()
                    self.detail(send, self.store.get(key), "✅ Канал сохранён и включён.\n\n")
                    return
                if self.step == "review":
                    self.review(send)
                    return
                text = msg.get("text", "").strip()
                if self.step == "channel":
                    origin = msg.get("forward_origin") or {}
                    if origin and origin.get("type") != "channel":
                        raise ValueError("Перешли оригинальный пост именно из канала.")
                    ref = origin["chat"]["id"] if origin else channel_ref(text)
                    ch = self.inspect(ref)
                    if not ch.url:
                        self.start_step("invite", ch)
                        send(
                            f"🔐 <b>{escape(ch.title)}</b>\n\n"
                            "Теперь пришли постоянную ссылку для вступления вида https://t.me/+… "
                            "из настроек этого канала. Она будет видна пользователям бота.",
                            [cancel],
                        )
                        return
                else:
                    ch = replace(self.draft, url=private_link(text))
                self.start_step("review", ch)
                self.review(send)
            except ValueError as exc:
                send(
                    "⚠️ " + escape(str(exc)) + "\n\nПовтори ввод или начни заново.",
                    [[button("Начать заново", "op:add")], cancel],
                )
            return

        self.reset()
        if action in ("op:tgrass", "op:tg_on", "op:tg_off", "op:tg_test"):
            self.tgrass_settings(send, action, sender or {"id": uid}, back)
            return
        if action == "op:list" or re.fullmatch(r"op:list:[0-9]{1,8}", action):
            page = 0 if action == "op:list" else int(action.rsplit(":", 1)[1])
            channels = self.store.listing()
            subset, arrows = page_of(channels, page, "op:list")
            on = sum(ch.enabled for ch in channels)
            body = (
                f"Включено — <b>{on}</b> из {len(channels)}.\n"
                "Нажми на канал для настройки. 🟢 Включён · ⚪ Выключен."
                if channels
                else "Здесь появятся обязательные подписки."
            )
            active = self.bot.tgrass_active
            if active:
                body += "\n\nПосле твоих каналов бот проверяет подписки Tgrass."
            elif not on:
                body += "\n\nСейчас вход свободный."
            rows = [
                [button("➕ Добавить канал", "op:add", "success")],
                [button(("🟢 " if active else "⚪ ") + "Tgrass", "op:tgrass")],
            ]
            rows += [
                [button(("🟢 " if ch.enabled else "⚪ ") + ch.title[:40], f"op:show:{ch.key}")]
                for ch in subset
            ]
            send("📢 <b>Каналы ОП</b>\n\n" + body, rows + arrows + [root])
            return
        match = re.fullmatch(r"op:(show|off|on|ask|remove|test):([0-9]{1,18})", action)
        if not match:
            send("Кнопка устарела. Открой список заново.", [back])
            return
        task, key = match[1], int(match[2])
        ch = self.store.get(key)
        if ch is None:
            send("Этого канала уже нет в списке.", [back])
            return
        if task == "ask":
            send(
                f"Убрать <b>{escape(ch.title)}</b> из обязательных подписок?\n\n"
                "Канал в Telegram и уже засчитанные приглашения сохранятся.",
                [
                    [
                        button("Удалить из ОП", f"op:remove:{key}", "danger"),
                        button("Отмена", f"op:show:{key}"),
                    ]
                ],
            )
            return
        if task == "remove":
            self.store.remove(key)
            send(
                "Канал удалён из списка ОП."
                + ("" if self.store.listing(True) or self.bot.tgrass_active else " Теперь вход свободный."),
                [back],
            )
            return
        info = ""
        if task == "off":
            ch = replace(ch, enabled=False)
            self.store.save(ch)
            if not self.store.listing(True) and not self.bot.tgrass_active:
                info = "Теперь вход свободный.\n\n"
        if task in ("on", "test"):
            try:
                current = self.inspect(ch.chat_id)
                if not current.url:
                    current = replace(current, url=private_link(ch.url))
                ch = replace(current, key=key, enabled=(task == "on" or ch.enabled))
                self.store.save(ch)
                info = "✅ Бот — администратор канала.\n\n"
            except ValueError as exc:
                info = f"⚠️ {escape(str(exc))} Если ссылка изменилась, добавь канал заново.\n\n"
        self.detail(send, ch, info)

    def review(self, send):
        ch = self.draft
        existing = any(item.chat_id == ch.chat_id for item in self.store.listing())
        note = "Обновить канал и включить проверку?" if existing else "Сделать подписку обязательной?"
        send(
            f"<b>{escape(ch.title)}</b>\nID — <code>{ch.chat_id}</code>\n\n"
            "Открой ссылку и убедись, что она ведёт в нужный канал.\n" + note,
            [
                [link_button("🔗 Открыть канал", ch.url)],
                [button("✅ Сохранить и включить", f"op:save:{self.nonce}", "success")],
                [button("Отмена", "op:list")],
            ],
        )

    def detail(self, send, ch, info=""):
        status = "🟢 Подписка обязательна" if ch.enabled else "⚪ Проверка отключена"
        switch = (
            button("⏸ Отключить", f"op:off:{ch.key}")
            if ch.enabled
            else button("▶ Включить", f"op:on:{ch.key}", "success")
        )
        send(
            info + f"<b>{escape(ch.title)}</b>\n{status}\nID — <code>{ch.chat_id}</code>\n\n"
            "Повторное добавление канала обновит его ссылку.",
            [
                [link_button("Открыть канал", ch.url), switch],
                [button("Проверить права бота", f"op:test:{ch.key}")],
                [button("Удалить из ОП", f"op:ask:{ch.key}", "danger")],
                [button("‹ Каналы ОП", "op:list")],
            ],
        )


# Telegram-бот для каналов с проверкой подписки и личными ссылками.


def member(info):
    status = info.get("status")
    return status in {"creator", "administrator", "member"} or (
        status == "restricted" and info.get("is_member") is True
    )


def parse_admins(primary, additional):
    ordered = []
    for name, raw in (("ADMIN_ID", primary), ("ADMIN_IDS", additional)):
        if not raw.strip():
            continue
        for value in raw.split(","):
            value = value.strip()
            if not re.fullmatch(r"[1-9][0-9]{0,15}", value) or int(value) >= 2**52:
                raise ValueError(
                    f"Проверь {name}. Нужны числовые Telegram ID из /id, разделённые запятыми."
                )
            if int(value) not in ordered:
                ordered.append(int(value))
    return tuple(ordered)


class Bot:
    def __init__(self, api, db, username, bot_id, admin_id, additional=()):
        self.api, self.db = api, db
        self.username, self.bot_id, self.admin_id = username, bot_id, admin_id
        self.channels = Channels(db.db)
        self.eco = Economy(db.db)
        self.mail = MailQueue(db.db)
        self.flyer = Flyer(os.getenv("FLYER_API_KEY", "").strip())
        self.tgrass = Tgrass(os.getenv("TGRASS_API_KEY", "").strip())
        self.additional = tuple(additional)
        self.panels = {}
        with self.db.db:
            self.db.db.execute("""CREATE TABLE IF NOT EXISTS payout_handlers(
                request INTEGER PRIMARY KEY REFERENCES payouts(id) ON DELETE CASCADE,
                admin INTEGER NOT NULL)""")
        self.menu = Menu(self)

    @property
    def admins(self):
        return tuple(dict.fromkeys(x for x in (self.admin_id, *self.additional) if x))

    @property
    def tgrass_active(self):
        return bool(self.tgrass.key and self.eco.setting("tgrass_on") == "1")

    @property
    def panel(self):
        return self.panel_for(self.admin_id)

    def panel_for(self, uid):
        if uid not in self.panels:
            self.panels[uid] = Panel(self, uid)
        return self.panels[uid]

    def subscribed(self, chat_id, uid):
        return member(self.api("getChatMember", chat_id=chat_id, user_id=uid))

    def notify_referral(self, inviter, uid):
        credited = self.eco.one(
            "SELECT amount FROM ledger WHERE kind='ref' AND uid=? AND ref=?", (inviter, str(uid))
        )
        self.notify(inviter, f"🎉 Друг выполнил условия. За приглашение начислено {stars(credited[0])} ⭐.")

    def notify(self, uid, message, rows=None):
        try:
            self.screen(uid, None, message, rows or [])
        except ApiError as exc:
            log.warning("Уведомление не доставлено (%s). Данные сохранены.", exc.code)

    def screen(self, uid, mid, text, rows):
        payload = {
            "chat_id": uid,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
            "reply_markup": {"inline_keyboard": rows},
        }
        if mid:
            try:
                self.api("editMessageText", message_id=mid, **payload)
                return
            except ApiError as exc:
                if exc.unchanged:
                    return
                if exc.code != 400:
                    raise
        self.api("sendMessage", **payload)

    def subscription_screen(self, uid, mid, text, rows, gift, section=None):
        # Несколько открытых ссылок не мешают друг другу даже после перезапуска.
        if gift or section:
            suffix = ":gift_" + gift if gift else ":open:" + section
            for row in rows:
                for key in row:
                    data = key.get("callback_data", "")
                    if data in ("check", "tgcheck") or data.startswith(("join:", "tgjoin:")):
                        key["callback_data"] = data + suffix
            if gift:
                text += "\n\n🧾 После проверки бот активирует твой чек."
            else:
                text += f"\n\nПосле проверки откроется раздел «{MAIL_SECTIONS[section]}»."
        self.screen(uid, mid, text, rows)

    def claim(self, uid, mid, code):
        try:
            cents = self.eco.redeem_gift(uid, code)
        except ValueError as exc:
            text = "🧾 " + escape(str(exc))
        else:
            text = f"✅ <b>Чек активирован!</b>\nНа баланс зачислено <b>{stars(cents)} ⭐</b>."
        text += f"\n\n💰 Баланс — {stars(self.eco.wallet(uid)['balance'])} ⭐"
        self.screen(uid, mid, text, [[button("Профиль", "profile"), button("В меню", "home")]])

    def check_tgrass(self, sender, mid, action, gift=None, section=None):
        uid = sender["id"]
        owner = uid in self.admins
        try:
            pending = self.tgrass.pending(sender)
        except TgrassUnavailable as exc:
            log.warning("Проверка ОП недоступна. %s", exc)
            text = "⚠️ Сейчас не удаётся проверить подписки. Попробуй ещё раз чуть позже."
            rows = [[button("Проверить ещё раз", "tgcheck", "success")]]
            if owner:
                text += "\n\n" + escape(str(exc))
                rows.append([button("Настройки Tgrass", "op:tgrass")])
        else:
            if not pending:
                return True
            match = re.fullmatch(r"tgjoin:([0-9]{1,8})", action)
            subset, arrows = page_of(pending, int(match[1]) if match else 0, "tgjoin")
            text = (
                "⚠️ <b>Обязательные подписки · PopaGifts</b>\n\n"
                "Выполни действия по кнопкам ниже и нажми «Проверить» ✅"
            )
            if action == "tgcheck":
                text += "\n\nПока подтверждены не все подписки."
            text += f"\nОсталось — <b>{len(pending)}</b>."
            rows = [[dict(link_button(label, url), style="primary")] for label, url in subset]
            rows += arrows + [[button("Проверить", "tgcheck", "success")]]
        if owner:
            rows.append([button("🛠 Админ-панель", "admin")])
        self.subscription_screen(uid, mid, text, rows, gift, section)
        return False

    def handle(self, update):
        query = update.get("callback_query")
        msg = (query or update).get("message") or {}
        sender = (query or msg).get("from") or {}
        uid = sender.get("id")
        chat = msg.get("chat", {})
        if (
            not isinstance(uid, int)
            or uid <= 0
            or sender.get("is_bot")
            or chat.get("type") != "private"
            or chat.get("id") != uid
        ):
            return
        owner = uid in self.admins
        panel = self.panel_for(uid) if owner else None
        mid, payload, gift, section = None, "", None, None
        if query:
            action = query.get("data") or "home"
            mid = msg.get("message_id")
            continuation = re.fullmatch(
                rf"(check|tgcheck|(?:join|tgjoin):[0-9]{{1,8}}):(?:gift_({GIFT_CODE})|open:([a-z]+))",
                action,
            )
            if continuation:
                action, gift, section = continuation.groups()
            elif action.startswith("open:"):
                # Исходный пост с кнопками остаётся доступным, даже если он содержит фото.
                section = action[5:]
                mid = None
                action = section if section in MAIL_SECTIONS else "home"
            if section not in MAIL_SECTIONS:
                section = None
            try:
                args = {"text": "Проверяю подписки…"} if action in ("check", "tgcheck") else {}
                if action.startswith("done:"):
                    args = {"text": "Проверяю задание…"}
                self.api("answerCallbackQuery", callback_query_id=query["id"], **args)
            except ApiError as exc:
                if exc.code != 400:
                    raise
        else:
            words = (msg.get("text") or "").split(maxsplit=1)
            raw = words[0] if words else ""
            if owner and panel.step and (msg.get("forward_origin") or not raw.startswith("/")):
                mode = "op:input" if panel.step in ("channel", "invite", "review") else "mgr:input"
                panel.handle(uid, None, mode, msg)
                return
            if not words:
                return
            command, _, target = raw.partition("@")
            if target and target.lower() != self.username.lower():
                return
            action = {
                "/invite": "invite",
                "/profile": "profile",
                "/help": "help",
                "/id": "id",
                "/stats": "stats" if owner else "info",
                "/admin": "admin",
                "/cancel": "admin" if owner else "home",
                "/tasks": "earn",
                "/withdraw": "withdraw",
                "/top": "info",
            }.get(command, "home")
            if command in map(str, OPTIONS) and len(words) == 1:
                action = "cash:" + command
            if command not in ("/start", "/cancel") and action == "home":
                self.screen(uid, None, "Открой меню командой /start.", [[button("🏠 Меню", "home")]])
                return
            if command == "/start" and len(words) == 2:
                payload = words[1]
                if match := re.fullmatch(rf"gift_({GIFT_CODE})", payload):
                    gift, payload = match[1], ""

        if action == "id":
            self.screen(
                uid,
                mid,
                f"Твой Telegram ID — <code>{uid}</code>",
                [[{"text": "Скопировать ID", "copy_text": {"text": str(uid)}}]],
            )
            return
        if self.admin_id is None:
            self.screen(
                uid, mid, "Бот ещё настраивается. Твой Telegram ID можно узнать по команде /id.", []
            )
            return
        if action in ("admin", "stats") or action.startswith(("op:", "mgr:")):
            if not owner:
                self.screen(
                    uid,
                    mid,
                    "Этот раздел доступен только администратору бота.",
                    [[button("‹ В меню", "home")]],
                )
                return
            panel.handle(uid, mid, action, msg, sender)
            return
        if owner and not (query and panel.step == "mail_review"):
            panel.reset()

        code = self.db.register(uid, payload)
        person = self.eco.seen(uid, sender.get("username"))
        if person["banned"] and not owner:
            self.screen(uid, mid, "Доступ к PopaGifts ограничен администратором.", [])
            return
        if (section or action) in ("withdraw", "home"):
            self.eco.cancel_quote(uid)
        if action in ("prefs", "hide", "unhide", "flyeron", "flyeroff", "help", "history"):
            self.menu.handle(uid, mid, action, sender, code)
            return
        channels = self.channels.listing(active=True)
        missing = []
        failed = False
        for ch in channels:
            try:
                if not member(self.api("getChatMember", chat_id=ch.chat_id, user_id=uid)):
                    missing.append(ch)
            except ApiError as exc:
                log.warning("Проверка канала №%s недоступна (код %s).", ch.key, exc.code)
                if exc.code in (401, 429):
                    raise
                failed = True
        page = int(action.split(":")[1]) if re.fullmatch(r"(?:join|links):[0-9]{1,8}", action) else 0
        if failed or missing:
            text = "⚠️ <b>Подпишись, чтобы продолжить в PopaGifts</b>\n\n"
            subset, arrows = page_of(missing, page, "join")
            if missing:
                text += "\n".join(
                    ("└ " if i == len(subset) - 1 else "├ ") + html.escape(ch.title[:60])
                    for i, ch in enumerate(subset)
                )
                if action == "check":
                    text += "\n\nПока не вижу подписку на все каналы."
                text += "\n\nПотом жми «Проверить» ✅"
            if failed:
                text += "\nСейчас не получается проверить все подписки. Попробуй чуть позже."
            rows = [[dict(link_button(ch.title[:44], ch.url), style="primary")] for ch in subset] + arrows
            rows += [[button("Проверить", "check", "success")]]
            if owner:
                rows.append([button("🛠 Админ-панель", "admin")])
            self.subscription_screen(uid, mid, text, rows, gift, section)
            return
        if self.tgrass_active and not self.check_tgrass(sender, mid, action, gift, section):
            return
        self.db.verify(uid)
        inviter = self.eco.reward_at_entry(uid)
        if inviter:
            self.notify_referral(inviter, uid)
        if gift:
            self.claim(uid, mid, gift)
            return
        self.menu.handle(uid, mid, section or action, sender, code)


def poll(bot):
    offset = 0
    delay = 1
    while True:
        try:
            updates = bot.api(
                "getUpdates",
                offset=offset,
                timeout=30,
                limit=30,
                allowed_updates=["message", "callback_query"],
            )
        except ApiError as exc:
            if exc.code in (401, 404):
                raise SystemExit("Telegram отклонил токен. Проверь BOT_TOKEN.") from None
            if exc.code == 409:
                log.warning("Конфликт 409. Проверь, нет ли второго процесса или webhook.")
            else:
                log.warning("%s. Повторяю запрос.", exc)
            time.sleep(max(exc.retry_after, delay))
            delay = min(delay * 2, 60)
            continue
        delay = 1
        for update in updates:
            for attempt in range(3):
                try:
                    bot.handle(update)
                    break
                except ApiError as exc:
                    log.warning("Не удалось обработать событие. %s", exc)
                    if exc.code == 401:
                        raise SystemExit("Проверь BOT_TOKEN.") from None
                    if exc.code == 429:
                        time.sleep(max(1, exc.retry_after))
                    elif (not exc.code or exc.code >= 500) and exc.method not in (
                        "sendMessage", "sendPhoto"
                    ):
                        time.sleep(2**attempt)
                    else:
                        break
            offset = update["update_id"] + 1


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    token = os.getenv("BOT_TOKEN", "").strip()
    api = Telegram(token)
    if getattr(api, "external", False):
        log.warning("Включён сторонний сервер Bot API. Он получает токен и сообщения бота.")
    admins = parse_admins(os.getenv("ADMIN_ID", ""), os.getenv("ADMIN_IDS", ""))
    mount = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
    if not mount and os.getenv("RAILWAY_PROJECT_ID"):
        raise ValueError("Подключи Volume к сервису бота с путём /data для сохранения статистики.")
    folder = Path(mount or "data")
    folder.mkdir(exist_ok=True, parents=True)

    delay = 2
    while True:
        try:
            me = api("getMe")
            if (
                not isinstance(me, dict)
                or type(me.get("id")) is not int
                or me["id"] <= 0
                or not isinstance(me.get("username"), str)
                or not re.fullmatch(r"[A-Za-z0-9_]+", me["username"])
            ):
                raise SystemExit("Некорректный ответ getMe. Проверь адрес Bot API.")
            webhook = api("getWebhookInfo")
            if not isinstance(webhook, dict) or "url" not in webhook:
                raise SystemExit("Некорректный ответ getWebhookInfo. Проверь адрес Bot API.")
            if webhook.get("url"):
                raise SystemExit(
                    "У бота уже настроен webhook. Отключи его на прежнем сервисе или используй нового бота."
                )
            break
        except ApiError as exc:
            if getattr(api, "external", False) and (300 <= exc.code < 500 and exc.code != 429):
                raise SystemExit(
                    f"Ошибка стороннего Bot API ({exc.code}). Проверь TELEGRAM_API_BASE и BOT_TOKEN."
                ) from None
            if exc.code in (401, 404):
                raise SystemExit("Telegram отклонил токен. Проверь BOT_TOKEN.") from None
            if exc.code in (400, 403):
                raise SystemExit("Не удалось получить сведения о боте. Проверь BOT_TOKEN.") from None
            log.warning("%s. Повторяю подключение.", exc)
            time.sleep(max(delay, exc.retry_after))
            delay = min(delay * 2, 60)

    path = folder / f"referrals-{me['id']}.sqlite3"
    db = Referrals(path)
    try:
        bot = Bot(api, db, me["username"], me["id"], admins[0] if admins else None, admins[1:])
        if not admins:
            log.warning("Укажи ADMIN_ID в Railway. Твой Telegram ID покажет команда /id. Панель закрыта.")
        else:
            try:
                bot.channels.import_previous(
                    api, me["id"], os.getenv("CHANNEL_ID", ""), os.getenv("CHANNEL_URL", "")
                )
            except (ApiError, ValueError) as exc:
                raise SystemExit(
                    f"Не удалось перенести прежний канал. {exc} "
                    "Исправь настройки или убери старые CHANNEL_ID и CHANNEL_URL "
                    "и добавь канал через /admin."
                ) from None
        setup_commands(api)
        stop = threading.Event()
        worker = threading.Thread(
            target=run_mailer, args=(path, token, bot.admins, stop), name="broadcast", daemon=True
        )
        worker.start()
        try:
            log.info("Бот @%s запущен. Проверь /start в Telegram.", me["username"])
            poll(bot)
        finally:
            stop.set()
            worker.join(timeout=2)
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
