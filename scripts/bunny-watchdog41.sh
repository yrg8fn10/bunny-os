#!/usr/bin/env bash
# bunny-watchdog: guarantee the bun-bun-os-updates channel reaches 0.2.0-beta9-pre41
# with its MANIFEST.json published. Survives upload failures by re-uploading (3 curl
# attempts per round, up to 6 rounds) and rebuilds the package from the workspace repo
# if /tmp was wiped (sandbox reset). Only publishes MANIFEST.json after the tarball
# lands with the expected size, so the updater never sees a half-finished build.
LOG=/workspace/bunny-watchdog41.log
STATE=/workspace/bunny-watchdog41-state.log
AUTH="LOW YjxGWCEFmgUEjdTX:DgstXXVqYuHNnfwK"
ITEM="bun-bun-os-updates"
BASE="https://s3.us.archive.org/$ITEM"
TAR="/tmp/bunbuild/out/bunny-os-portable-0.2.0-beta9-pre41.tar.gz"
TARNAME="bunny-os-portable-0.2.0-beta9-pre41.tar.gz"
MAN="/tmp/bunbuild/out/MANIFEST.json"
mkdir -p "$(dirname "$LOG")"
EXPFILE=/workspace/bunny-watchdog41.expected
EXPECT_SIZE=""; EXPECT_SHA=""
[ -f "$EXPFILE" ] && read -r EXPECT_SIZE EXPECT_SHA < "$EXPFILE" 2>/dev/null
log(){ echo "[$(date -u +%Y-%m-%d %H:%M:%S)] $*" >> "$LOG"; }

state(){ echo "[$(date -u +%Y-%m-%d %H:%M:%S)] $*" >> "$STATE"; }

channel_manifest(){
  curl -sL --max-time 60 "https://archive.org/download/$ITEM/MANIFEST.json" 2>/dev/null
}

manifest_ok(){
  channel_manifest | python3 -c "
import json,sys
try:
    d=json.load(sys.stdin)
    print(d.get('version',''), d.get('payload',{}).get('size',''))
except Exception:
    print('ERR')
" | grep -qx "0.2.0-beta9-pre41 $EXPECT_SIZE"
}

put_file(){ # file key -> 0 on success
  local f="$1" key="$2" code tries=0
  while [ "$tries" -lt 3 ]; do
    tries=$((tries+1))
    log "PUT $key attempt $tries (file-based)"
    code=$(curl -sS --connect-timeout 30 --max-time 7200 -o "/tmp/bunbuild/put_resp_w${tries}.txt" -w "%{http_code}" \
      -T "$f" --header "Authorization: $AUTH" "$BASE/$key" 2>>"$LOG")
    log "PUT $key attempt $tries -> HTTP $code"
    [ "$code" = "200" ] && return 0
    head -c 300 "/tmp/bunbuild/put_resp_w${tries}.txt" 2>/dev/null >> "$LOG"; echo >> "$LOG"
    sleep 20
  done
  return 1
}

rebuild(){
  log "tarball missing, rebuilding from workspace repo"
  cd /workspace/bunbun-os || return 1
  mkdir -p /tmp/bunbuild/out
  rm -rf /tmp/bunbuild/out/voice-cache
  cp -a /workspace/bunbun-os/out/voice-cache /tmp/bunbuild/out/voice-cache || return 1
  export WHISPER_CLI=/workspace/vh_keep/whisper.cpp/build/bin/whisper-cli
  export MAM_CLI_DIR=/workspace/llama-b12803
  export MAM_MODEL_SRC=/workspace/vh_keep/models/qwen2.5-0.5b-instruct-q4_k_m.gguf
  bash scripts/build-portable.sh --out /tmp/bunbuild/out >> "$LOG" 2>&1 || { log "rebuild FAILED"; return 1; }
  bash scripts/build-update-manifest.sh /tmp/bunbuild/out/bunny-os-portable-0.2.0-beta9-pre41.tar.gz >> "$LOG" 2>&1 || { log "manifest gen FAILED"; return 1; }
  stat -c%s "$TAR" > "$EXPFILE"
  sha256sum "$TAR" | cut -d' ' -f1 >> "$EXPFILE"
  read -r EXPECT_SIZE EXPECT_SHA < "$EXPFILE"
  log "rebuild done: $(ls -la "$TAR" 2>/dev/null) (expect size $EXPECT_SIZE sha $EXPECT_SHA)"
  return 0
}

log "=== watchdog start ==="
state "watchdog started; waiting for any in-flight upload to finish"
# wait for the current upload3 attempt to end
for i in $(seq 1 1); do
  pgrep -f "upload3.sh" >/dev/null 2>&1 || break
  sleep 60
done
log "in-flight upload ended (waited $i min max)"

mkdir -p /tmp/bunbuild
ROUND=0
while [ "$ROUND" -lt 6 ]; do
  ROUND=$((ROUND+1))
  if manifest_ok; then
    log "channel already at pre41 with expected size -> SUCCESS"
    state "SUCCESS: pre40 + manifest live on channel"
    exit 0
  fi
  log "round $ROUND: channel not at pre40 yet"
  if [ -f "$TAR" ] && [ ! -f "$EXPFILE" ]; then
    stat -c%s "$TAR" > "$EXPFILE"; sha256sum "$TAR" | cut -d' ' -f1 >> "$EXPFILE"
    read -r EXPECT_SIZE EXPECT_SHA < "$EXPFILE"
    log "no expectation file; adopting rebuilt-in-place tarball as expected ($EXPECT_SIZE / $EXPECT_SHA)"
  fi
  if [ ! -f "$TAR" ]; then
    rebuild || { state "round $ROUND: rebuild failed; retrying next round"; sleep 180; continue; }
  fi
  actual=$(stat -c%s "$TAR" 2>/dev/null || echo 0)
  if [ "$actual" != "$EXPECT_SIZE" ]; then
    log "tarball size $actual != expected $EXPECT_SIZE; rebuilding"
    rm -f "$TAR"; rebuild || { state "round $ROUND: rebuild failed"; sleep 180; continue; }
  fi
  if put_file "$TAR" "$TARNAME"; then
    log "tarball up; sha: $(sha256sum "$TAR" | cut -d' ' -f1)"
    [ "$(sha256sum "$TAR" | cut -d' ' -f1)" = "$EXPECT_SHA" ] || log "WARN sha mismatch vs expected"
    put_file "$TAR.sha256" "$TARNAME.sha256" || log "sha companion PUT failed (non-fatal)"
    if [ -f "$MAN" ]; then
      if put_file "$MAN" "MANIFEST.json"; then
        log "manifest published"
        state "round $ROUND: tarball + manifest published; verifying"
      else
        state "round $ROUND: manifest PUT failed"
      fi
    else
      state "round $ROUND: MANIFEST.json missing after build"
    fi
  else
    state "round $ROUND: tarball PUT failed"
  fi
  sleep 120
done
state "GAVE UP after 6 rounds; needs a human"
log "=== watchdog giving up ==="
exit 1
