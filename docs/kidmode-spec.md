# Kids Mode spec (bunny-kidmode)

Ava's ask, Dec 1 2026 (~4:15 PM ET text thread): a kids-tablet-style mode,
"Google kids tablet type stuff", built on the same Deck technology,
switchable as a Kids Mode. This is the Nov 24 age-aware kid-safe/adult
protocol with a full face. Bun Bun is the assistant throughout: MAM brain
("she grows beside you"), official Serena/Qwen3-TTS voice.

## Standing locks that carry over

* NO time-out phase. Kid Mode gates CONTENT, never locks anyone out.
  Bedtime stays the lullaby protocol (comforting music, no kick-off).
* Fully local, no API keys, all-ages content only.
* Cuteness is the identity (Nov 26 refinement): the kid launcher is the
  cutest surface in the OS, not a stripped-down control panel.

## UX

* Day/night wallpaper timer (Ava, Dec 1 ~4:49 PM ET): the morning
  meadow shows through the day; at the bedtime hour the launcher
  automatically crossfades to the night meadow, and it switches back to
  the morning scene in the morning. Driven by the same bedtime clock as
  the lullaby protocol, on a timer, never a lockout. The bedtime hour
  (and the morning switch-back) are settings.

* Kid Mode is the DEFAULT session (Ava, Dec 1 ~4:45 PM ET): enabled by
  default, first boot lands in it, "just in case something happened."
  The grown-ups' long-press exit switches out of it; no lockouts.

* Big-tile launcher: few large rounded tiles, bunny-paw wallpaper, the
  bunny-cute theme, touch-first hit targets.
* Tiles only show the age-appropriate allowlist (kid profile from the
  agent): games from the library, a few activities, Bun Bun chat.
* Bun Bun lives in the launcher the same way she lives in the taskbar:
  home button, chat, controls in the launcher surface. Never an app.
* A grown-ups' exit lives in a corner hold (long-press), no PIN inventing
  itself until Ava asks for one.

## Architecture

* system/bin/bunny-kidmode: the launcher bridge, mirroring the
  bunny-taskbar posture exactly: binds 127.0.0.1 only, runs as the desktop
  user, Host-header recheck, fixed path whitelist, fixed app whitelist,
  no arbitrary commands.
* UI served from a fixed kidmode/ dir (same pattern as /taskbar).
* New wayland-sessions entry: bunny-session kidmode (beside desktop /
  gaming / setup), so SDDM lists "Bunny OS Kids Mode".
* bunnyctl set-mode / switch-mode gain "kidmode"; the current default
  mode persists like the others.
* Age gating reads the kid/adult profile the agent serves (the Nov 24
  age-aware protocol), one source of truth, not a second config.

## Device-identity skin tie-in

Our own surfaces (taskbar, control panel, kid launcher) are styled with
our own CSS directly. CSS Loader themes carry the same look into Valve's
Steam client in Gaming Mode.

## Mobile tie-in (research only, nothing greenlit)

Phones are ARM; the x86_64 image will not run natively there. Options on
the research task: ARM build of the stack, Android "Bun Bun lite"
(agent + Serena voice + chat, no full OS), Waydroid/proot-style container
route, or remote Bun Bun over the local network (matches the Nov 4
handoff spec). Same-tech handhelds are the realistic native path.

## Rollout

First build rides overnight session 10 into pre26, alongside the
voice-pack fix, via the usual updater flow.
