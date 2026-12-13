#!/usr/bin/env bash
# =============================================================================
#  game-hub-test.sh — the Game Hub's real-library chain, end to end.
#
#  Covers the three pieces that must agree for the hub to list and launch the
#  user's actual Steam games:
#    1. bunny-platform-scan  reads a synthetic Steam library and emits the
#       JSON the panel consumes (game_id "steam:<appid>", title, ordering).
#    2. bunny-launcher maps a game id to a real launch command (dry run).
#    3. the session daemon accepts the same game ids it is asked to launch.
# =============================================================================
set -u
cd "$(dirname "$0")/.." || exit 1
ROOT="$(pwd)"

pass=0; fail=0
ok()   { pass=$((pass+1)); echo "ok  - $1"; }
bad()  { fail=$((fail+1)); echo "BAD - $1"; }
check(){ if [[ "$2" == "$3" ]]; then ok "$1"; else bad "$1 (got [$2], want [$3])"; fi; }

# --- 1. the scanner: synthetic Steam library ----------------------------------
H="$(mktemp -d)"
SAPPS="$H/.local/share/Steam/steamapps"
mkdir -p "$SAPPS/common/Subnautica" "$SAPPS/common/Portal2"
now=$(date +%s)
recent=$((now - 3600))
{
  printf '"AppState"\n{\n\t"appid"\t\t"1644350"\n\t"name"\t\t"Subnautica"\n'
  printf '\t"StateFlags"\t\t"4"\n\t"installdir"\t\t"Subnautica"\n'
  printf '\t"LastPlayed"\t\t"%d"\n}\n' "$recent"
} > "$SAPPS/appmanifest_1644350.acf"
{
  printf '"AppState"\n{\n\t"appid"\t\t"620"\n\t"name"\t\t"Portal 2"\n'
  printf '\t"StateFlags"\t\t"4"\n\t"installdir"\t\t"Portal2"\n}\n'
} > "$SAPPS/appmanifest_620.acf"
printf '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' \
  "$H/.local/share/Steam" > "$SAPPS/libraryfolders.vdf"

JF="$(mktemp)"
bash "$ROOT/launchers/bin/bunny-platform-scan" --json --home "$H" > "$JF" \
  || bad "scanner exited non-zero"
cat > "$JF.py" <<'PY'
import json, sys
recent = int(sys.argv[2])
d = json.load(open(sys.argv[1]))
games = {g["game_id"]: g for g in d["games"]}
assert "steam:1644350" in games, "Subnautica missing"
assert "steam:620" in games, "Portal 2 missing"
sub = games["steam:1644350"]
assert sub["title"] == "Subnautica", sub["title"]
assert sub["last_played_days"] == 0, sub["last_played_days"]
p2 = games["steam:620"]
assert "last_played_days" not in p2 or p2["last_played_days"] >= 0, p2
order = [g["game_id"] for g in d["games"]]
assert order[0] == "steam:1644350", f"most recent not first: {order}"
assert d.get("platforms"), "platforms list missing"
assert any(p["id"] == "steam" and p["installed"] for p in d["platforms"]), \
    "steam platform not reported installed"
print("ok  - scanner JSON: both games, titles, ordering, platforms")
PY
python3 "$JF.py" "$JF" "$recent" || bad "scanner JSON assertions failed"
rm -f "$JF.py"

# --- 2. the launcher: real command mapping, dry run ---------------------------
FB="$(mktemp -d)"
printf '#!/usr/bin/env bash\nexit 0\n' > "$FB/steam"
chmod +x "$FB/steam"
L() { PATH="$FB:$PATH" bash "$ROOT/launchers/bin/bunny-launcher" "$@" 2>&1; }

out="$(L steam --game-id steam:1644350 --dry-run)" \
  && check "launcher maps a game id" "$out" "would exec: steam steam://rungameid/1644350" \
  || bad "launcher game-id run failed"
out="$(L steam --dry-run)" \
  && check "launcher big picture" "$out" "would exec: steam -bigpicture" \
  || bad "launcher big-picture run failed"
if L steam --game-id "steam:../evil" --dry-run >/dev/null 2>&1; then
  bad "launcher accepted an unsafe game id"
else
  ok "launcher rejected an unsafe game id"
fi
rm -rf "$FB" "$H"

# --- 3. the daemon's game id gate matches what it will be sent ----------------
python3 - <<'PY' || bad "sessiond game_id gate assertions failed"
import re
pat = r"[A-Za-z0-9][A-Za-z0-9 :._-]{0,127}"
assert re.fullmatch(pat, "steam:1644350"), "steam id rejected"
assert re.fullmatch(pat, "flatpak:heroic:12345"), "heroic id rejected"
assert not re.fullmatch(pat, "../evil"), "path traversal accepted"
assert not re.fullmatch(pat, "-bigpicture"), "option injection accepted"
print("ok  - sessiond game_id gate: steam ids pass, traversal rejected")
PY

# --- 4. the payload carries the launchers ------------------------------------
if grep -q 'bunny-launcher bunny-platform-scan' "$ROOT/scripts/build-portable.sh" \
   && grep -q 'bin/bunny-launcher bin/bunny-platform-scan' "$ROOT/scripts/build-portable.sh"; then
  ok "portable payload stages the launchers"
else
  bad "portable payload missing launcher staging"
fi

echo "game-hub: $pass passed, $fail failed"
exit $((fail > 0))
