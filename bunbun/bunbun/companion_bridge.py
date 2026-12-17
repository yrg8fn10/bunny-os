"""bunbun-bridge: the Deck-side bridge for Bun Bun's pocket presence (M1).

Bun Bun stays ON the Deck, her home; her brain stays there too. This little
local service sits next to the agent (loopback 127.0.0.1:8422) and speaks for
her on the home network, so the phone app can pair, read her status, and chat
with her. Fully local: home network only, no cloud, no accounts, no keys.

Pairing: the bridge mints a one-time pairing code at first start and writes it
to its state file (the Deck shows it; the QR comes with the companion UI).
The phone sends it once and gets a session token; every other request carries
that token. A wrong code is refused and throttled.

M1 keeps the transport plain HTTP on the trusted home LAN; the self-signed TLS
pairing cert is the M2 hardening step (recorded in the architecture doc).
"""
from __future__ import annotations

import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

LOG = logging.getLogger("bunbun.bridge")

MAX_BODY = 256 * 1024
PAIR_ATTEMPT_WINDOW = 60.0
PAIR_MAX_ATTEMPTS = 5
AGENT_TIMEOUT = 30.0


def default_state_dir(env: dict[str, str] | None = None) -> Path:
    import os
    e = env if env is not None else os.environ
    base = e.get("BUNBUN_BRIDGE_STATE") or e.get("XDG_STATE_HOME") \
        or str(Path.home() / ".local" / "state")
    return Path(base) / "bunbun-bridge"


class PairingStore:
    """The one-time pairing code and the paired session token, persisted."""

    def __init__(self, state_dir: Path | None = None):
        self.state_dir = Path(state_dir) if state_dir else default_state_dir()
        self.token_file = self.state_dir / "session-token"
        self.code_file = self.state_dir / "pairing-code"
        self._lock = threading.RLock()  # reentrant: redeem() calls current_code() while holding it
        self._attempts: list[float] = []

    # -- pairing code ------------------------------------------------------
    def current_code(self) -> str:
        """The live pairing code, minting one if none exists."""
        with self._lock:
            code = self._read(self.code_file)
            if not code:
                code = f"{secrets.randbelow(1000000):06d}"
                self._write(self.code_file, code)
            return code

    def rotate_code(self) -> str:
        with self._lock:
            code = f"{secrets.randbelow(1000000):06d}"
            self._write(self.code_file, code)
            return code

    # -- session token -----------------------------------------------------
    def token(self) -> str:
        with self._lock:
            token = self._read(self.token_file)
            if not token:
                token = secrets.token_urlsafe(32)
                self._write(self.token_file, token)
            return token

    def paired(self) -> bool:
        return self.token_file.is_file()

    # -- the one-time exchange ---------------------------------------------
    def redeem(self, code: str, client: str = "") -> str | None:
        """Trade a correct one-time code for the session token."""
        now = time.monotonic()
        with self._lock:
            self._attempts = [t for t in self._attempts if now - t < PAIR_ATTEMPT_WINDOW]
            if len(self._attempts) >= PAIR_MAX_ATTEMPTS:
                LOG.warning("pairing throttled from %s", client or "unknown")
                return None
            self._attempts.append(now)
            if not secrets.compare_digest(str(code or "").strip(),
                                          self.current_code()):
                LOG.info("pairing refused from %s", client or "unknown")
                return None
            # the code is spent: a fresh one is minted for the next phone
            self.rotate_code()
            return self.token()

    # -- file plumbing -------------------------------------------------------
    def _read(self, path: Path) -> str:
        try:
            return path.read_text("utf-8").strip()
        except OSError:
            return ""

    def _write(self, path: Path, value: str) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(value + "\n", "utf-8")
            path.chmod(0o600)
        except OSError as exc:
            LOG.warning("pairing state write failed: %s", exc)


class AgentProxy:
    """The loopback hop to Bun Bun's agent (the one that talks to her brain)."""

    def __init__(self, base_url: str = "http://127.0.0.1:8422"):
        self.base_url = base_url.rstrip("/")

    def request(self, method: str, path: str, body: dict[str, Any] | None = None,
                timeout: float = AGENT_TIMEOUT) -> tuple[int, dict[str, Any]]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            self.base_url + path, data=data, method=method,
            headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            except Exception:
                return exc.code, {"ok": False, "error": f"agent HTTP {exc.code}"}
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            return 502, {"ok": False, "error": f"agent unreachable: {exc}"}


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "bunbun-bridge/0.1"
    sys_version = ""
    store: PairingStore
    agent: AgentProxy

    # -- plumbing ------------------------------------------------------------
    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-BunBun-Token")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        LOG.debug("%s %s", self.address_string(), fmt % args)

    def _token_ok(self) -> bool:
        given = self.headers.get("X-BunBun-Token", "")
        return bool(given) and secrets.compare_digest(given, self.store.token())

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ValueError("bad content length") from None
        if length > MAX_BODY:
            raise ValueError("body too large")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("body is not JSON") from None
        if not isinstance(body, dict):
            raise ValueError("body must be a JSON object")
        return body

    def _proxy(self, method: str, path: str, body: dict[str, Any] | None = None) -> None:
        status, payload = self.agent.request(method, path, body)
        self._json(status, payload)

    # -- routes ----------------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self._json_done_headers()

    def _json_done_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-BunBun-Token")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        route = urlparse(self.path).path
        if route in {"/bridge/health", "/health"}:
            ok, payload = self._agent_health()
            self._json(200 if ok else 502, payload)
            return
        if not self._token_ok():
            self._json(401, {"ok": False, "error": "pair first"})
            return
        if route in {"/bridge/status", "/status"}:
            self._proxy("GET", "/v1/status")
        elif route in {"/bridge/state", "/state"}:
            self._proxy("GET", "/v1/state")
        else:
            self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        route = urlparse(self.path).path
        try:
            body = self._read_json()
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        if route in {"/bridge/pair", "/pair"}:
            token = self.store.redeem(str(body.get("code", "")),
                                      client=self.address_string())
            if token:
                self._json(200, {"ok": True, "paired": True, "token": token})
            else:
                self._json(403, {"ok": False, "error": "pairing refused"})
            return
        if not self._token_ok():
            self._json(401, {"ok": False, "error": "pair first"})
            return
        if route in {"/bridge/chat", "/chat"}:
            text = str(body.get("text", ""))
            if not text.strip():
                self._json(400, {"ok": False, "error": "text is required"})
                return
            self._proxy("POST", "/v1/command", {"text": text})
        elif route in {"/bridge/say", "/say"}:
            self._proxy("POST", "/v1/say", {
                "text": str(body.get("text", "")),
                "emotion": body.get("emotion"),
                "intensity": body.get("intensity"),
            })
        else:
            self._json(404, {"ok": False, "error": "not found"})

    def _agent_health(self) -> tuple[bool, dict[str, Any]]:
        status, health = self.agent.request("GET", "/health", timeout=5.0)
        ok = status == 200 and bool(health.get("ok", True))
        payload = {"ok": ok, "bridge": "0.1", "agent": health}
        return ok, payload


class BridgeServer:
    """Runs the bridge on the home network and nothing else."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8423,
                 store: PairingStore | None = None,
                 agent: AgentProxy | None = None):
        self.store = store or PairingStore()
        self.agent = agent or AgentProxy()
        handler = type("BoundHandler", (BridgeHandler,),
                       {"store": self.store, "agent": self.agent})
        self.httpd = ThreadingHTTPServer((host, port), handler)
        self.httpd.daemon_threads = True

    @property
    def port(self) -> int:
        return self.httpd.server_address[1]

    def serve_forever(self) -> None:
        self.httpd.serve_forever()

    def shutdown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def main() -> None:
    import argparse
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description="Bun Bun's companion bridge")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8423)
    parser.add_argument("--agent", default="http://127.0.0.1:8422")
    args = parser.parse_args()
    store = PairingStore()
    bridge = BridgeServer(host=args.host, port=args.port,
                          store=store, agent=AgentProxy(args.agent))
    code = store.current_code()
    LOG.info("bunbun-bridge listening on %s:%d", args.host, bridge.port)
    print(f"Bun Bun pairing code: {code}", flush=True)
    try:
        bridge.serve_forever()
    except KeyboardInterrupt:
        bridge.shutdown()


if __name__ == "__main__":
    main()
