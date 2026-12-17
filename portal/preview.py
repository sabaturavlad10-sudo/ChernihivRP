"""One-process staging entry point for a single Render web instance."""

import asyncio
import hashlib
import hmac
import os
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse, JSONResponse

env = os.environ
env.setdefault("APP_URL", env.get("RENDER_EXTERNAL_URL", "").rstrip("/"))
required = [
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "BOT_TOKEN",
    "REDIS_URL",
    "ADMIN_CHAT_ID",
    "APP_URL",
]

if any(not env.get(k, "").strip() for k in required):
    app = FastAPI(openapi_url=None)

    @app.get("/health")
    async def health():
        return {"ready": False, "mode": "setup"}

    @app.get("/", response_class=HTMLResponse)
    async def setup():
        return """<!doctype html><html lang="ru"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>ChernihivRP · Подготовка</title>
        <style>body{background:radial-gradient(ellipse at top,#13564a,#041410 75%);
        color:#edfff9;display:grid;place-items:center;min-height:100svh;margin:0;
        font:17px/1.5 system-ui}main{max-width:29rem;margin:20px;padding:8%;
        border:1px solid #bcfff539;border-radius:26px;background:#ffffff09}
        b{color:#76efbe;letter-spacing:2px}h1{line-height:1.15}</style>
        <main><b>❄ CHERNIHIV RP</b><h1>Кабинет сотрудника</h1>
        <p>Готовим портал к запуску. Вход через Telegram пока закрыт.</p></main></html>"""

    @app.post("/{path:path}")
    async def unavailable(path: str):
        return JSONResponse({"detail": "Портал настраивается"}, 503)
else:
    env.setdefault(
        "WEBHOOK_SECRET",
        hmac.new(
            env["BOT_TOKEN"].encode(), b"ChernihivRP/preview/webhook/v1", hashlib.sha256
        ).hexdigest(),
    )
    if not env["WEBHOOK_SECRET"]:
        raise RuntimeError("Missing webhook secret")
    env["PORTAL_SINGLE_INSTANCE"] = "1"
    from main import app, bot, redis, http, mount_frontend
    from worker import run

    @asynccontextmanager
    async def lifespan(application):
        await redis.ping()
        account = await bot.get_me()
        env["BOT_USERNAME"] = account.username
        webhook = await bot.get_webhook_info()
        if webhook.url and webhook.url != env["APP_URL"] + "/hook":
            raise RuntimeError("This bot already has another webhook")
        task = asyncio.create_task(run())
        application.state.worker = task
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            await redis.aclose()
            await http.aclose()
            await bot.session.close()

    app.router.lifespan_context = lifespan


@app.head("/health")
async def head_health():
    return Response(status_code=200)


@app.api_route("/ready", methods=["GET", "HEAD"])
async def readiness():
    worker = getattr(app.state, "worker", None)
    if worker is not None and not worker.done():
        try:
            async with asyncio.timeout(4):
                await redis.ping()
                response = await http.get(
                    env["SUPABASE_URL"].rstrip("/") + "/rest/v1/",
                    headers={"apikey": env["SUPABASE_SERVICE_ROLE_KEY"]},
                )
                response.raise_for_status()
                return {"ready": True}
        except Exception:
            return JSONResponse({"ready": False}, status_code=503)
    return JSONResponse({"ready": False}, status_code=503)


@app.middleware("http")
async def harden(request, call_next):
    response = await call_next(request)
    response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = "no-store"
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self' https://*.telegram.org; base-uri 'none'",
    )
    return response


if env.get("PORTAL_SINGLE_INSTANCE") == "1":
    mount_frontend()
