import os
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock

os.environ.update(REDIS_URL="redis://localhost", BOT_TOKEN="1:localtest")
from main import private_key, authenticate, HTTPException
from worker import configure_bot


class Security(IsolatedAsyncioTestCase):
    def test_keys(self):
        value = "private-session-value"
        self.assertNotIn(value, private_key("session", value))
        with patch.dict(os.environ, BOT_TOKEN="1:before"):
            old = private_key("session", value)
        self.assertNotEqual(old, private_key("session", value))

    def test_duplicate(self):
        self.assertRaises(HTTPException, authenticate, "hash=a&hash=b", "test")

    async def test_menu(self):
        with (
            patch.dict(
                os.environ, APP_URL="https://example.org", WEBHOOK_SECRET="test"
            ),
            patch("worker.bot", new_callable=AsyncMock) as bot,
        ):
            bot.get_webhook_info.return_value = SimpleNamespace(
                url="https://example.net/hook"
            )
            with self.assertRaises(RuntimeError):
                await configure_bot()
            bot.set_webhook.assert_not_called()
            bot.get_webhook_info.return_value = SimpleNamespace(url="")
            await configure_bot()
            self.assertEqual(
                bot.set_chat_menu_button.call_args.kwargs["menu_button"].web_app.url,
                "https://example.org",
            )
            bot.set_webhook.assert_awaited_once()
