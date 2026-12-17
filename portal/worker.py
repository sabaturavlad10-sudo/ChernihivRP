import asyncio

from aiogram.types import MenuButtonWebApp, WebAppInfo
from main import alert, bot, env, http, rpc


async def tick():
    data = await rpc(0, "tick")
    for j in data.get("jobs") or []:
        try:
            await bot.send_message(j["uid"], j["msg"][:4000])
            await rpc(0, "sent", {"id": j["id"]})
        except Exception:
            await alert("Не удалось доставить уведомление")
    rows = data.get("online") or []
    if not rows:
        return
    statuses = {}
    try:
        r = await http.post(
            "https://presence.roblox.com/v1/presence/users",
            json={"userIds": [a["roblox"] for a in rows]},
        )
        statuses = {
            x["userId"]: {0: "offline", 1: "online", 2: "in_game"}.get(
                x["userPresenceType"], "unknown"
            )
            for x in r.json()["userPresences"]
        }
    except Exception:
        await alert("Roblox Presence недоступен")
    for a in rows:
        await rpc(
            0, "presence", {"id": a["id"], "note": statuses.get(a["roblox"], "unknown")}
        )


async def configure_bot():
    if not env["APP_URL"].startswith("https://") or not env.get("WEBHOOK_SECRET"):
        raise RuntimeError("Missing webhook configuration")
    hook = await bot.get_webhook_info()
    if hook.url and hook.url != env["APP_URL"] + "/hook":
        raise RuntimeError("Another webhook is registered")
    await bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(
            text="Кабинет", web_app=WebAppInfo(url=env["APP_URL"])
        )
    )
    await bot.set_webhook(
        env["APP_URL"] + "/hook",
        secret_token=env["WEBHOOK_SECRET"],
        allowed_updates=["message"],
    )


async def run():
    await configure_bot()
    while True:
        try:
            await tick()
        except Exception as e:
            await alert("Ошибка worker " + type(e).__name__)
        await asyncio.sleep(20)


if __name__ == "__main__":
    asyncio.run(run())
