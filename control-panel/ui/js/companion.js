/* Bun Bun's face no longer lives in the panel.
 *
 * Through pre14 she was drawn here as a DOM overlay, which made her a
 * web page wearing an OS costume — exactly the problem diagnosed on
 * Nov 22: on the desktop and in Game Mode she rendered as a website,
 * not a system. The native presence layer (tools/bunhud) now draws her
 * straight through the compositor in both sessions, with her real
 * artwork, her listening face and her spoken lines as native bubbles.
 *
 * This stub keeps the shell's calls harmless, so the panel keeps its
 * own chrome while bunhud owns her face. No DOM subtree, no timer.
 *
 * Privacy note: what Bun Bun sees is screen state passed in by the
 * watcher (the active app and which screen she is on). No camera, no
 * webcam, no microphone peek — screen-state tracking only, and it all
 * stays on the device.
 */
export function createCompanion() {
  return {
    setScreen() {},
    // Emotion tags ride the bus events to bunhud, the native presence
    // layer, which animates her body with her voice. This stub keeps
    // the panel's own calls harmless; the face stays native, never a
    // web page.
    react(_payload) {},
  };
}
