import os, unittest, time, hashlib, hmac
from urllib.parse import urlencode

os.environ.update(REDIS_URL="redis://localhost", BOT_TOKEN="1:localtest")
from main import authenticate, HTTPException


class Auth(unittest.TestCase):
    def test_signature(self):
        token = "1:localtest"
        for age in [0, 4000]:
            d = {"auth_date": str(int(time.time()) - age), "user": '{"id":42}'}
            key = hmac.digest(b"WebAppData", token.encode(), "sha256")
            d["hash"] = hmac.new(
                key,
                "\n".join(f"{k}={v}" for k, v in d.items()).encode(),
                hashlib.sha256,
            ).hexdigest()
            if not age:
                self.assertEqual(authenticate(urlencode(d), token), 42)
            else:
                self.assertRaises(HTTPException, authenticate, urlencode(d), token)
            d["user"] = '{"id":41}'
            self.assertRaises(HTTPException, authenticate, urlencode(d), token)
