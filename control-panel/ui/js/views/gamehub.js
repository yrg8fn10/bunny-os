/* Game Hub — Bunny OS's own Game Mode launcher. Entering Game Mode lands
 * here first: pick a game or a launcher, with Steam one tap away and Bun
 * Bun's shelf front and centre. Desktop Mode keeps Home as its landing
 * view; the kiosk session deep-links this one with --view=gamehub. */

import { DEMO_GAMES, bytes, esc, gradientFor, icon, initials, platformLabel } from '../util.js';
import { games, gameId, lastPlayed, modeLabel, platforms } from './data.js';

function gameCard(game, index) {
  const title = game.title || 'Untitled';
  return `<button class="game-card" data-focusable data-action="launch-game"
      data-platform="${esc(game.platform || 'steam')}"
      data-game="${esc(game.game_id || game.id || gameId(game))}"
      data-title="${esc(title)}" style="animation-delay:${index * 30}ms">
    <span class="game-card__art" style="--art:${gradientFor(title)}">
      <span class="game-card__mono">${esc(initials(title))}</span>
      <span class="game-card__badge">${esc(platformLabel(game.platform))}</span>
    </span>
    <span class="game-card__body">
      <span class="game-card__name">${esc(title)}</span>
      <span class="game-card__meta">${esc(lastPlayed(game))}${game.size_bytes ? ` · ${bytes(game.size_bytes)}` : ''}</span>
    </span>
  </button>`;
}

function launcherTile(platform) {
  const label = platformLabel(platform.id);
  const ready = platform.installed !== false;
  return `<button class="tile" data-focusable data-action="launch-platform"
      data-platform="${esc(platform.id)}">
    <span class="tile__icon">${icon('play')}</span>
    <span class="tile__body">
      <span class="tile__name">${esc(label)}</span>
      <span class="tile__desc">${esc(platform.note || '')}</span>
    </span>
    <span class="badge ${ready ? 'badge--on' : 'badge--off'}">${ready ? 'Ready' : 'Install'}</span>
  </button>`;
}

export function render(root, ctx) {
  const { state } = ctx;
  const mode = state.status?.mode || 'gaming';
  const catalogue = games(state);
  const recent = catalogue.slice(0, 8);
  const resume = recent[0] || DEMO_GAMES[0];
  const bunbun = state.bunbun || {};
  const online = Boolean(bunbun.online);
  const line = bunbun.line || 'Hi hi! Pick something to play and I will keep you company.';
  const launcherList = platforms(state).filter((platform) => platform.id !== 'desktop');

  root.innerHTML = `
    <div class="view__head">
      <div>
        <h1 class="view__title">Game <em>Hub</em></h1>
        <p class="view__sub">${esc(line)}</p>
      </div>
      <div class="view__aside">
        <span class="chip chip--ghost" data-state="${online ? 'online' : 'offline'}">
          <span class="dot"></span>${online ? 'Bun Bun online' : 'Bun Bun offline'}
        </span>
        <span class="badge badge--live">${esc(modeLabel(mode))}</span>
      </div>
    </div>

    <section class="hero">
      <div class="hero__body">
        <span class="hero__eyebrow">${icon('play')} Resume where you left off</span>
        <h2 class="hero__title">${esc(resume.title)}<span>${esc(platformLabel(resume.platform))}</span></h2>
        <p class="hero__text">${esc(lastPlayed(resume))}. Bun Bun runs locally and rides along while you play.</p>
        <div class="hero__actions">
          <button class="btn btn--primary" data-focusable data-action="launch-game"
                  data-platform="${esc(resume.platform || 'steam')}"
                  data-game="${esc(resume.game_id || resume.id || '')}"
                  data-title="${esc(resume.title || '')}">${icon('play')} Play now</button>
          <button class="btn" data-focusable data-action="launch-platform" data-platform="steam">${icon('play')} Open Steam</button>
          <button class="btn btn--ghost" data-focusable data-action="navigate" data-view="bunbun">${icon('mode')} Chat with Bun Bun</button>
        </div>
      </div>
      <div class="hero__art">
        <img src="assets/bunny.svg" alt="" width="260" height="260">
      </div>
    </section>

    <section class="section">
      <div class="section__head">
        <h2 class="section__title">Launchers</h2>
        <button class="section__link" data-focusable data-action="navigate" data-view="platforms">
          Manage platforms ${icon('arrow')}
        </button>
      </div>
      <div class="stack">${launcherList.map(launcherTile).join('')}</div>
    </section>

    <section class="section">
      <div class="section__head">
        <h2 class="section__title">Your games</h2>
        <button class="section__link" data-focusable data-action="refresh-library">
          Refresh ${icon('arrow')}
        </button>
      </div>
      ${recent.length
        ? `<div class="grid grid--games">${recent.map(gameCard).join('')}</div>`
        : '<p class="view__sub">No games found yet. Open Steam once and your library shows up here.</p>'}
    </section>
  `;
}
