"""Browser authorization with PKCE. Credentials are scoped to this process."""
import hashlib
import hmac
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

from minecraft_launcher_lib import microsoft_account as msa
from minecraft_launcher_lib.exceptions import AccountNotOwnMinecraft, AzureAppNotPermitted
from installer import Cancelled


def offline(name):
    data = hashlib.md5(("OfflinePlayer:" + name).encode()).digest()
    return {"username": name, "uuid": uuid.UUID(bytes=data, version=3).hex, "token": "0"}


def login(client, stop):
    try:
        client = str(uuid.UUID(client))
    except ValueError:
        raise ValueError("请填写有效的 Microsoft 应用客户端 ID") from None
    code = None

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal code
            q = parse_qs(urlsplit(self.path).query)
            if not hmac.compare_digest(q.get("state", [""])[0].encode(), state.encode()):
                self.send_error(400)
                return
            code = q.get("code", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("请返回云杉启动器查看登录结果。可以关闭此窗口。".encode())

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 0.4
        redirect = f"http://localhost:{server.server_port}/"
        url, state, verifier = msa.get_secure_login_data(client, redirect)
        if not webbrowser.open(url):
            raise ValueError("无法打开默认浏览器")
        until = time.monotonic() + 180
        while code is None and time.monotonic() < until and not stop.is_set():
            server.handle_request()
    if stop.is_set():
        raise Cancelled()
    if not code:
        raise ValueError("登录已取消或超时")
    try:
        result = msa.complete_login(client, None, redirect, code, verifier)
        return dict(username=result["name"], uuid=result["id"], token=result["access_token"])
    except AccountNotOwnMinecraft:
        raise ValueError("没有找到此账号的 Java 版游戏档案") from None
    except AzureAppNotPermitted:
        raise ValueError("应用未获 Minecraft 服务授权，请检查客户端 ID") from None
    except Exception:
        raise ValueError("登录失败，请检查网络、应用授权及 Xbox 档案") from None
