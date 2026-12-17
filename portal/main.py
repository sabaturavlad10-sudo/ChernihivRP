import base64
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from io import BytesIO
from PIL import Image
from starlette.concurrency import run_in_threadpool
import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from typing import Literal
from urllib.parse import parse_qsl
from uuid import UUID

import httpx
from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Update, WebAppInfo
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis

env = os.environ
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
http = httpx.AsyncClient(timeout=10, trust_env=False)
redis = Redis.from_url(env["REDIS_URL"], decode_responses=True)
bot = Bot(env["BOT_TOKEN"])
log = logging.getLogger("portal")


def private_key(purpose, value):
    # Redis keys contain neither the session cookie nor the login PIN.
    digest = hmac.new(
        env["BOT_TOKEN"].encode(), (purpose + ":" + value).encode(), hashlib.sha256
    )
    return purpose + ":" + digest.hexdigest()


upload_slots = asyncio.Semaphore(2)


# Public verification key documented at core.telegram.org/bots/webapps
TELEGRAM_KEY = Ed25519PublicKey.from_public_bytes(
    bytes.fromhex("e7bf03a2fa4602af4580703d88dda5bb59f32ed8b02a56c187fe7d34caed242d")
)


def authenticate(raw, token):
    try:
        if len(raw) > 8192:
            raise ValueError
        pairs = parse_qsl(raw, strict_parsing=True, max_num_fields=40)
        d = dict(pairs)
        if len(d) != len(pairs):
            raise ValueError
        sig = d.pop("hash")
        msg = "\n".join(f"{k}={d[k]}" for k in sorted(d))
        secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
        if (
            not hmac.compare_digest(
                sig, hmac.digest(secret, msg.encode(), "sha256").hex()
            )
            or not -30 <= time.time() - int(d["auth_date"]) <= 3600
        ):
            raise ValueError
        # A leaked bot token alone must not allow forging a Mini App identity.
        signed = d.pop("signature")
        bot_id = token.split(":", 1)[0]
        message = bot_id + ":WebAppData\n" + "\n".join(f"{k}={d[k]}" for k in sorted(d))
        TELEGRAM_KEY.verify(
            base64.urlsafe_b64decode(signed + "=" * (-len(signed) % 4)),
            message.encode(),
        )
        uid = json.loads(d["user"])["id"]
        if type(uid) != int or uid <= 0:
            raise ValueError
        return uid
    except (InvalidSignature, KeyError, ValueError, TypeError, OverflowError):
        raise HTTPException(401, "Откройте приложение заново")


async def alert(kind):
    log.warning("%s", kind)
    try:
        if await redis.set("alert:" + kind, 1, ex=300, nx=True):
            await bot.send_message(env["ADMIN_CHAT_ID"], kind)
    except Exception:
        log.warning("Alert unavailable")


async def limit(key, num, ttl):
    count = await redis.eval(
        "local n=redis.call('incr',KEYS[1]); if n==1 then redis.call('expire',KEYS[1],ARGV[1]) end; return n",
        1,
        key,
        ttl,
    )
    if count > num:
        if count == num + 1:
            await alert("Превышен лимит запросов")
        raise HTTPException(429, "Слишком много запросов")


async def rpc(uid, op, p=None):
    res = await http.post(
        env["SUPABASE_URL"].rstrip("/") + "/rest/v1/rpc/eh_api",
        headers=supabase_headers(),
        json={"actor": uid, "op": op, "p": p or {}},
    )
    if res.is_error:
        if res.status_code >= 500:
            raise RuntimeError("database")
        err = res.json()
        if err.get("code") == "P0001":
            raise HTTPException(409, err["message"])
        raise HTTPException(
            409, "Операция недоступна. Проверьте данные и обновите страницу."
        )
    return res.json()


@app.middleware("http")
async def guard(req: Request, call_next):
    try:
        if req.method == "POST":
            if not req.headers.get("content-length", "").isdigit() or int(
                req.headers["content-length"]
            ) > (8388608 if req.url.path == "/upload" else 65536):
                return Response(status_code=413)
            if req.url.path != "/hook" and req.headers.get("origin") != env["APP_URL"]:
                return Response(status_code=403)
        res = await call_next(req)
    except Exception as e:
        await alert("Ошибка сервера " + type(e).__name__)
        return JSONResponse({"detail": "Временная ошибка сервера"}, 503)
    res.headers.update(
        {
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; img-src 'self' https://*.rbxcdn.com; object-src 'none'; base-uri 'none'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org",
        }
    )
    return res


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/hook")
async def hook(req: Request):
    if not env.get("WEBHOOK_SECRET") or not secrets.compare_digest(
        req.headers.get("x-telegram-bot-api-secret-token", ""), env["WEBHOOK_SECRET"]
    ):
        raise HTTPException(403)
    upd = Update.model_validate(await req.json())
    m = upd.message
    if m and m.chat.type == "private" and m.text and m.text.startswith("/start"):
        await limit("bot:" + str(m.chat.id), 10, 60)
        if re.fullmatch(r"/start login_[a-f0-9]{48}", m.text):
            code = m.text.split("_")[1]
            if await redis.getdel("pending:" + code):
                pin = secrets.token_hex(5)
                await redis.set(
                    private_key("login", code + ":" + pin), m.chat.id, ex=90
                )
                await bot.send_message(
                    m.chat.id,
                    f"Для входа в браузере введите {pin}. Не сообщайте этот код никому.",
                )
        await bot.send_message(
            m.chat.id,
            "ChernihivRP · Кабинет сотрудника",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="Открыть портал",
                            web_app=WebAppInfo(url=env["APP_URL"]),
                        )
                    ]
                ]
            ),
        )
    return True


@app.post("/login")
async def login(req: Request, res: Response):
    await limit("login:" + req.client.host, 120, 60)
    secret = req.cookies.get("__Host-challenge")
    if secret:
        code = hashlib.sha256(secret.encode()).hexdigest()[:48]
        pin = req.headers.get("x-pin", "")
        if pin:
            if not re.fullmatch("[a-f0-9]{10}", pin):
                raise HTTPException(401, "Проверьте код")
            await limit("pin:" + code, 5, 180)
        uid = await redis.getdel(private_key("login", code + ":" + pin))
        if uid:
            sid = secrets.token_urlsafe(32)
            await redis.set(private_key("session", sid), uid, ex=3600)
            res.set_cookie(
                "__Host-session",
                sid,
                secure=True,
                httponly=True,
                samesite="strict",
                max_age=3600,
            )
            res.delete_cookie("__Host-challenge", secure=True, httponly=True)
            return {"ok": True}
        if pin:
            raise HTTPException(401, "Проверьте код")
        if await redis.exists("pending:" + code):
            return {"code": code, "bot": env["BOT_USERNAME"]}
    secret = secrets.token_hex(32)
    code = hashlib.sha256(secret.encode()).hexdigest()[:48]
    await redis.set("pending:" + code, 1, ex=180)
    res.set_cookie(
        "__Host-challenge",
        secret,
        secure=True,
        httponly=True,
        samesite="strict",
        max_age=180,
    )
    return {"code": code, "bot": env["BOT_USERNAME"]}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    key: UUID
    id: int | None = Field(None, gt=0, lt=2147483647)
    target: int | None = Field(None, gt=0, lt=2**53)
    amount: int | None = Field(None, ge=-(10**12), le=10**12)
    minutes: int | None = Field(None, gt=0, le=11520)
    note: str | None = Field(None, max_length=5000)
    decision: Literal["approved", "rejected", "paid", "archive"] | None = None
    proof: str | None = Field(
        None, max_length=1500, pattern=r"^https://[a-zA-Z0-9.-]+/[^\s]+$"
    )


async def roblox(url, data=None):
    r = await (http.post(url, json=data) if data else http.get(url))
    if r.is_error:
        raise HTTPException(502, "Roblox временно недоступен")
    return r.json()


async def identity(req: Request):
    raw = req.headers.get("x-telegram")
    if raw:
        try:
            uid = authenticate(raw, env["BOT_TOKEN"])
        except HTTPException:
            await alert("Неверная подпись или срок Telegram")
            raise
    else:
        uid = int(
            await redis.get(
                private_key("session", req.cookies.get("__Host-session", ""))
            )
            or 0
        )
        if uid <= 0:
            raise HTTPException(401, "Войдите через Telegram")
    await limit(f"user:{uid}", 60, 60)
    return uid


def sanitize(data):
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as img:
            if img.width * img.height > 12000000:
                raise ValueError
            out = BytesIO()
            img.convert("RGB").save(out, "JPEG", quality=88)
            return out.getvalue()
    except (ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(400, "Проверьте изображение, максимум 12 Мп")


def supabase_headers():
    k = env["SUPABASE_SERVICE_ROLE_KEY"]
    if k.startswith("sb_secret_"):
        return {"apikey": k}
    if not k.startswith("eyJ") or k.count(".") != 2:
        raise RuntimeError("Invalid Supabase server key format")
    return {"apikey": k, "Authorization": "Bearer " + k}


@app.post("/upload")
async def upload(req: Request):
    uid = await identity(req)
    await limit(f"uploads:{uid}", 10, 600)
    if not (await rpc(uid, "state")).get("me"):
        raise HTTPException(403)
    if upload_slots.locked():
        raise HTTPException(429, "Повторите загрузку позже")
    async with upload_slots:
        data = await run_in_threadpool(sanitize, await req.body())
    path = f"{uid}/" + secrets.token_hex(18) + ".jpg"
    r = await http.post(
        env["SUPABASE_URL"].rstrip("/") + "/storage/v1/object/eh-evidence/" + path,
        content=data,
        headers={**supabase_headers(), "Content-Type": "image/jpeg"},
    )
    if r.is_error:
        raise HTTPException(502, "Загрузка не удалась")
    return {"proof": "https://evidence.invalid/" + path}


@app.post("/api/{op}")
async def api(op: str, req: Request, body: Input):
    uid = await identity(req)
    prefix = "https://evidence.invalid/"
    if op == "evidence":
        state = await rpc(uid, "state")
        if not any(
            row["proof"] == body.proof
            for group in ("work", "inbox")
            for row in state.get(group) or []
        ):
            raise HTTPException(403)
        if not re.fullmatch(
            r"https://evidence[.]invalid/[0-9]+/[a-f0-9]{36}[.]jpg", body.proof or ""
        ):
            raise HTTPException(400)
        base = env["SUPABASE_URL"].rstrip("/") + "/storage/v1"
        r = await http.post(
            base + "/object/sign/eh-evidence/" + body.proof[len(prefix) :],
            headers=supabase_headers(),
            json={"expiresIn": 120},
        )
        if r.is_error:
            raise HTTPException(404, "Скриншот недоступен")
        return {"url": base + r.json()["signedURL"]}
    if (
        body.proof
        and body.proof.startswith(prefix)
        and not body.proof.startswith(prefix + str(uid) + "/")
    ):
        raise HTTPException(403)
    if op not in [
        "state",
        "challenge",
        "verify",
        "start",
        "stop",
        "report",
        "withdraw",
        "process",
        "review",
        "check",
        "assign",
        "faction",
        "bonus",
        "cash",
    ]:
        raise HTTPException(404)
    if op in ("cash", "bonus", "process", "review", "check", "assign", "faction"):
        await limit("admin:" + str(uid), 20, 60)
    if op in ("challenge", "verify", "report", "withdraw", "start"):
        await limit(
            f"{uid}:{op}",
            3 if op in ("withdraw", "start") else 5,
            900 if op in ("challenge", "verify") else 600,
        )
    if op == "challenge":
        if not re.fullmatch("[A-Za-z0-9_]{3,20}", body.note or ""):
            raise HTTPException(400, "Проверьте ник")
        found = (
            await roblox(
                "https://users.roblox.com/v1/usernames/users",
                {"usernames": [body.note], "excludeBannedUsers": True},
            )
        )["data"]
        if not found:
            raise HTTPException(404, "Игрок не найден")
        code = "EH-" + secrets.token_hex(6).upper()
        await rpc(
            uid,
            op,
            {
                "target": found[0]["id"],
                "note": hashlib.sha256(code.encode()).hexdigest(),
            },
        )
        return {"code": code}
    if op == "verify":
        c = await rpc(uid, "lookup")
        if not c:
            raise HTTPException(409, "Получите новый код")
        rid = c["rid"]
        user = await roblox(f"https://users.roblox.com/v1/users/{rid}")
        if user["id"] != rid or not any(
            hmac.compare_digest(hashlib.sha256(x.encode()).hexdigest(), c["digest"])
            for x in re.findall(r"\bEH-[A-F0-9]{12}\b", user["description"])
        ):
            raise HTTPException(409, "Код не найден в About")
        avatar = None
        try:
            avatar = (
                await roblox(
                    f"https://thumbnails.roblox.com/v1/users/avatar-headshot?userIds={rid}&size=150x150&format=Png"
                )
            )["data"][0]["imageUrl"]
        except Exception:
            pass
        return await rpc(
            uid,
            op,
            {
                "target": rid,
                "note": c["digest"],
                "name": user["name"],
                "avatar": avatar,
            },
        )
    return await rpc(uid, op, body.model_dump(mode="json", exclude_none=True))


def mount_frontend():
    app.mount(
        "/", StaticFiles(directory="web/dist", html=True, check_dir=False), name="web"
    )


if env.get("PORTAL_SINGLE_INSTANCE") != "1":
    mount_frontend()
