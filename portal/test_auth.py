import os, unittest, time, hashlib, hmac, base64, json
from unittest.mock import patch
from urllib.parse import urlencode
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

os.environ.update(REDIS_URL="redis://localhost", BOT_TOKEN="1:localtest")
from main import authenticate, HTTPException, supabase_headers


class Auth(unittest.TestCase):
    def test_both_signatures(self):
        key = Ed25519PrivateKey.generate()
        token = "1:localtest"

        def canonical(d):
            return "\n".join(f"{k}={d[k]}" for k in sorted(d))

        def sign_hmac(d):
            sec = hmac.digest(b"WebAppData", token.encode(), "sha256")
            return urlencode(
                dict(
                    d,
                    hash=hmac.new(
                        sec, canonical(d).encode(), hashlib.sha256
                    ).hexdigest(),
                )
            )

        with patch("main.TELEGRAM_KEY", key.public_key()):
            for age in (0, 4000):
                d = dict(
                    auth_date=str(int(time.time()) - age), user=json.dumps({"id": 42})
                )
                sig = key.sign(("1:WebAppData\n" + canonical(d)).encode())
                d["signature"] = base64.urlsafe_b64encode(sig).decode().rstrip("=")
                if age:
                    self.assertRaises(HTTPException, authenticate, sign_hmac(d), token)
                else:
                    self.assertEqual(authenticate(sign_hmac(d), token), 42)
                self.assertRaises(
                    HTTPException, authenticate, urlencode(dict(d, hash="bad")), token
                )
                d["user"] = json.dumps({"id": 99})
                self.assertRaises(HTTPException, authenticate, sign_hmac(d), token)
                del d["signature"]
                self.assertRaises(HTTPException, authenticate, sign_hmac(d), token)

    def test_server_key(self):
        with patch.dict(os.environ, SUPABASE_SERVICE_ROLE_KEY="sb_secret_test"):
            self.assertEqual(supabase_headers(), {"apikey": "sb_secret_test"})
        with patch.dict(os.environ, SUPABASE_SERVICE_ROLE_KEY="sb_publishable_test"):
            self.assertRaises(RuntimeError, supabase_headers)
