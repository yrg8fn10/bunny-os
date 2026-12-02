/* Bunny OS Kids Mode launcher (Ava, Dec 1 2026).
   Big tiles, a wallpaper that follows the bedtime clock, an idle cloud-nap
   screensaver, and a corner long-press for the grown-ups' exit.  No
   time-out and no lockout anywhere: bedtime changes the look, never what
   the child may do. */
(function () {
  "use strict";

  var tiles = document.getElementById("tiles");
  var clock = document.getElementById("clock");
  var banner = document.getElementById("bedtime-banner");
  var nap = document.getElementById("nap");
  var corner = document.getElementById("exit-corner");
  var note = document.getElementById("exit-note");
  var dialog = document.getElementById("exit-dialog");
  var statusLine = document.getElementById("exit-status");

  var IDLE_MS = 90000;      // then the cloud-nap screensaver fades in
  var HOLD_MS = 5000;       // corner long-press for the grown-ups' exit
  var state = { apps: [], day_night: "day" };

  function post(path, body) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) { return r.json(); })
      .catch(function () { return { ok: false }; });
  }

  function fmtClock(d) {
    var h = d.getHours() % 12 || 12;
    var m = d.getMinutes();
    return h + ":" + (m < 10 ? "0" : "") + m;
  }

  function tickClock() { clock.textContent = fmtClock(new Date()); }

  function render() {
    document.body.classList.toggle("night", state.day_night === "night");
    tiles.innerHTML = "";
    (state.apps || []).forEach(function (app) {
      var btn = document.createElement("button");
      btn.className = "tile";
      btn.type = "button";
      var icon = { bunbun: "\u{1F430}", games: "\u{1F3AE}",
                   draw: "\u{1F58D}\uFE0F", music: "\u{1F3B5}" }[app.key] || "\u{2B50}";
      btn.innerHTML = '<span class="emoji">' + icon + '</span>' +
                      '<span class="label"></span>';
      btn.querySelector(".label").textContent = app.name;
      btn.addEventListener("click", function () {
        post("/api/launch", { app: app.key });
      });
      tiles.appendChild(btn);
    });
    var bed = state.day_night === "night";
    banner.classList.toggle("hidden", !bed);
  }

  function refresh() {
    fetch("/api/state")
      .then(function (r) { return r.json(); })
      .then(function (s) { state = s; render(); })
      .catch(function () {});
  }

  /* --- idle screensaver --------------------------------------------------- */
  var idleTimer = null;
  function wake() {
    nap.classList.add("hidden");
    clearTimeout(idleTimer);
    idleTimer = setTimeout(function () { nap.classList.remove("hidden"); }, IDLE_MS);
  }
  ["mousemove", "mousedown", "touchstart", "keydown", "wheel"].forEach(function (ev) {
    window.addEventListener(ev, wake, { passive: true });
  });

  /* --- grown-ups exit: bottom-left corner long-press ----------------------- */
  var holdTimer = null;
  function holdStart() {
    note.classList.remove("hidden");
    holdTimer = setTimeout(function () {
      note.classList.add("hidden");
      dialog.classList.remove("hidden");
    }, HOLD_MS);
  }
  function holdCancel() {
    note.classList.add("hidden");
    clearTimeout(holdTimer);
  }
  corner.addEventListener("mousedown", holdStart);
  corner.addEventListener("touchstart", function (e) { e.preventDefault(); holdStart(); },
                          { passive: false });
  ["mouseup", "mouseleave", "touchend", "touchcancel"].forEach(function (ev) {
    corner.addEventListener(ev, holdCancel);
  });
  document.getElementById("exit-yes").addEventListener("click", function () {
    statusLine.textContent = "Switching\u2026";
    post("/api/exit").then(function (r) {
      statusLine.textContent = r.ok ? "Switching\u2026"
        : "Could not switch (" + (r.detail || "ask a grown-up to try bunnyctl") + ")";
      if (r.ok) { setTimeout(function () { dialog.classList.add("hidden"); }, 4000); }
    });
  });
  document.getElementById("exit-no").addEventListener("click", function () {
    dialog.classList.add("hidden");
  });

  tickClock();
  setInterval(tickClock, 15000);
  refresh();
  setInterval(refresh, 60000);
  wake();
})();
