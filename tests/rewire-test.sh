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
