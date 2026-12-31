"""iPhone の Safari に操作のページを配り、姿勢を受け取る HTTPS サーバ（標準ライブラリだけで動く）。

- Safari が姿勢を渡すのは HTTPS のページだけなので、自己署名の証明書を最初に一度作って使い回す（~/.theawase/phone/）。
- 送信は WebSocket ではなく小さな POST の繰り返しにする。iOS の Safari は、警告を越えて開いた自己署名のページでも
  WebSocket（wss）の接続は拒むため。接続は保ったまま（keep-alive）なので、1 回ごとの接続し直しはない。
- 同じ LAN の他人が操作できないよう、アドレスに乱数の合言葉を含める。
"""

from __future__ import annotations

import ipaddress
import json
import logging
import math
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from theawase.game import tailscale
from theawase.game.phone import PhoneStream, PhoneView

log = logging.getLogger(__name__)
STATE_DIR = Path.home() / ".theawase" / "phone"
PAGE = Path(__file__).with_name("phone_page.html")
MAX_BODY = 32 * 1024
CERT_DAYS = 800  # Apple は 825 日を超えるサーバ証明書を受け付けない


STAGES = ("none", "tcp", "page", "open", "ask", "denied", "silent", "ready")  # 接続がどこまで進んだか


def _route_address() -> str | None:
    """外へ出る経路に使われる IPv4 アドレス（経路を引くだけで、何も送らない）。VPN があるとその側になる。"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return None


def pick_addresses(ifconfig: str, route: str | None, net: tailscale.Tailnet | None = None) -> list[str]:
    """ifconfig の出力から、iPhone が届きそうな順に並べた IPv4 アドレス。

    Wi-Fi・有線（en*）と、Mac 側で共有したネットワーク（bridge*）の私設アドレスを先にし、VPN（utun など）は最後に回す。
    Tailscale のアドレスは、iPhone が同じ tailnet に接続中なら先頭（Wi-Fi が端末どうしの通信を止めていても届く）、
    そうでなければ LAN の次。
    """
    found: list[tuple[int, str]] = []
    name = ""
    for line in ifconfig.splitlines():
        if m := re.match(r"(\S+?):\s", line):
            name = m[1]
        elif m := re.match(r"\s+inet (?:addr:)?(\d+\.\d+\.\d+\.\d+)", line):
            ip = ipaddress.ip_address(m[1])
            if ip.is_loopback or ip.is_link_local:
                continue
            tunnel = re.match(r"utun|tun|tap|ppp|ipsec|wg|docker|veth|vmnet", name) is not None
            local = re.match(r"en|eth|wl", name) is not None
            if tailscale.is_tailscale_address(m[1]):
                found.append((3, m[1]))
                continue
            found.append((4 * tunnel + 2 * (not local) + (m[1] != route), m[1]))
    out = [a for _, a in sorted(found, key=lambda f: f[0])]
    if route and route not in out:
        out.append(route)
    if net is not None and (net.phone_online or net.address not in out):
        out = [net.address] + out if net.phone_online else out + [net.address]
    return list(dict.fromkeys(out)) or ["127.0.0.1"]


def lan_addresses(net: tailscale.Tailnet | None = None) -> list[str]:
    exe = shutil.which("ifconfig") or "/sbin/ifconfig"
    try:
        out = subprocess.run([exe], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    return pick_addresses(out, _route_address(), net)


def ensure_certificate(hosts: list[str], state_dir: Path = STATE_DIR) -> tuple[Path, Path]:
    """hosts をすべて含む自己署名証明書（証明書, 秘密鍵）。なければ・アドレスが変わったら・期限が近ければ作る。"""
    state_dir.mkdir(parents=True, exist_ok=True)
    state_dir.chmod(0o700)
    cert, key, names = state_dir / "server.crt", state_dir / "server.key", state_dir / "server.hosts"
    if cert.exists() and key.exists() and names.exists() and set(hosts) <= set(names.read_text().split()) \
            and time.time() - cert.stat().st_mtime < (CERT_DAYS - 30) * 86400:
        return cert, key
    exe = shutil.which("openssl")
    if exe is None:
        raise RuntimeError("openssl が見つからないので、iPhone 用の証明書を作れません")

    def san(h: str) -> str:
        try:
            return f"IP:{ipaddress.ip_address(h)}"
        except ValueError:
            return f"DNS:{h}"

    conf = state_dir / "openssl.cnf"
    conf.write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n"
        f"[dn]\nCN=TheAwase\n[ext]\nsubjectAltName={','.join(map(san, hosts))}\nextendedKeyUsage=serverAuth\n"
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n", encoding="utf-8")
    key.touch(mode=0o600)
    names.unlink(missing_ok=True)
    r = subprocess.run([exe, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", str(CERT_DAYS),
                        "-config", str(conf), "-keyout", str(key), "-out", str(cert)], capture_output=True, text=True)
    if r.returncode != 0:
        cert.unlink(missing_ok=True)
        raise RuntimeError(f"iPhone 用の証明書を作れません: {r.stderr.strip()[-300:]}")
    names.write_text("\n".join(hosts))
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
    stage = m.get("g")
    return {"stage": stage if stage in STAGES[3:] else None, "sid": sid, "samples": samples, "cmds": cmds, "rtt": rtt}


class PhoneServer:
    """別スレッドで動く HTTPS サーバ。受け取った標本を stream に入れ、status を端末の画面へ返す。"""

    kind = "web"
    dead = False

    def __init__(self, stream: PhoneStream, host: str | None = None, port: int = 8443, state_dir: Path = STATE_DIR,
                 clock=time.perf_counter, use_serve: bool = False):
        self.stream = stream
        self.status = ""  # 端末に出す 1 行（画面のスレッドが書き換える）
        net = tailscale.find() if use_serve or host is None else None
        self.hosts = [host] if host else lan_addresses(net)
        self.host_index = 0
        self.stage = "none"
        cert, key = ensure_certificate(self.hosts, state_dir)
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
                    outer._reached("page")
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
                    m = parse_payload(self.rfile.read(n))
                    stage = m.pop("stage")
                    res = outer.stream.push(now, **m)
                except ValueError:
                    return self._reply(400)
                if res is None:
                    return self._reply(409)
                if stage:
                    outer.stage = stage
                res["msg"] = outer.status
                self._reply(200, json.dumps(res, ensure_ascii=False).encode(), "application/json")

            def log_message(self, fmt, *args):
                log.debug(fmt, *args)

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def get_request(self):
                sock, addr = super().get_request()
                # 握手は接続ごとのスレッドで行う（途中で黙った相手に受付を止められない）
                return sock, addr

            def finish_request(self, request, client_address):
                outer._reached("tcp")
                request.settimeout(10)
                if request.recv(1, socket.MSG_PEEK) != b"\x16":  # TLS の握手でない = http:// で開いた
                    return self._to_https(request)
                with ctx.wrap_socket(request, server_side=True) as tls:
                    super().finish_request(tls, client_address)

            def _to_https(self, request) -> None:
                line = request.recv(4096).split(b"\r\n")[0].split()
                if len(line) == 3 and line[1] == f"/{token}/".encode():
                    request.sendall(f"HTTP/1.1 302 Found\r\nLocation: {outer.url}\r\nContent-Length: 0\r\n"
                                    "Connection: close\r\n\r\n".encode())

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
        self._token = token
        self._serve = None
        if use_serve:
            try:
                self._serve = tailscale.Serve(net, self.port)
            except (RuntimeError, OSError):
                self._httpd.server_close()
                raise
            self.hosts = [self._serve.base.removeprefix("https://").split(":")[0]]
        threading.Thread(target=self._httpd.serve_forever, name="phone-server", daemon=True).start()

    @property
    def url(self) -> str:
        if self._serve is not None:
            return f"{self._serve.base}/{self._token}/"
        return f"https://{self.hosts[self.host_index]}:{self.port}/{self._token}/"

    def show(self, view: PhoneView) -> None:
        self.status = view.text

    def haptic(self, name: str) -> None:
        """iPhone のブラウザはページからの振動に対応していないので、何もしない。"""

    def next_host(self) -> None:
        """案内するアドレスを次の候補にする（Mac に複数のネットワークがあり、最初の候補では届かないとき）。"""
        self.host_index = (self.host_index + 1) % len(self.hosts)

    def _reached(self, stage: str) -> None:
        """接続の段階を進める。先の段階まで進んでいれば戻さない（ページを開き直したときだけ page に戻す）。"""
        if stage == "page" or STAGES.index(stage) > STAGES.index(self.stage):
            self.stage = stage

    def close(self) -> None:
        if self._serve is not None:
            self._serve.close()
        self._httpd.shutdown()
        self._httpd.server_close()
