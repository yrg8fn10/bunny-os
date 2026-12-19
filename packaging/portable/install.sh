#!/usr/bin/env bash
# =============================================================================
#  Bunny OS portable install - the Control Panel and the first-boot wizard on
#  a system that is already running (Bazzite, SteamOS in Desktop Mode, or any
#  other Linux with systemd, NetworkManager, python3 and a Chromium browser).
#
#  Nothing here touches the boot loader, the kernel, the desktop session or
#  the greeter.  Every file lands under the install prefix plus /etc and
#  /var, so removing the package returns the machine to exactly what it was.
#
#  Usage:
#    sudo ./install.sh                 # install for every user on this system
#    sudo ./install.sh --no-autostart  # do not open the wizard at login
#    sudo ./install.sh --destdir DIR   # packaging test: no systemctl, no /var
#    ./install.sh --dry-run            # print what would happen
# =============================================================================
set -Eeuo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd -P)"
PREFIX="/usr/local"
DESTDIR=""
AUTOSTART=1
SERVICE=1
DRY_RUN=0

usage() {
  sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

while (( $# > 0 )); do
  case "$1" in
    --prefix) [[ $# -ge 2 ]] || { echo "--prefix needs a path" >&2; exit 2; }
              PREFIX="$2"; shift 2 ;;
    --destdir) [[ $# -ge 2 ]] || { echo "--destdir needs a path" >&2; exit 2; }
               DESTDIR="$2"; shift 2 ;;
    --no-autostart) AUTOSTART=0; shift ;;
    --no-service) SERVICE=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

PREFIX="${PREFIX%/}"
LIB="${PREFIX}/lib/bunny"
BIN="${PREFIX}/bin"
APPS="${PREFIX}/share/applications"
# Units belong next to the binaries, not in /etc: on an image build /usr is
# the only durable place, and systemd reads /usr/local/lib/systemd/system too,
# so the same path works for a portable install.
UNIT_DIR="${PREFIX}/lib/systemd/system"
STATE_DIR="/var/lib/bunny"
ETC_DIR="/etc/bunny"
AUTOSTART_DIR="/etc/xdg/autostart"
# Upgrade detection: was any Bunny OS binary already installed before this run
# touched anything?  Captured here, before the bin copy below overwrites it.
# Used to mark first-boot setup complete on channel-updated decks (they never
# ran the ISO wizard, and a deck in daily use is demonstrably past first boot).
PRIOR_INSTALL=0
[[ -e "${DESTDIR}${BIN}/bunny-upgrade" ]] && PRIOR_INSTALL=1

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '  ! %s\n' "$*" >&2; }
die()  { printf '  x %s\n' "$*" >&2; exit 1; }

run() {
  if (( DRY_RUN )); then
    printf '    [dry-run] %s\n' "$*"
    return 0
  fi
  "$@"
}

# Write a file from stdin, swallowing it during a dry run.
put() { # path
  if (( DRY_RUN )); then
    cat >/dev/null
    return 0
  fi
  cat > "$1"
}

[[ -f "${HERE}/VERSION" ]] || die "this script must run from the unpacked tarball"
VERSION="$(tr -d '[:space:]' < "${HERE}/VERSION")"
BUILD_ID="$(sed -n 's/.*"build_id": *"\([^"]*\)".*/\1/p' "${HERE}/build-manifest.json" 2>/dev/null | head -1)"
[[ -n "${BUILD_ID}" ]] || BUILD_ID="local"

step "Bunny OS ${VERSION} portable install"
info "payload  : ${HERE}"
info "prefix   : ${DESTDIR}${PREFIX}"
info "state    : ${DESTDIR}${STATE_DIR}"

if [[ -z "${DESTDIR}" && "${EUID}" -ne 0 ]]; then
  die "run this with sudo (it writes to ${PREFIX}, /etc and /var)"
fi

# --- 1. what are we installing onto? -----------------------------------------
OS_ID="unknown"
OS_NAME="this system"
if [[ -r /etc/os-release ]]; then
  # Source os-release in a subshell: it sets VERSION (Debian's "13 (trixie)",
  # Ubuntu's "24.04 LTS (...)" and so on), which must not clobber the payload
  # version read above or build-info.json reports the wrong release.
  OS_ID="$( . /etc/os-release 2>/dev/null; printf '%s' "${ID:-unknown}" )"
  OS_NAME="$( . /etc/os-release 2>/dev/null; printf '%s' "${PRETTY_NAME:-${NAME:-this system}}" )"
fi
info "host     : ${OS_NAME}"

if [[ -d /ostree/repo ]] || [[ -e /run/ostree-booted ]]; then
  info "layout   : immutable (rpm-ostree); ${PREFIX} is persistent here"
elif [[ -f /etc/steamos-release ]]; then
  info "layout   : SteamOS; Desktop Mode only, and ${PREFIX} needs the rootfs unlocked"
else
  info "layout   : writable root"
fi

command -v python3 >/dev/null 2>&1 \
  || die "python3 is required (Bazzite: rpm-ostree install python3; SteamOS: pacman -S python)"

BROWSER=""
for candidate in chromium chromium-browser google-chrome-stable google-chrome \
                 brave-browser microsoft-edge-stable; do
  if command -v "${candidate}" >/dev/null 2>&1; then BROWSER="${candidate}"; break; fi
done
if [[ -z "${BROWSER}" ]] && command -v flatpak >/dev/null 2>&1; then
  for app in org.chromium.Chromium com.google.Chrome com.brave.Browser; do
    if flatpak info "${app}" >/dev/null 2>&1; then BROWSER="flatpak ${app}"; break; fi
  done
fi
if [[ -z "${BROWSER}" ]]; then
  warn "no Chromium browser found. Install one of:"
  warn "  Bazzite : rpm-ostree install chromium   (or: flatpak install flathub org.chromium.Chromium)"
  warn "  SteamOS : sudo steamos-readonly disable && sudo pacman -S chromium"
else
  info "browser  : ${BROWSER}"
fi

# --- 2. files ----------------------------------------------------------------
step "Installing files"

run install -d -m 0755 "${DESTDIR}${BIN}" \
                          "${DESTDIR}${LIB}" \
                          "${DESTDIR}${PREFIX}/share/applications" \
                          "${DESTDIR}${ETC_DIR}" \
                          "${DESTDIR}${STATE_DIR}"

if (( DRY_RUN )); then
  info "[dry-run] copy bin/* -> ${BIN}"
  info "[dry-run] copy ui/   -> ${LIB}/ui"
else
  for file in "${HERE}"/bin/*; do
    install -Dm0755 "${file}" "${DESTDIR}${BIN}/$(basename "${file}")"
  done
  rm -rf "${DESTDIR}${LIB:?}/ui"
  mkdir -p "${DESTDIR}${LIB}/ui"
  cp -a "${HERE}/ui/." "${DESTDIR}${LIB}/ui/"
  find "${DESTDIR}${LIB}/ui" -type d -exec chmod 0755 {} +
  find "${DESTDIR}${LIB}/ui" -type f -exec chmod 0644 {} +
  if [[ -d "${HERE}/docs" ]]; then
    install -d -m 0755 "${DESTDIR}${PREFIX}/share/doc/bunny-os"
    for doc in "${HERE}"/docs/*.md; do
      [[ -e "${doc}" ]] || continue
      install -Dm0644 "${doc}" "${DESTDIR}${PREFIX}/share/doc/bunny-os/$(basename "${doc}")"
    done
  fi
fi
info "binaries : $(cd "${HERE}/bin" && ls | tr '\n' ' ')"

# --- 2b. wallpaper -------------------------------------------------------------
step "Installing the wallpaper"
run install -d -m 0755 "${DESTDIR}/usr/share/backgrounds/bunny-os"
if [[ -f "${HERE}/wallpaper/bunny-glow.png" ]]; then
  run install -m 0644 "${HERE}/wallpaper/bunny-glow.png" "${DESTDIR}/usr/share/backgrounds/bunny-os/bunny-glow.png"
  info "wallpaper: /usr/share/backgrounds/bunny-os/bunny-glow.png"
fi
if [[ -f "${HERE}/wallpaper/bunny-desktop.png" ]]; then
  run install -m 0644 "${HERE}/wallpaper/bunny-desktop.png" "${DESTDIR}/usr/share/backgrounds/bunny-os/bunny-desktop.png"
  info "wallpaper: /usr/share/backgrounds/bunny-os/bunny-desktop.png"
fi
if [[ -f "${HERE}/wallpaper/bunny-desktop-day.png" ]]; then
  run install -m 0644 "${HERE}/wallpaper/bunny-desktop-day.png" "${DESTDIR}/usr/share/backgrounds/bunny-os/bunny-desktop-day.png"
  info "wallpaper: /usr/share/backgrounds/bunny-os/bunny-desktop-day.png (day mode art)"
fi
if [[ -f "${HERE}/wallpaper/bunny-game-mode.png" ]]; then
  run install -m 0644 "${HERE}/wallpaper/bunny-game-mode.png" "${DESTDIR}/usr/share/backgrounds/bunny-os/bunny-game-mode.png"
  info "wallpaper: /usr/share/backgrounds/bunny-os/bunny-game-mode.png"
else
  warn "wallpaper payload missing; the desktop keeps the host default"
fi

# --- 2b-2. the Bunny cursor set -------------------------------------------------
step "Installing the Bunny cursor set"
if [[ -d "${HERE}/cursors" ]]; then
  run rm -rf "${DESTDIR}/usr/share/icons/BunnyCursor"
  run install -d -m 0755 "${DESTDIR}/usr/share/icons"
  run cp -a "${HERE}/cursors/." "${DESTDIR}/usr/share/icons/BunnyCursor/"
  # The paw installer (bunny-cursor-install) looks for its source under
  # /opt/bunbun/share/cursors, so the theme lands in BOTH places.
  run install -d -m 0755 "${DESTDIR}/opt/bunbun/share/cursors"
  run rm -rf "${DESTDIR}/opt/bunbun/share/cursors/BunnyCursor"
  run cp -a "${HERE}/cursors/." "${DESTDIR}/opt/bunbun/share/cursors/BunnyCursor/"
  find "${DESTDIR}/usr/share/icons/BunnyCursor" -type d -exec chmod 0755 {} + 2>/dev/null || true
  find "${DESTDIR}/usr/share/icons/BunnyCursor" -type f -exec chmod 0644 {} + 2>/dev/null || true
  info "cursors  : /usr/share/icons/BunnyCursor + /opt/bunbun/share/cursors/BunnyCursor"

  # The native Plasma panel pieces: the QML applet + the Bunny panel theme.
  # The stock panel stays enabled; ours skins it and rides it.
  if [[ -d "${HERE}/plasmoid/org.bunny.taskbar" ]]; then
    run install -d -m 0755 "${DESTDIR}/usr/share/plasma/plasmoids"
    run rm -rf "${DESTDIR}/usr/share/plasma/plasmoids/org.bunny.taskbar"
    run cp -a "${HERE}/plasmoid/org.bunny.taskbar" "${DESTDIR}/usr/share/plasma/plasmoids/org.bunny.taskbar"
    info "plasmoid : /usr/share/plasma/plasmoids/org.bunny.taskbar (native taskbar applet)"
  fi
  if [[ -d "${HERE}/plasmoid/org.bunny.topbar" ]]; then
    run install -d -m 0755 "${DESTDIR}/usr/share/plasma/plasmoids"
    run rm -rf "${DESTDIR}/usr/share/plasma/plasmoids/org.bunny.topbar"
    run cp -a "${HERE}/plasmoid/org.bunny.topbar" "${DESTDIR}/usr/share/plasma/plasmoids/org.bunny.topbar"
    info "plasmoid : /usr/share/plasma/plasmoids/org.bunny.topbar (native top bar applet)"
  fi
  if [[ -d "${HERE}/plasma-theme/Bunny" ]]; then
    run install -d -m 0755 "${DESTDIR}/usr/share/plasma/desktoptheme"
    run rm -rf "${DESTDIR}/usr/share/plasma/desktoptheme/Bunny"
    run cp -a "${HERE}/plasma-theme/Bunny" "${DESTDIR}/usr/share/plasma/desktoptheme/Bunny"
    info "theme    : /usr/share/plasma/desktoptheme/Bunny (panel skin)"
  fi
else
  warn "cursor payload missing; the desktop keeps the host default cursor"
fi

# --- 2b-2b. Bun Bun's local brain (MAM model) -----------------------------------
step "Installing Bun Bun's local brain"
if [[ -d "${HERE}/mam" ]]; then
  run rm -rf "${DESTDIR}${LIB:?}/mam"
  run install -d -m 0755 "${DESTDIR}${LIB}/mam"
  for item in "${HERE}"/mam/*; do
    [[ -e "${item}" ]] || continue
    install -m 0755 "${item}" "${DESTDIR}${LIB}/mam/$(basename "${item}")"
  done
  info "mam brain : ${LIB}/mam (llama.cpp CLI)"
fi
if compgen -G "${HERE}/share/bunbun/models/*.gguf" >/dev/null; then
  run install -d -m 0755 "${DESTDIR}${PREFIX}/share/bunbun/models"
  for model in "${HERE}"/share/bunbun/models/*.gguf; do
    install -m 0644 "${model}" "${DESTDIR}${PREFIX}/share/bunbun/models/$(basename "${model}")"
  done
  info "mam model : ${PREFIX}/share/bunbun/models"
else
  warn "MAM model missing; Bun Bun falls back to her rule lines"
fi

# --- 2b-2c. Bun Bun's official voice (Qwen3-TTS engine, Serena preset) ---------
step "Installing Bun Bun's official voice"
if [[ -d "${HERE}/qwentts" ]]; then
  run rm -rf "${DESTDIR}${LIB:?}/qwentts"
  run install -d -m 0755 "${DESTDIR}${LIB}/qwentts"
  for item in "${HERE}"/qwentts/*; do
    [[ -e "${item}" ]] || continue
    install -m 0755 "${item}" "${DESTDIR}${LIB}/qwentts/$(basename "${item}")"
  done
  info "qwentts   : ${LIB}/qwentts (Qwen3-TTS engine, Serena preset)"
else
  warn "qwentts engine missing; Bun Bun falls back to the bank + Piper voices"
fi

# --- 2b-3. the Game Mode theme (CSS Loader) --------------------------------------
#  Same layout the ISO uses: system copy under /usr/share/bunny-os/decky-theme,
#  then placed where Decky's CSS Loader reads themes (the deck user's
#  homebrew/themes). Best effort: Decky may not be installed on a portable host.
step "Updating the Game Mode theme (CSS Loader)"
if [[ -d "${HERE}/decky-theme/bunny-cute" ]]; then
  run install -d -m 0755 "${DESTDIR}/usr/share/bunny-os/decky-theme"
  run rm -rf "${DESTDIR}/usr/share/bunny-os/decky-theme/bunny-cute"
  run cp -a "${HERE}/decky-theme/bunny-cute" "${DESTDIR}/usr/share/bunny-os/decky-theme/bunny-cute"
  THEME_USER="${SUDO_USER:-}"
  THEME_HOME=""
  if [[ -n "${THEME_USER}" ]]; then
    THEME_HOME="$(getent passwd "${THEME_USER}" 2>/dev/null | cut -d: -f6 || true)"
  fi
  # The updater usually runs as root, where ${HOME} is /root and no theme
  # loader lives there. The deck user is the one Decky reads, so fall back
  # to that home explicitly instead of the running user's ${HOME}.
  if [[ -z "${THEME_HOME}" ]]; then
    THEME_HOME="$(getent passwd deck 2>/dev/null | cut -d: -f6 || true)"
  fi
  THEME_HOME="${THEME_HOME:-/home/deck}"
  if [[ -d "${DESTDIR}${THEME_HOME}/homebrew/themes" ]]; then
    run rm -rf "${DESTDIR}${THEME_HOME}/homebrew/themes/bunny-cute"
    run cp -a "${HERE}/decky-theme/bunny-cute" "${DESTDIR}${THEME_HOME}/homebrew/themes/bunny-cute"
    info "theme    : ${THEME_HOME}/homebrew/themes/bunny-cute (CSS Loader picks it up)"
  else
    warn "no Decky themes dir found; theme staged at /usr/share/bunny-os/decky-theme/bunny-cute"
  fi
else
  warn "theme payload missing; Game Mode keeps its current theme version"
fi

# --- 2c. the Bun Bun agent -----------------------------------------------------
AGENT_DIR="${LIB}/bunbun"
step "Installing the Bun Bun agent"
if [[ -f "${HERE}/agent/bunbun/service.py" ]]; then
  run rm -rf "${DESTDIR}${AGENT_DIR}"
  run install -d -m 0755 "${DESTDIR}${AGENT_DIR}"
  run cp -a "${HERE}/agent/." "${DESTDIR}${AGENT_DIR}/"
  find "${DESTDIR}${AGENT_DIR}" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
  find "${DESTDIR}${AGENT_DIR}" -type f -name '*.pyc' -delete 2>/dev/null || true
  info "agent    : ${AGENT_DIR} (bunbun.service on 127.0.0.1:8422)"
else
  warn "agent payload missing; the panel will show Bun Bun offline"
fi

# --- 2c-bis. Bun Bun's ears (local speech-to-text) --------------------------------
#  whisper.cpp runs on-device; the transcript goes to her brain and nowhere else.
if [[ -f "${HERE}/stt/whisper-cli" && -f "${HERE}/stt/ggml-tiny.en-q5_1.bin" ]]; then
  step "Installing the local speech model (Bun Bun's ears)"
  run install -m 0755 "${HERE}/stt/whisper-cli" "${DESTDIR}${BIN}/whisper-cli"
  run install -d -m 0755 "${DESTDIR}/usr/share/bunbun/stt"
  run install -m 0644 "${HERE}/stt/ggml-tiny.en-q5_1.bin" \
      "${DESTDIR}/usr/share/bunbun/stt/ggml-tiny.en-q5_1.bin"
  info "ears     : whisper-cli in ${BIN}, tiny.en model in /usr/share/bunbun/stt"
else
  warn "stt payload missing; Bun Bun cannot transcribe speech this install"
fi

# --- 2d. Piper and the neural voice ---------------------------------------------
if [[ -f "${HERE}/voice/bunny-default.onnx" ]]; then
  step "Installing the neural voice (Piper)"
  run install -d -m 0755 "${DESTDIR}${LIB}/piper" "${DESTDIR}/usr/share/bunbun/voices"
  run cp -a "${HERE}/voice/piper/." "${DESTDIR}${LIB}/piper/"
  run install -m 0644 "${HERE}/voice/bunny-default.onnx" "${DESTDIR}/usr/share/bunbun/voices/bunny-default.onnx"
  run install -m 0644 "${HERE}/voice/bunny-default.onnx.json" "${DESTDIR}/usr/share/bunbun/voices/bunny-default.onnx.json"
  run install -d -m 0755 "${DESTDIR}/usr/share/bunbun/voices/bank"
  run cp -a "${HERE}/voice/bank/." "${DESTDIR}/usr/share/bunbun/voices/bank/"
  put "${DESTDIR}${BIN}/piper" <<EOF
#!/bin/sh
exec env LD_LIBRARY_PATH="${LIB}/piper\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}" "${LIB}/piper/piper" "\$@"
EOF
  run chmod 0755 "${DESTDIR}${BIN}/piper"
  info "voice    : piper + bunny-default + v2 voice bank (Bun Bun's real voice, all local)"
else
  warn "voice payload missing; Bun Bun falls back to espeak-ng"
fi

# Version metadata lives in /etc so the panel and the wizard report the build
# they were installed from, not the host's os-release.
put "${DESTDIR}${ETC_DIR}/build-info.json" <<EOF
{
  "product": "Bunny OS",
  "version": "${VERSION}",
  "channel": "portable",
  "build_id": "${BUILD_ID}",
  "target": "portable",
  "target_name": "Existing Linux system",
  "layout": "portable"
}
EOF
chmod 0644 "${DESTDIR}${ETC_DIR}/build-info.json" 2>/dev/null || true
info "metadata : ${ETC_DIR}/build-info.json"

# --- 3. the setup service ----------------------------------------------------
if (( SERVICE )); then
  step "Installing bunny-setupd.service"
  run install -d -m 0755 "${DESTDIR}${UNIT_DIR}"
  put "${DESTDIR}${UNIT_DIR}/bunny-setupd.service" <<EOF
[Unit]
Description=Bunny OS Setup Service (portable)
Documentation=file://${PREFIX}/share/doc/bunny-os/BAZZITE.md
After=NetworkManager.service local-fs.target
Wants=NetworkManager.service

[Service]
Type=simple
Environment=BUNNY_PANEL_UI=${LIB}/ui
# --portable: the host already owns the account, the greeter and the session,
# so this only configures the network and the time zone. It never restarts a
# display manager and never creates a user.
ExecStart=${BIN}/bunny-setupd --portable --port ${BUNNY_SETUP_PORT:-8430} --ui ${LIB}/ui
Restart=on-failure
RestartSec=2s
StateDirectory=bunny
StateDirectoryMode=0755
RuntimeDirectory=bunny
RuntimeDirectoryMode=0750

NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=no
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
RestrictNamespaces=yes
LockPersonality=yes
ReadWritePaths=/etc ${STATE_DIR} /var/log/bunny /run/bunny

[Install]
WantedBy=multi-user.target
EOF
  chmod 0644 "${DESTDIR}${UNIT_DIR}/bunny-setupd.service" 2>/dev/null || true
  if [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
    # Image build (Bazzite/bootc): enable the unit, but there is no PID 1 to
    # start it and no reason to reload a daemon that is not running.
    run systemctl enable bunny-setupd.service
  elif [[ -z "${DESTDIR}" ]]; then
    run systemctl daemon-reload
    run systemctl enable --now bunny-setupd.service
  else
    info "[destdir] unit installed, systemctl not run"
  fi
else
  warn "skipping the setup service; run bunny-os-setup by hand for the wizard"
fi

# --- 3a-bis. the session brain (bunny-sessiond) --------------------------------
#  Session, settings and power broker: the Return to Gaming button and the
#  Control Panel ask it to move between Gaming/Desktop/Kid mode, and the phone
#  companion pairing bookkeeping lives here too.  It never runs until enabled,
#  and it never touches the boot session until the user explicitly switches
#  (the engagement marker in bunny_sessiond.py).
if [[ -f "${HERE}/lib/bunny_sessiond.py" && -f "${HERE}/units/bunny-sessiond.service" ]]; then
  step "Installing bunny-sessiond (the session brain)"
  run install -d -m 0755 "${DESTDIR}${LIB}"
  run install -m 0644 "${HERE}/lib/bunny_sessiond.py" "${DESTDIR}${LIB}/bunny_sessiond.py"
  info "brain lib   : ${LIB}/bunny_sessiond.py"

  # The daemon trusts uid 0 and the bunny group; the socket is 0660 root:bunny
  # inside /run/bunny (0755), so the desktop user joins the group to reach it.
  SERVICE_USER=""
  if [[ -z "${DESTDIR}" ]]; then
    if ! getent group bunny >/dev/null 2>&1; then
      run groupadd -r bunny
    fi
    SERVICE_USER="${SUDO_USER:-}"
    if [[ -z "${SERVICE_USER}" ]] && getent passwd deck >/dev/null 2>&1; then
      SERVICE_USER=deck
    fi
    if [[ -n "${SERVICE_USER}" ]] && getent passwd "${SERVICE_USER}" >/dev/null 2>&1; then
      if ! id -nG "${SERVICE_USER}" 2>/dev/null | tr ' ' '\n' | grep -qx bunny; then
        run usermod -aG bunny "${SERVICE_USER}"
        info "group       : ${SERVICE_USER} joined 'bunny' (takes effect at next login)"
      fi
    fi
  fi

  put "${DESTDIR}${UNIT_DIR}/bunny-sessiond.service" < "${HERE}/units/bunny-sessiond.service"
  chmod 0644 "${DESTDIR}${UNIT_DIR}/bunny-sessiond.service" 2>/dev/null || true
  info "unit        : ${UNIT_DIR}/bunny-sessiond.service"

  # The wayland session files: without bunny-gaming.desktop in
  # /usr/share/wayland-sessions an SDDM autologin into gaming mode is a black
  # screen, so these ship with the brain, not the ISO.
  if [[ -d "${HERE}/wayland-sessions" ]]; then
    # Atomic/ostree distros (Bazzite) ship /usr read-only, so fall back to
    # /usr/local/share (always writable, still in XDG_DATA_DIRS, so SDDM
    # still finds the sessions).  Image builds (DESTDIR set) keep /usr/share.
    SESS_DIR="/usr/share/wayland-sessions"
    if [[ -z "${DESTDIR}" ]] && ! mkdir -p "${SESS_DIR}" 2>/dev/null \
       || ! touch "${SESS_DIR}/.bunny-writable" 2>/dev/null; then
      rm -f "${SESS_DIR}/.bunny-writable" 2>/dev/null
      SESS_DIR="/usr/local/share/wayland-sessions"
    fi
    run mkdir -p "${SESS_DIR}"
    for SESS in "${HERE}"/wayland-sessions/*.desktop; do
      run install -m 0644 "${SESS}" "${SESS_DIR}/$(basename "${SESS}")"
    done
    info "sessions    : ${SESS_DIR} (desktop, gaming, kidmode, setup)"
  fi

  # Default settings, only when none exist: desktop mode, kid mode off. The
  # daemon deep-merges these over its own DEFAULT_SETTINGS, so a small file is
  # complete by construction.
  if [[ ! -f "${DESTDIR}/etc/bunny/settings.json" ]]; then
    run mkdir -p "${DESTDIR}/etc/bunny"
    put "${DESTDIR}/etc/bunny/settings.json" <<'EOF'
{
  "session": {
    "default_mode": "desktop",
    "autologin": true,
    "desktop_session": "bunny-desktop",
    "gaming_session": "bunny-gaming",
    "kidmode_session": "bunny-kidmode"
  },
  "kidmode": {
    "enabled": false
  },
  "privacy": {
    "local_only": true,
    "telemetry": false
  }
}
EOF
    info "settings    : /etc/bunny/settings.json (desktop mode, kid mode off)"
  fi

  # Who the sessions log in as: the human running this upgrade, never the ISO
  # bootstrap account.
  if [[ -z "${DESTDIR}" && -n "${SERVICE_USER}" && ! -f "/etc/bunny/session.conf" ]]; then
    put "/etc/bunny/session.conf" <<EOF
# Bunny OS session configuration (read by bunny-sessiond and bunny-session).
BUNNY_USER=${SERVICE_USER}
EOF
    info "session conf: BUNNY_USER=${SERVICE_USER}"
  fi

  # First-boot marker: a channel deck is already past first boot.
  if [[ -z "${DESTDIR}" && "${PRIOR_INSTALL}" == 1 && ! -f "/var/lib/bunny/.oobe-done" ]]; then
    run mkdir -p /var/lib/bunny
    run touch /var/lib/bunny/.oobe-done
    info "first-boot  : marked complete (deck already in daily use; the wizard stays available)"
  fi

  if [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
    # Image build: enable only; there is no PID 1 to run it yet.
    run systemctl enable bunny-sessiond.service
  elif [[ -z "${DESTDIR}" ]]; then
    run systemctl daemon-reload
    run systemctl enable --now bunny-sessiond.service
    if (( DRY_RUN == 0 )); then
      # Reachable proof over the socket beats "enabled".
      if "${BIN}/bunnyctl" status >/dev/null 2>&1; then
        info "sessiond    : answering on /run/bunny/sessiond.sock"
      else
        warn "sessiond did not answer yet; check journalctl -u bunny-sessiond"
      fi
    fi
  else
    info "[destdir] unit installed, systemctl not run"
  fi
else
  warn "sessiond payload pieces missing; the button keeps Valve's fallback"
fi

# --- 3b. the environment check service ---------------------------------------
# The spec's "local server environment check": on every boot, before the
# first-boot wizard, verify that this node can serve Bun Bun and write the
# report the Control Panel shows (/var/lib/bunny/node-check.json).  The check
# never blocks the boot; a failure leaves a VERIFY-FAILED marker instead.
if (( SERVICE )); then
  step "Installing bunny-verify.service"
  put "${DESTDIR}${UNIT_DIR}/bunny-verify.service" <<EOF
[Unit]
Description=Bun Bun OS local server environment check
Documentation=file://${PREFIX}/share/doc/bunny-os/BAZZITE.md
After=local-fs.target
Before=bunny-setupd.service multi-user.target

[Service]
Type=oneshot
ExecStart=${BIN}/bunny-verify --lib ${LIB} --state ${STATE_DIR}
RemainAfterExit=yes
StateDirectory=bunny
StateDirectoryMode=0755
StandardOutput=journal+console

[Install]
WantedBy=multi-user.target
EOF
  chmod 0644 "${DESTDIR}${UNIT_DIR}/bunny-verify.service" 2>/dev/null || true
  if [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
    # Image build: enable only; there is no PID 1 to run it yet.
    run systemctl enable bunny-verify.service
  elif [[ -z "${DESTDIR}" ]]; then
    run systemctl daemon-reload
    run systemctl enable bunny-verify.service
    if (( DRY_RUN == 0 )); then
      # First check right now, so the panel has a report before any reboot.
      "${BIN}/bunny-verify" --lib "${LIB}" --state "${STATE_DIR}" || true
    fi
  else
    info "[destdir] unit installed, systemctl not run"
  fi
fi

# --- 3b-bis. Bun Bun's soul-saver (backup + restore) ------------------------------
#  Broken hardware never means losing her: a daily versioned backup of her
#  personality, memory and settings, run by systemd at 3 AM (catching up after
#  a missed boot), with bunny-restore to bring her back on a fresh install.
if [[ -f "${HERE}/bin/bunny-backup" && -f "${HERE}/bin/bunny-restore" ]]; then
  step "Installing bunny-backup (soul-saver)"
  put "${DESTDIR}${UNIT_DIR}/bunny-backup.service" <<EOF
[Unit]
Description=Bun Bun personality + memory backup
After=local-fs.target time-sync.target

[Service]
Type=oneshot
ExecStart=${BIN}/bunny-backup
Nice=10
IOSchedulingClass=idle
StandardOutput=journal
StandardError=journal
EOF
  put "${DESTDIR}${UNIT_DIR}/bunny-backup.timer" <<EOF
[Unit]
Description=Daily Bun Bun personality + memory backup at 03:00

[Timer]
OnCalendar=*-*-* 03:00:00
Persistent=true
RandomizedDelaySec=15m
Unit=bunny-backup.service

[Install]
WantedBy=timers.target
EOF
  chmod 0644 "${DESTDIR}${UNIT_DIR}/bunny-backup.service" "${DESTDIR}${UNIT_DIR}/bunny-backup.timer" 2>/dev/null || true
  if [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
    # Image build: enable only; there is no PID 1 to run it yet.
    run systemctl enable bunny-backup.timer
  elif [[ -z "${DESTDIR}" ]]; then
    run systemctl daemon-reload
    run systemctl enable --now bunny-backup.timer
    if (( DRY_RUN == 0 )); then
      # First backup right now, so her soul is saved from day one.
      "${BIN}/bunny-backup" || warn "first backup failed; the 3 AM timer will retry"
    fi
  else
    info "[destdir] backup units installed, systemctl not run"
  fi
  info "backup   : daily at 3 AM into /var/lib/bunny-backups (bunny-restore to bring her back)"
else
  warn "backup payload missing; Bun Bun's personality and memory will not be backed up"
fi

# --- 3b-2. hands-free auto-apply (pre32) ----------------------------------------
if [[ -f "${DESTDIR}${BIN}/bunny-autoupdate" ]]; then
  step "Installing bunny-autoupdate.service + timer (hands-free auto-apply)"
  put "${DESTDIR}${UNIT_DIR}/bunny-autoupdate.service" <<EOF
[Unit]
Description=Bun Bun hands-free auto-apply
Wants=network-online.target
After=network-online.target
ConditionPathExists=${BIN}/bunny-autoupdate

[Service]
Type=oneshot
ExecStart=${BIN}/bunny-autoupdate
EOF
  put "${DESTDIR}${UNIT_DIR}/bunny-autoupdate.timer" <<EOF
[Unit]
Description=Check the Bun Bun update channel hands-free

[Timer]
OnBootSec=25min
OnUnitActiveSec=6h
AccuracySec=1min
Unit=bunny-autoupdate.service

[Install]
WantedBy=timers.target
EOF
  chmod 0644 "${DESTDIR}${UNIT_DIR}/bunny-autoupdate.service" "${DESTDIR}${UNIT_DIR}/bunny-autoupdate.timer" 2>/dev/null || true
  if [[ -n "${DESTDIR}" ]]; then
    # Image build: enable only; there is no PID 1 to run it yet.
    run systemctl enable bunny-autoupdate.timer
  elif [[ -z "${DESTDIR}" ]]; then
    run systemctl daemon-reload
    run systemctl enable --now bunny-autoupdate.timer
  else
    info "[destdir] auto-apply units installed, systemctl not run"
  fi
  info "updates  : hands-free auto-apply ON (toggle in Settings > Updates)"
fi

# --- 3c. the Bun Bun agent user service -----------------------------------------
if [[ -f "${DESTDIR}${AGENT_DIR}/bunbun/service.py" ]]; then
  step "Installing bunny-bunbun.service (starts at every login)"
  run install -d -m 0755 "${DESTDIR}${PREFIX}/lib/systemd/user"
  put "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-bunbun.service" <<EOF
[Unit]
Description=Bun Bun companion agent (local MAM engine)
Documentation=file://${PREFIX}/share/doc/bunny-os/BUNBUN.md
After=default.target

[Service]
WorkingDirectory=${AGENT_DIR}
ExecStart=/usr/bin/python3 -m bunbun.service --port 8422 --data-dir %h/.local/share/bunbun
Restart=on-failure
RestartSec=3s

[Install]
WantedBy=default.target
EOF
  chmod 0644 "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-bunbun.service" 2>/dev/null || true
  if [[ -n "${DESTDIR}" ]]; then
    info "[destdir] user unit installed, systemctl not run"
  elif [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
    run install -d -m 0755 "/etc/systemd/user/default.target.wants"
    run ln -sfn "${PREFIX}/lib/systemd/user/bunny-bunbun.service" "/etc/systemd/user/default.target.wants/bunny-bunbun.service"
    info "agent    : enabled for every future login"
  else
    run systemctl --global enable bunny-bunbun.service || warn "could not enable bunny-bunbun.service globally"
  fi
fi

# --- 3c-day. the day/night wallpaper flip ---------------------------------------
# Permanent by design (Ava): the wallpaper follows the clock, 06:00 day and
# 18:00 night. The theme helper picks the right art on every run; the timer
# flips it live mid-session. There is no toggle on purpose.
step "Installing the day/night wallpaper flip (06:00 day, 18:00 night)"
run install -d -m 0755 "${DESTDIR}${PREFIX}/lib/systemd/user"
put "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-wallpaper.service" <<EOF
[Unit]
Description=Bunny OS day/night wallpaper pick (bunny-desktop-theme)
PartOf=graphical-session.target

[Service]
Type=oneshot
ExecStart=/usr/bin/env bunny-desktop-theme

[Install]
WantedBy=default.target
EOF
chmod 0644 "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-wallpaper.service" 2>/dev/null || true
put "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-wallpaper.timer" <<EOF
[Unit]
Description=Flip the Bunny OS wallpaper at 06:00 (day) and 18:00 (night)

[Timer]
OnCalendar=*-*-* 06:00:00
OnCalendar=*-*-* 18:00:00
Persistent=true
Unit=bunny-wallpaper.service

[Install]
WantedBy=timers.target
EOF
chmod 0644 "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-wallpaper.timer" 2>/dev/null || true
if [[ -n "${DESTDIR}" ]]; then
  info "[destdir] wallpaper units installed, systemctl not run"
elif [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
  run install -d -m 0755 "/etc/systemd/user/timers.target.wants"
  run ln -sfn "${PREFIX}/lib/systemd/user/bunny-wallpaper.timer" "/etc/systemd/user/timers.target.wants/bunny-wallpaper.timer"
  info "wallpaper: day/night flip armed (06:00 and 18:00, permanent)"
else
  run systemctl --global enable bunny-wallpaper.timer || warn "could not enable the wallpaper timer"
fi

# --- 3c-bis. the companion bridge user service -----------------------------------
#  Bun Bun in your pocket: the phone pairs to this over the home network while
#  her brain stays on the Deck. Loopback agent, LAN bridge, nothing leaves home.
if [[ -f "${DESTDIR}${AGENT_DIR}/bunbun/companion_bridge.py" ]]; then
  step "Installing bunny-bridge.service (the pocket bridge)"
  put "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-bridge.service" <<EOF
[Unit]
Description=Bun Bun companion bridge (phone presence, home network only)
Documentation=file://${PREFIX}/share/doc/bunny-os/BUNBUN.md
After=bunny-bunbun.service

[Service]
WorkingDirectory=${AGENT_DIR}
ExecStart=/usr/bin/python3 -m bunbun.companion_bridge --port 8423
Restart=on-failure
RestartSec=3s

[Install]
WantedBy=default.target
EOF
  chmod 0644 "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-bridge.service" 2>/dev/null || true
  if [[ -n "${DESTDIR}" ]]; then
    info "[destdir] bridge unit installed, systemctl not run"
  elif [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
    run install -d -m 0755 "/etc/systemd/user/default.target.wants"
    run ln -sfn "${PREFIX}/lib/systemd/user/bunny-bridge.service" "/etc/systemd/user/default.target.wants/bunny-bridge.service"
    info "bridge   : enabled for every future login (port 8423)"
  else
    run systemctl --global enable bunny-bridge.service || warn "could not enable bunny-bridge.service globally"
  fi
fi

# --- 2e. the native presence layer (bunhud) -------------------------------------
BUNHUD_DIR="${LIB}/bunhud"
if [[ -f "${HERE}/bunhud/bunhud.py" ]]; then
  step "Installing the native presence layer (bunhud)"
  run rm -rf "${DESTDIR}${BUNHUD_DIR}"
  run install -d -m 0755 "${DESTDIR}${BUNHUD_DIR}"
  run cp -a "${HERE}/bunhud/." "${DESTDIR}${BUNHUD_DIR}/"
  find "${DESTDIR}${BUNHUD_DIR}" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
  find "${DESTDIR}${BUNHUD_DIR}" -type f -name '*.pyc' -delete 2>/dev/null || true
  info "bunhud   : ${BUNHUD_DIR} (Bun Bun natively over games and the desktop)"
else
  warn "bunhud payload missing; Bun Bun will not appear in the OS overlay"
fi

# --- 3d. the bunhud user service ------------------------------------------------
if [[ -f "${DESTDIR}${BUNHUD_DIR}/bunhud.py" ]]; then
  step "Installing bunny-bunhud.service (native presence layer)"
  put "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-bunhud.service" <<EOF
[Unit]
Description=Bun Bun native presence layer (bunhud)
Documentation=file://${PREFIX}/share/doc/bunny-os/GAMEMODE-PRESENCE.md

[Service]
WorkingDirectory=${BUNHUD_DIR}
ExecStart=/usr/bin/python3 ${BUNHUD_DIR}/bunhud.py --mam --sprite ${BUNHUD_DIR}/assets/bunhud-placeholder.png --listening-sprite ${BUNHUD_DIR}/assets/bunhud-listening.png --frames-dir ${BUNHUD_DIR}/assets/idle
Environment=PYTHONPATH=${BUNHUD_DIR}/pylibs:${BUNHUD_DIR}
Environment=PYTHONUNBUFFERED=1
Restart=on-failure
RestartSec=3s
TimeoutStopSec=5s

[Install]
WantedBy=default.target
EOF
  chmod 0644 "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-bunhud.service" 2>/dev/null || true
  if [[ -n "${DESTDIR}" ]]; then
    info "[destdir] bunhud unit installed, systemctl not run"
  elif [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
    run install -d -m 0755 "/etc/systemd/user/default.target.wants"
    run ln -sfn "${PREFIX}/lib/systemd/user/bunny-bunhud.service" "/etc/systemd/user/default.target.wants/bunny-bunhud.service"
    info "bunhud   : enabled for every future login"
  else
    run systemctl --global enable bunny-bunhud.service || warn "could not enable bunny-bunhud.service globally"
  fi
fi

# --- 3e. the boot jingle ---------------------------------------------------------
if [[ -f "${HERE}/sounds/boot-jingle.wav" ]]; then
  step "Installing the startup jingle"
  run install -d -m 0755 "${DESTDIR}/usr/share/bunbun/sounds"
  run install -m 0644 "${HERE}/sounds/boot-jingle.wav" "${DESTDIR}/usr/share/bunbun/sounds/boot-jingle.wav"
  put "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-jingle.service" <<EOF
[Unit]
Description=Bun Bun's startup jingle (plays once per boot)

[Service]
Type=oneshot
ExecStart=${BIN}/bunny-boot-jingle
TimeoutStartSec=30s

[Install]
WantedBy=default.target
EOF
  chmod 0644 "${DESTDIR}${PREFIX}/lib/systemd/user/bunny-jingle.service" 2>/dev/null || true
  if [[ -n "${DESTDIR}" ]]; then
    info "[destdir] jingle unit installed, systemctl not run"
  elif [[ -n "${BUNNY_INSTALL_IMAGE:-}" ]]; then
    run install -d -m 0755 "/etc/systemd/user/default.target.wants"
    run ln -sfn "${PREFIX}/lib/systemd/user/bunny-jingle.service" "/etc/systemd/user/default.target.wants/bunny-jingle.service"
    info "jingle   : enabled for every future login"
  else
    run systemctl --global enable bunny-jingle.service || warn "could not enable bunny-jingle.service globally"
  fi
  info "jingle   : /usr/share/bunbun/sounds/boot-jingle.wav (once per boot, right as she appears)"
else
  warn "startup jingle missing from the payload; the boot stays silent"
fi

# --- 4. menu entries ---------------------------------------------------------
step "Installing menu entries"
put "${DESTDIR}${APPS}/bunny-os.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Bunny Control Panel
GenericName=Control Panel
Comment=Controller-first panel for Bunny OS
Exec=${BIN}/bunny-os
Icon=${LIB}/ui/assets/bunny.svg
Terminal=false
Categories=Game;Settings;
Keywords=bunny;panel;controller;
EOF
put "${DESTDIR}${APPS}/bunny-os-setup.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Bunny OS Setup
GenericName=First-boot wizard
Comment=Network, time zone and account setup for Bunny OS
Exec=${BIN}/bunny-os-setup
Icon=${LIB}/ui/assets/bunny.svg
Terminal=false
Categories=System;Settings;
NoDisplay=false
EOF
chmod 0644 "${DESTDIR}${APPS}/bunny-os.desktop" "${DESTDIR}${APPS}/bunny-os-setup.desktop" 2>/dev/null || true
info "apps     : bunny-os.desktop, bunny-os-setup.desktop"

if (( AUTOSTART )); then
  REWIRE="${BIN}/bunny-rewire"
  [[ -x "${REWIRE}" ]] || REWIRE="${HERE}/bin/bunny-rewire"
  if [[ -x "${REWIRE}" ]]; then
    BIN="${BIN}" LIB="${LIB}" APPS="${APPS}" AUTOSTART_DIR="${AUTOSTART_DIR}" \
      DESTDIR="${DESTDIR:-}" "${REWIRE}" || warn "rewire failed; autostart may be missing"
  else
    warn "bunny-rewire missing from the payload; autostart not wired"
  fi
fi


# --- 5. shims ----------------------------------------------------------------
# Bazzite's /usr/local is the one writable, update-proof place on the machine,
# but SteamOS only mounts it read-only until the rootfs is unlocked, so keep
# the hint visible instead of failing silently at launch time.
step "Checking reachability"
for tool in "${BIN}/bunny-panel" "${BIN}/bunny-os" "${LIB}/ui/index.html" "${LIB}/ui/setup/index.html"; do
  if [[ -e "${DESTDIR}${tool}" ]]; then info "ok       : ${tool}"; else warn "missing  : ${tool}"; fi
done

step "Done"
cat <<EOF
    Bunny OS ${VERSION} is installed.

    Open it         : Bunny Control Panel in the app menu (or run bunny-os)
    Run the wizard  : bunny-os-setup
    Setup service   : systemctl status bunny-setupd
    Remove it       : sudo ${HERE}/uninstall.sh

    The panel runs the host's browser in app mode. The wizard configures the
    network and the time zone, writes /var/lib/bunny/.oobe-done and leaves the
    host's account, greeter and session untouched.
EOF
