// Bun Bun's popup behavior: greet on open, bubble her replies, speak through
// her local brain's own voice pipeline (Serena), tap her body to hear the
// last line again. No web page, no network beyond 127.0.0.1.
const bubbleText = document.getElementById("bubble-text");
const dots = document.getElementById("dots");
const sprite = document.getElementById("sprite");
const bodyImg = sprite.querySelector("img");
const IDLE_SRC = bodyImg.getAttribute("src");
const WAVE_SRC = IDLE_SRC.replace("bunbun-body-idle.png", "bunbun-body-wave.png");
let waveTimer = null;

function waveHello() {
  bodyImg.src = WAVE_SRC;
  clearTimeout(waveTimer);
  waveTimer = setTimeout(() => { bodyImg.src = IDLE_SRC; }, 1400);
}
const form = document.getElementById("ask");
const input = document.getElementById("ask-text");
let lastReply = null;
let busy = false;

function say(text) {
  bubbleText.textContent = text || "...";
}

async function post(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  if (!res.ok) throw new Error("http " + res.status);
  return res.json();
}

async function greet() {
  sprite.classList.remove("pop");
  void sprite.offsetWidth;
  sprite.classList.add("pop");
  waveHello();
  try {
    const r = await post("/api/greet");
    if (r.greet) say(r.greet);
    else if (r.alive === false) say("I'm still waking up... tap me in a moment!");
  } catch (e) {
    say("I'm here! (my brain is still stretching...)");
  }
}

async function ask(text) {
  if (busy || !text.trim()) return;
  busy = true;
  input.value = "";
  dots.hidden = false;
  bubbleText.textContent = "";
  try {
    const r = await post("/api/chat", { text: text.trim() });
    if (r.reply) {
      lastReply = r.reply;
      say(r.reply);
    } else if (r.alive === false) {
      say("I'm still waking up... give me a sec and try again!");
    } else {
      say("Hmm, I lost my words there. Say it again?");
    }
  } catch (e) {
    say("Oops, I tripped over my own ears. Try again?");
  } finally {
    dots.hidden = true;
    busy = false;
  }
}

sprite.addEventListener("click", async () => {
  if (lastReply) {
    say(lastReply);
    try { await post("/api/say", { text: lastReply }); } catch (e) { /* voice optional */ }
  } else {
    greet();
  }
});

form.addEventListener("submit", (ev) => {
  ev.preventDefault();
  ask(input.value);
});

greet();
