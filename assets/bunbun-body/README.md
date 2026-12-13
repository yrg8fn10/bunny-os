# Bun Bun on-screen body (sprite pack v0.1)

Design reference: Ava approved the "actual bunny" concept (Dec 13 2026 ~7:20 AM ET)
- reference/concept-approved-v2.png : approved 4-pose concept sheet (wave, hop, sit, peek)
- turnaround/{front,side,back}.png : full-body turnaround, transparent background (cut from
  the magenta sheet via border-connected flood fill; interior pinks protected)
- turnaround/sheet.png : the keyed full sheet

Renderer plan (v0.1): Shimeji-style sprite + transform motion. One sprite per pose,
animation comes from position/scale/tilt curves in the host (taskbar popup, bunhud
overlay, game-mode sidekick), not per-frame redraws. Poses cut: idle. Poses to cut next: wave,
hop (2-3 mid-hop frames), sit, peek (2 frames).

Rules from the approved design: cream/white fur, long pink-inner ears that emote,
buck teeth smile, fluffy tail, pink paw pads, pink hoodie worn with the hood down
so the ears stand free. Fully cute, all ages, no corporate tone.
