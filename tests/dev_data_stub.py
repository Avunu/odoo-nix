"""What `odoo db pull` meets besides nix-devops's service: an identity provider
that signs in one user, in the groups a file lists, a browser, and the host that
makes the copies.

    dev_data_stub.py serve PORT GROUPS_FILE    the provider
    dev_data_stub.py browse URL                follows URL to its end, with cookies
    dev_data_stub.py make SOCKET NEXT STORE    the host: each copy it is asked for
                                               is the first file in NEXT, which
                                               goes to STORE/<project>/
"""

import base64
import http.cookiejar
import http.server
import json
import socketserver
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path


class Provider(http.server.BaseHTTPRequestHandler):
    groups: Path
    nonce = ""

    def do_GET(self):
        here = f"http://{self.headers['Host']}"
        if self.path == "/.well-known/openid-configuration":
            self.answer(
                {
                    "issuer": here,
                    "authorization_endpoint": f"{here}/authorize",
                    "token_endpoint": f"{here}/token",
                }
            )
            return
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
        Provider.nonce = q.get("nonce", "")
        self.send_response(302)
        back = urllib.parse.urlencode({"code": "c", "state": q.get("state", "")})
        self.send_header("Location", f"{q.get('redirect_uri', '/')}?{back}")
        self.end_headers()

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        claims = {
            "iss": f"http://{self.headers['Host']}",
            "aud": "dev-data",
            "sub": "zoe",
            "exp": time.time() + 60,
            "nonce": Provider.nonce,
            "groups": self.groups.read_text().split(),
        }
        payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode()
        self.answer({"id_token": f"e30.{payload.rstrip('=')}.x"})

    def answer(self, value):
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Loopback(http.cookiejar.DefaultCookiePolicy):
    """A browser sends a Secure cookie to http://127.0.0.1; urllib does not."""

    def return_ok_secure(self, _cookie, _request):
        return True


class Host(socketserver.StreamRequestHandler):
    """Says the copy's name once it is in the store, or why there is none."""

    coming: Path
    store: Path

    def handle(self):
        project = self.rfile.readline().decode().strip()
        made = sorted(self.coming.iterdir())
        if made:
            (self.store / project).mkdir(parents=True, exist_ok=True)
            made[0].rename(self.store / project / made[0].name)
            said = {"name": made[0].name.split(".")[0]}
        else:
            said = {"error": "there is no snapshot of the app's data yet"}
        self.wfile.write(json.dumps(said).encode() + b"\n")


if sys.argv[1] == "serve":
    Provider.groups = Path(sys.argv[3])
    http.server.HTTPServer(("127.0.0.1", int(sys.argv[2])), Provider).serve_forever()
elif sys.argv[1] == "make":
    Host.coming, Host.store = Path(sys.argv[3]), Path(sys.argv[4])
    socketserver.UnixStreamServer(sys.argv[2], Host).serve_forever()
else:
    jar = http.cookiejar.CookieJar(Loopback())
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.open(sys.argv[2], timeout=30).read()
