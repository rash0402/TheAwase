"""iPhone の Safari に操作のページを配り、姿勢を受け取る HTTPS サーバ（標準ライブラリだけで動く）。

- Safari が姿勢を渡すのは HTTPS のページだけなので、自己署名の証明書を最初に一度作って使い回す（~/.theawase/phone/）。
- 送信は WebSocket ではなく小さな POST の繰り返しにする。iOS の Safari は、警告を越えて開いた自己署名のページでも
  WebSocket（wss）の接続は拒むため。接続は保ったまま（keep-alive）なので、1 回ごとの接続し直しはない。
- 同じ LAN の他人が操作できないよう、アドレスに乱数の合言葉を含める。
"""

from __future__ import annotations

import json
import logging
import math
import secrets
import shutil
import socket
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from theawase.game.phone import PhoneStream

log = logging.getLogger(__name__)
STATE_DIR = Path.home() / ".theawase" / "phone"
PAGE = Path(__file__).with_name("phone_page.html")
MAX_BODY = 32 * 1024
CERT_DAYS = 800  # Apple は 825 日を超えるサーバ証明書を受け付けない


def lan_address() -> str:
    """この Mac の LAN 側の IPv4 アドレス（経路を引くだけで、何も送らない）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def ensure_certificate(host: str, state_dir: Path = STATE_DIR) -> tuple[Path, Path]:
    """host 用の自己署名証明書（証明書, 秘密鍵）。なければ・期限が近ければ openssl で作る。"""
    state_dir.mkdir(parents=True, exist_ok=True)
    state_dir.chmod(0o700)
    cert, key = state_dir / f"{host}.crt", state_dir / f"{host}.key"
    if cert.exists() and key.exists() and time.time() - cert.stat().st_mtime < (CERT_DAYS - 30) * 86400:
        return cert, key
    exe = shutil.which("openssl")
    if exe is None:
        raise RuntimeError("openssl が見つからないので、iPhone 用の証明書を作れません")
    try:
        socket.inet_aton(host)
        san = f"IP:{host}"
    except OSError:
        san = f"DNS:{host}"
    conf = state_dir / "openssl.cnf"
    conf.write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n"
        f"[dn]\nCN=TheAwase\n[ext]\nsubjectAltName={san}\nextendedKeyUsage=serverAuth\n"
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n", encoding="utf-8")
    key.touch(mode=0o600)
    r = subprocess.run([exe, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", str(CERT_DAYS),
                        "-config", str(conf), "-keyout", str(key), "-out", str(cert)], capture_output=True, text=True)
    if r.returncode != 0:
        cert.unlink(missing_ok=True)
        raise RuntimeError(f"iPhone 用の証明書を作れません: {r.stderr.strip()[-300:]}")
    return cert, key


def ensure_token(state_dir: Path = STATE_DIR) -> str:
    """アドレスに含める合言葉。使い回すので、iPhone のブックマークや履歴から開き直せる。"""
    f = state_dir / "token"
    if f.exists() and (t := f.read_text().strip()):
        return t
    t = secrets.token_hex(4)
    f.touch(mode=0o600)
    f.write_text(t)
    return t


def parse_payload(raw: bytes) -> dict:
    """端末からの JSON を検査して PhoneStream.push の引数にする。おかしければ ValueError。"""
    try:
        m = json.loads(raw)
        samples = [(int(q), float(t), float(a), float(b)) for q, t, a, b in m["s"]]
        cmds = [(int(i), str(n)) for i, n in m.get("c", [])]
        rtt = m.get("r")
        rtt = None if rtt is None else float(rtt) * 1e-3
        sid = str(m["id"])[:32]
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError(f"形式が違います: {exc}") from None
    if not all(math.isfinite(v) for s in samples for v in s[1:]):
        raise ValueError("有限でない値があります")
    return {"sid": sid, "samples": samples, "cmds": cmds, "rtt": rtt}


class PhoneServer:
    """別スレッドで動く HTTPS サーバ。受け取った標本を stream に入れ、status を端末の画面へ返す。"""

    def __init__(self, stream: PhoneStream, host: str | None = None, port: int = 8443, state_dir: Path = STATE_DIR,
                 clock=time.perf_counter):
        self.stream = stream
        self.status = ""  # 端末に出す 1 行（画面のスレッドが書き換える）
        host = host or lan_address()
        cert, key = ensure_certificate(host, state_dir)
        token = ensure_token(state_dir)
        page = PAGE.read_bytes()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 30
            wbufsize = -1  # 見出しと本文を 1 回で送る
            disable_nagle_algorithm = True

            def _reply(self, code: int, body: bytes = b"", ctype: str = "text/plain; charset=utf-8") -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.split("?")[0] == f"/{token}/":
                    self._reply(200, page, "text/html; charset=utf-8")
                else:
                    self._reply(404)

            def do_POST(self):
                now = clock()
                try:
                    n = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    n = -1
                if self.path != f"/{token}/s" or not 0 <= n <= MAX_BODY:
                    self.close_connection = True  # 読まずに断った本文を次の要求と取り違えない
                    return self._reply(404)
                try:
                    res = outer.stream.push(now, **parse_payload(self.rfile.read(n)))
                except ValueError:
                    return self._reply(400)
                if res is None:
                    return self._reply(409)
                res["msg"] = outer.status
                self._reply(200, json.dumps(res, ensure_ascii=False).encode(), "application/json")

            def log_message(self, fmt, *args):
                log.debug(fmt, *args)

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def get_request(self):
                sock, addr = super().get_request()
                # 握手は接続ごとのスレッドで行う（途中で黙った相手に受付を止められない）
                return ctx.wrap_socket(sock, server_side=True, do_handshake_on_connect=False), addr

            def handle_error(self, request, client_address):
                log.debug("iPhone との接続で例外", exc_info=True)  # 証明書の警告中の切断など、ふだんから起きる

        for p in range(port, port + 10):
            try:
                self._httpd = Server(("", p), Handler)
                break
            except OSError as exc:
                err = exc
        else:
            raise RuntimeError(f"ポート {port}〜{port + 9} を開けません: {err}")
        self.port = self._httpd.server_address[1]
        self.url = f"https://{host}:{self.port}/{token}/"
        threading.Thread(target=self._httpd.serve_forever, name="phone-server", daemon=True).start()

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
