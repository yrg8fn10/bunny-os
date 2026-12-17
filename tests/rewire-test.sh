#!/usr/bin/env bash
# bunny-rewire + taskbar single-instance regression tests
set -u
cd "$(dirname "$0")/.."
fail=0
t() { if [[ "$1" == "ok" ]]; then echo "ok   - $2"; else echo "FAIL - $2"; fail=1; fi; }

tmp="$(mktemp -d)"
mkdir -p "$tmp/bin" "$tmp/lib/bunhud/assets"
echo 'print(1)' > "$tmp/lib/bunhud/bunhud.py"

DESTDIR="$tmp/root" BIN="$tmp/bin/taskbar" LIB="$tmp/lib" APPS="$tmp/apps" \
  bash system/bin/bunny-rewire >"$tmp/out.log" 2>&1
# pre33+ contract: the autostart entry is retired; the systemd user unit
# owns the dock now (systemctl restarts it when it crashes).
grep -q "bunny-taskbar.desktop retired" "$tmp/out.log" \
  && [[ ! -f "$tmp/root/etc/xdg/autostart/bunny-taskbar.desktop" ]] \
  && t ok "rewire retires the old taskbar autostart entry" \
  || t no "rewire autostart retirement"
[[ -f "$tmp/root/usr/local/lib/systemd/user/bunny-taskbar.service" ]] \
  && grep -q "bunny-taskbar" "$tmp/root/usr/local/lib/systemd/user/bunny-taskbar.service" \
  && t ok "rewire installs the taskbar user unit under DESTDIR" \
  || t no "taskbar user unit wiring"
[[ -f "$tmp/root/etc/xdg/autostart/bunny-os-setup.desktop" ]] \
  && t ok "rewire wires the setup wizard while setup is pending" \
  || t no "setup wizard wiring"

mkdir -p "$tmp/root/var/lib/bunny" && touch "$tmp/root/var/lib/bunny/.oobe-done"
DESTDIR="$tmp/root" BIN="$tmp/bin/taskbar" LIB="$tmp/lib" APPS="$tmp/apps" \
  bash system/bin/bunny-rewire >"$tmp/out2.log" 2>&1
[[ ! -f "$tmp/root/etc/xdg/autostart/bunny-os-setup.desktop" ]] \
  && t ok "finished setup clears the wizard autostart" \
  || t no "wizard cleared"

[[ -f "$tmp/root/usr/local/lib/systemd/user/bunny-bunhud.service" ]] \
  && grep -q "bunhud.py" "$tmp/root/usr/local/lib/systemd/user/bunny-bunhud.service" \
  && t ok "rewire installs the bunhud user unit under DESTDIR" \
  || t no "bunhud unit wiring"
grep -q "systemctl not run" "$tmp/out.log" \
  && t ok "DESTDIR mode skips systemctl for bunhud" \
  || t no "bunhud DESTDIR systemctl skip"

# The "Return to Gaming Mode" button: bunny-rewire shadows Valve's
# steam.desktop so the tray item opens the Bunny session, and captures
# Valve's original Exec line for the fallback.
mkdir -p "$tmp/root/usr/share/applications"
cat >"$tmp/root/usr/share/applications/steam.desktop" <<'EOF'
[Desktop Entry]
Name=Steam
Exec=/usr/bin/steam %U

[Desktop Action ReturnToGamingMode]
Name=Return to Gaming Mode
Exec=steam -tenfoot
EOF
# Staging run: with DESTDIR set, APPS is the prefix-relative install path
# (install.sh passes no override, so this is the shipping shape).
R3APPS="/usr/local/share/applications"
DESTDIR="$tmp/root" BIN="$tmp/bin/taskbar" LIB="$tmp/lib" APPS="$R3APPS" \
  bash system/bin/bunny-rewire >"$tmp/out3.log" 2>&1
grep -q "steam.desktop shadowed" "$tmp/out3.log" \
  && t ok "rewire shadows steam.desktop for the return-to-gaming button" \
  || t no "steam.desktop shadowing"
[[ "$(cat "$tmp/root/var/lib/bunny/return-to-gaming-orig" 2>/dev/null)" == "steam -tenfoot" ]] \
  && t ok "Valve's original gaming-mode command is captured for fallback" \
  || t no "fallback capture"
grep -q 'Exec=.*bunny-return-to-gaming' "$tmp/root/$R3APPS/steam.desktop" \
  && t ok "shadow's gaming-mode action points at the bunny button script" \
  || t no "shadow action exec"
grep -q 'Exec=/usr/bin/steam %U' "$tmp/root/$R3APPS/steam.desktop" \
  && t ok "shadow keeps Steam's normal desktop entry untouched" \
  || t no "shadow keeps main entry"
# Updater path: a Steam package update changes the live copy; the next rewire
# re-reads it, so the saved fallback tracks Valve, not a stale snapshot.
sed -i 's/^Exec=steam -tenfoot$/Exec=steam -tenfoot -systemcompat/' \
  "$tmp/root/usr/share/applications/steam.desktop"
DESTDIR="$tmp/root" BIN="$tmp/bin/taskbar" LIB="$tmp/lib" APPS="$R3APPS" \
  bash system/bin/bunny-rewire >"$tmp/out4.log" 2>&1
grep -q "steam -tenfoot -systemcompat" "$tmp/root/var/lib/bunny/return-to-gaming-orig" \
  && t ok "a Steam update is re-read on the next rewire (fallback stays current)" \
  || t no "fallback re-read on update"

# Bazzite-shaped steam.desktop: Valve's copy ships NO ReturnToGamingMode
# action at all. The shadow must ADD the action (button exists and works)
# with steam -tenfoot saved as the fallback, never leave the button missing.
cat >"$tmp/root/usr/share/applications/steam.desktop" <<'EOF'
[Desktop Entry]
Name=Steam
Exec=/usr/bin/steam %U
EOF
DESTDIR="$tmp/root" BIN="$tmp/bin/taskbar" LIB="$tmp/lib" APPS="$R3APPS" \
  bash system/bin/bunny-rewire >"$tmp/out5.log" 2>&1
grep -q "shadowed with the action added" "$tmp/out5.log" \
  && t ok "rewire adds the gaming-mode action when Valve's copy has none" \
  || t no "action-added shadowing"
grep -q 'Exec=.*bunny-return-to-gaming' "$tmp/root/$R3APPS/steam.desktop" \
  && t ok "added action points at the bunny button script" \
  || t no "added action exec"
grep -q '^Actions=.*ReturnToGamingMode' "$tmp/root/$R3APPS/steam.desktop" \
  && t ok "added action is listed under Actions= (launchers show the button)" \
  || t no "Actions= listing"
[[ "$(cat "$tmp/root/var/lib/bunny/return-to-gaming-orig" 2>/dev/null)" == "steam -tenfoot" ]] \
  && t ok "steam -tenfoot saved as fallback when nothing was captured" \
  || t no "added-action fallback capture"
# Re-run on the same missing-action source: the shadow regenerates from the
# live copy, so the action section must appear exactly once.
DESTDIR="$tmp/root" BIN="$tmp/bin/taskbar" LIB="$tmp/lib" APPS="$R3APPS" \
  bash system/bin/bunny-rewire >/dev/null 2>&1
[[ "$(grep -c '\[Desktop Action ReturnToGamingMode\]' "$tmp/root/$R3APPS/steam.desktop")" == "1" ]] \
  && t ok "added action stays single on re-runs (idempotent)" \
  || t no "added action idempotency"

ui="$tmp/ui"; mkdir -p "$ui"; echo '<html></html>' > "$ui/index.html"
python3 system/bin/bunny-taskbar --serve-only --port 8449 --ui "$ui" >"$tmp/tb1.log" 2>&1 &
pid=$!
sleep 1.5
python3 system/bin/bunny-taskbar --serve-only --port 8449 --ui "$ui" >"$tmp/tb2.log" 2>&1
rc2=$?
kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
grep -q "already serving" "$tmp/tb2.log" && [[ "$rc2" == 0 ]] \
  && t ok "second taskbar stands down (single instance)" \
  || t no "single instance"
rm -rf "$tmp"
exit "$fail"
