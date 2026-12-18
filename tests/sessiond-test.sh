#!/usr/bin/env bash
# =============================================================================
#  sessiond-test.sh — the session brain, end to end (in-process, temp paths).
#
#  The Dec 18 button bug: the payload never carried bunny-sessiond, so
#  bunnyctl had no daemon to talk to and the Return to Gaming button fell
#  back to Valve's stock action forever.  This test keeps that from
#  happening again three ways: the daemon's own logic (oobe gate, engagement
#  marker, switch), and static checks that the payload stages the brain.
# =============================================================================
set -u
cd "$(dirname "$0")/.." || exit 1
ROOT="$(pwd)"

pass=0; fail=0
ok()   { pass=$((pass+1)); echo "ok  - $1"; }
bad()  { fail=$((fail+1)); echo "BAD - $1"; }

PYOUT="$(python3 - <<'PY'
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, "system/lib")
import bunny_sessiond as sd

tmp = Path(tempfile.mkdtemp())
paths = sd.Paths(
    settings=tmp / "settings.json",
    session_conf=tmp / "session.conf",
    sddm_dropin=tmp / "sddm" / "20-bunny-session.conf",
    state=tmp / "state.json",
    socket=tmp / "run" / "sessiond.sock",
    audit=tmp / "audit.log",
    runtime=tmp / "run",
    agent_url="http://127.0.0.1:1/health",
    oobe_marker=tmp / "oobe-done",
    oobe_preview_done=tmp / "run" / "oobe-preview-done",
    oobe_bootstrap=tmp / "oobe-bootstrap",
    session_engaged=tmp / "run" / ".session-managed",
    cmdline=tmp / "cmdline",
)
paths.cmdline.write_text("root=quiet\n")
svc = sd.BunnyService(paths, dry_run=True)

# 1. OOBE pending blocks a switch (the wizard holds the display first).
try:
    svc.modes.switch("gaming")
    print("FAIL: switch allowed while oobe pending")
except sd.Invalid as exc:
    print("ok-pending-gate", exc)

# 2. Marking OOBE done (the channel-upgrade policy) unlocks the switch.
paths.oobe_marker.write_text("")
res = svc.modes.switch("gaming")
print("switched", res.get("session"), res.get("changed"))

# 3. The first explicit switch engages session management.
print("engaged", paths.session_engaged.exists())

# 4. Status reports the new mode over the command layer.
st = svc.dispatch({"id": 1, "cmd": "status"}, os.geteuid())
assert st.get("ok"), st
s = st["result"]
print("mode", s["mode"], "oobe-pending", s["oobe"]["pending"],
      "settings-ok", bool(s["settings"].get("session")))
PY
)" || bad "sessiond python stage failed"

echo "$PYOUT" | grep -q "ok-pending-gate" || bad "oobe gate did not block a pending switch: $PYOUT"
echo "$PYOUT" | grep -q "switched bunny-gaming True" || bad "switch to gaming failed: $PYOUT"
echo "$PYOUT" | grep -q "engaged True" || bad "first switch did not engage session management"
echo "$PYOUT" | grep -q "mode gaming oobe-pending False settings-ok True" || bad "status wrong after switch: $PYOUT"
ok "daemon logic: oobe gate, switch, engagement, status"

[[ -f "${ROOT}/system/lib/bunny_sessiond.py" ]] || bad "repo missing system/lib/bunny_sessiond.py"
[[ -f "${ROOT}/system/units/bunny-sessiond.service" ]] || bad "repo missing system/units/bunny-sessiond.service"
grep -q "bunny_sessiond.py" "${ROOT}/scripts/build-portable.sh" || bad "build-portable does not stage the session brain"
grep -q "bunny-sessiond" "${ROOT}/packaging/portable/install.sh" || bad "install.sh does not install the session brain"
grep -q "wayland-sessions" "${ROOT}/scripts/build-portable.sh" || bad "build-portable does not stage the session files"
grep -q "wayland-sessions" "${ROOT}/packaging/portable/install.sh" || bad "install.sh does not install the session files"
ok "payload wiring: brain + unit + session files staged and installed"

echo "sessiond-test: ${pass} passed, ${fail} failed"
exit $(( fail > 0 ))
