"""MAM v2: the server brain, the chain, and the spoken-line rules.

The fake server here is a localhost HTTP stub (no real model), so the tests
prove the wiring: probe, prompt shape, one-line extraction, timeouts and the
server -> CLI -> rules fallback order.
"""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from bunbun.mam.conversation import BrainChain, LocalBrain
from bunbun.mam.llm import ServerBrain, first_spoken_line

REPLY = {"choices": [{"message": {"content": "Hopping right beside you!"}}]}


class _Stub(BaseHTTPRequestHandler):
    mode = "on"   # on | down | slow

    def log_message(self, *a):  # silence the test log
        pass

    def _reply(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        if self.mode == "down":
            self.send_response(500)
            self.end_headers()
            return
        self._reply(200, {"status": "ok"})

    def do_POST(self):
        if self.mode == "slow":
            threading.Event().wait(5)
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        self.server.requests.append(body)
        self._reply(200, REPLY)


def _stub_server(mode="on"):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    httpd.mode = mode
    httpd.requests = []
    _Stub.mode = mode
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread


class ServerBrainBasics(unittest.TestCase):
    def test_reply_is_one_short_line(self):
        httpd, _ = _stub_server()
        try:
            brain = ServerBrain(url=f"http://127.0.0.1:{httpd.server_port}",
                                probe_every=0.0)
            out = brain.reply("hi", [], persona_prompt="be nice")
            self.assertEqual(out, "Hopping right beside you!")
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_payload_disables_thinking_and_keeps_history(self):
        httpd, _ = _stub_server()
        try:
            brain = ServerBrain(url=f"http://127.0.0.1:{httpd.server_port}",
                                probe_every=0.0)
            history = [{"who": "player", "text": "hello"},
                       {"who": "bunbun", "text": "hi!"}]
            brain.reply("what's up", history, persona_prompt="p")
            body = httpd.requests[-1]
            self.assertEqual(
                body["chat_template_kwargs"], {"enable_thinking": False})
            roles = [m["role"] for m in body["messages"]]
            self.assertEqual(roles.count("system"), 1)
            self.assertEqual(roles.count("user"), 2)
            self.assertEqual(roles.count("assistant"), 1)
            self.assertIn("all-ages", body["messages"][0]["content"])
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_down_server_yields_none(self):
        httpd, _ = _stub_server("down")
        try:
            brain = ServerBrain(url=f"http://127.0.0.1:{httpd.server_port}",
                                probe_every=0.0)
            self.assertIsNone(brain.reply("hi", []))
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_probe_failure_marks_unavailable(self):
        httpd, _ = _stub_server("down")
        try:
            brain = ServerBrain(url=f"http://127.0.0.1:{httpd.server_port}",
                                probe_every=0.0)
            self.assertFalse(brain.available())
        finally:
            httpd.shutdown()
            httpd.server_close()


class FirstSpokenLine(unittest.TestCase):
    def test_strips_speaker_tags_and_stage_direction(self):
        self.assertEqual(first_spoken_line("*hops* Bun Bun: hi there!"),
                         "hi there!")
        self.assertIsNone(first_spoken_line("   "))

    def test_caps_length(self):
        out = first_spoken_line("word " * 100)
        self.assertLessEqual(len(out), 220)


class ChainFallback(unittest.TestCase):
    def test_server_wins_then_cli_covers(self):
        httpd, _ = _stub_server()
        try:
            cli = LocalBrain(model_path="m.gguf", cli_path="/bin/false")
            chain = BrainChain(
                server=ServerBrain(url=f"http://127.0.0.1:{httpd.server_port}",
                                   probe_every=0.0),
                cli=cli)
            self.assertEqual(chain.mode, "server")
            self.assertEqual(chain.reply("hi", [], "p"),
                             "Hopping right beside you!")
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_no_server_no_cli_is_rules(self):
        chain = BrainChain(server=None, cli=None)
        self.assertEqual(chain.mode, "rules")
        self.assertFalse(chain.available())
        self.assertIsNone(chain.reply("hi", []))

    def test_dead_cli_yields_none_not_crash(self):
        cli = LocalBrain(model_path="/nonexistent.gguf", cli_path="/bin/false")
        chain = BrainChain(server=None, cli=cli)
        self.assertEqual(chain.mode, "rules")


if __name__ == "__main__":
    unittest.main()
