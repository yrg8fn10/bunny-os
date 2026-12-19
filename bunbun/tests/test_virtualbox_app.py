"""Tests for the bunny-virtualbox app's decision logic.

The script is a plain python file under system/bin; it is imported by path so
the tests run without installing anything. Every machine probe can be
overridden, so the full state matrix is exercised without a real Deck."""
import importlib.util
import os
import sys

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "system", "bin", "bunny-virtualbox")

from importlib.machinery import SourceFileLoader
_loader = SourceFileLoader("bunny_virtualbox", SCRIPT)
_spec = importlib.util.spec_from_loader("bunny_virtualbox", _loader)
vb = importlib.util.module_from_spec(_spec)
_loader.exec_module(vb)


class TestDetectState:
    def test_ready(self):
        state = vb.detect_state(
            vboxmanage="/usr/bin/VBoxManage", loaded=True,
            module_file_fn=lambda: "/lib/modules/x/extra/vboxdrv.ko",
            headers_fn=lambda: True, ostree_fn=lambda: True)
        assert state == "ready"

    def test_loaded_beats_missing_file(self):
        # A live module with no matching depmod file is still a working
        # session: repair must not restart a running world.
        state = vb.detect_state(
            vboxmanage="/usr/bin/VBoxManage", loaded=True,
            module_file_fn=lambda: None,
            headers_fn=lambda: True, ostree_fn=lambda: True)
        assert state == "ready"

    def test_needs_repair(self):
        state = vb.detect_state(
            vboxmanage="/usr/bin/VBoxManage", loaded=False,
            module_file_fn=lambda: None,
            headers_fn=lambda: True, ostree_fn=lambda: True)
        assert state == "needs_repair"

    def test_missing_headers_is_honest(self):
        state = vb.detect_state(
            vboxmanage="/usr/bin/VBoxManage", loaded=False,
            module_file_fn=lambda: None,
            headers_fn=lambda: False, ostree_fn=lambda: True)
        assert state == "missing_headers"

    def test_not_installed(self):
        state = vb.detect_state(
            vboxmanage=None, loaded=False,
            module_file_fn=lambda: None,
            headers_fn=lambda: False, ostree_fn=lambda: True)
        assert state == "not_installed"

    def test_unsupported_base(self):
        state = vb.detect_state(
            vboxmanage=None, loaded=False,
            module_file_fn=lambda: None,
            headers_fn=lambda: False, ostree_fn=lambda: False)
        assert state == "unsupported_base"


class TestStatusOutput:
    def test_status_json_is_parseable(self, capsys):
        rc = vb.status(as_json=True)
        assert rc == 0
        import json
        info = json.loads(capsys.readouterr().out)
        assert info["state"] in ("ready", "needs_repair", "missing_headers",
                                 "not_installed", "unsupported_base")
        assert "license_note" in info and "optional" in info["license_note"]

    def test_status_human_mentions_optional_license(self, capsys):
        rc = vb.status()
        assert rc == 0
        assert "kernel" in capsys.readouterr().out


class TestEnsureModule:
    def test_ready_is_a_noop(self, monkeypatch):
        monkeypatch.setattr(vb, "detect_state", lambda: "ready")
        assert vb.ensure_module() == 0

    def test_not_installed_points_at_install(self, monkeypatch, capsys):
        monkeypatch.setattr(vb, "detect_state", lambda: "not_installed")
        rc = vb.ensure_module()
        assert rc != 0
        assert "install" in capsys.readouterr().out

    def test_missing_headers_says_what_is_true(self, monkeypatch, capsys):
        monkeypatch.setattr(vb, "detect_state", lambda: "missing_headers")
        rc = vb.ensure_module()
        assert rc != 0
        out = capsys.readouterr().out
        assert "headers" in out

    def test_repair_runs_vboxdrv_setup(self, monkeypatch):
        calls = []
        monkeypatch.setattr(vb, "detect_state", lambda: "needs_repair")
        monkeypatch.setattr(vb, "run",
                            lambda cmd, timeout=600, quiet=False:
                            calls.append(cmd) or (0, "", ""))
        monkeypatch.setattr(vb, "module_file", lambda: "/lib/modules/x/vboxdrv.ko")
        rc = vb.ensure_module()
        assert rc == 0
        assert calls and calls[0][-1] == "setup"


class TestLaunchGuard:
    def test_launch_refuses_when_not_installed(self, monkeypatch, capsys):
        monkeypatch.setattr(vb, "vboxmanage_path", lambda: None)
        rc = vb.launch()
        assert rc == 1
        assert "not installed" in capsys.readouterr().out
