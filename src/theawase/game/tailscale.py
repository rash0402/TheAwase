"""Tailscale を通して iPhone とつなぐための補助（tailscale コマンドを呼ぶだけ）。

端末どうしの通信を止めている Wi-Fi でも、両方が同じ tailnet にいれば届く。
"""

from __future__ import annotations

import atexit
import ipaddress
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

APP_CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"  # App Store 版の Mac アプリに入っているコマンド
CGNAT = ipaddress.ip_network("100.64.0.0/10")  # Tailscale が端末に割り当てる範囲
SERVE_PORT = 10443


def is_tailscale_address(host: str) -> bool:
    if host.endswith(".ts.net"):
        return True
    try:
        return ipaddress.ip_address(host) in CGNAT
    except ValueError:
        return False


def _env() -> dict[str, str]:
    return {**os.environ, "TAILSCALE_BE_CLI": "1"}  # Mac アプリの画面ではなくコマンドとして動かす


@dataclass
class Tailnet:
    cli: str
    address: str  # この機械の 100.x.y.z
    name: str  # MagicDNS 名（末尾の点なし）
    https: bool  # tailnet で HTTPS の証明書が有効か
    phone_online: bool  # iPhone / iPad が接続中か


def parse_status(cli: str, raw: str) -> Tailnet | None:
    """`tailscale status --json` を読む。動いていない・形式が違えば None。"""
    try:
        m = json.loads(raw)
        if m.get("BackendState") != "Running":
            return None
        me = m["Self"]
        address = next(a for a in me["TailscaleIPs"] if "." in a)
        peers = (m.get("Peer") or {}).values()
        return Tailnet(cli, address, str(me.get("DNSName") or "").rstrip("."), bool(m.get("CertDomains")),
                       any(p.get("OS") == "iOS" and p.get("Online") for p in peers))
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return None


def find() -> Tailnet | None:
    cli = shutil.which("tailscale") or (APP_CLI if os.path.exists(APP_CLI) else None)
    if cli is None:
        return None
    try:
        r = subprocess.run([cli, "status", "--json"], capture_output=True, text=True, timeout=4, env=_env())
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_status(cli, r.stdout)


class Serve:
    """`tailscale serve` を動かしている間だけ、正規の証明書の HTTPS で port を tailnet の中に出す。

    --bg を付けないので、終われば設定は残らない。初めて使うと、この機械の名前が証明書の公開台帳
    （Certificate Transparency）に載るため、利用者が --phone-tailscale で選んだときだけ使う。
    """

    def __init__(self, net: Tailnet | None, port: int):
        if net is None:
            raise RuntimeError("Tailscale が動いていないか、tailscale コマンドが見つかりません")
        if not net.https or not net.name:
            raise RuntimeError("tailnet の HTTPS が無効です。Tailscale 管理画面の DNS で Enable HTTPS を選んでください")
        self._log = tempfile.TemporaryFile("w+")
        self._proc = subprocess.Popen([net.cli, "serve", f"--https={SERVE_PORT}", f"https+insecure://127.0.0.1:{port}"],
                                      stdin=subprocess.DEVNULL, stdout=self._log, stderr=subprocess.STDOUT, env=_env())
        atexit.register(self.close)
        self.base = f"https://{net.name}:{SERVE_PORT}"
        try:
            self._proc.wait(1.5)
        except subprocess.TimeoutExpired:
            return  # 動き続けている = 受け付け中
        self._log.seek(0)
        raise RuntimeError(f"tailscale serve を始められません: {self._log.read().strip()[-200:]}")

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
