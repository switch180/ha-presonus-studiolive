/*
 * StudioLive mixer card for Home Assistant.
 * Vertical faders (dB), mute buttons and linked-pair labels for PreSonus StudioLive buses.
 * No dependencies; every value from Home Assistant is written with textContent, never innerHTML.
 *
 *   type: custom:studiolive-mixer-card
 *   title: Monitors
 *   entities:            # media_player entities from the PreSonus StudioLive integration
 *     - media_player.studiolive_24r_aux_5_6_monitors
 *     - media_player.studiolive_24r_aux_7_sub
 */
const VERSION = "0.1.0";

// Fader position (0..1) <-> dB, matching aiostudiolive.taper
const CURVE = [[0, -84], [0.06, -60], [0.146, -40], [0.492, -10], [1, 10]];
function posToDb(p) {
  p = Math.min(1, Math.max(0, p));
  for (let i = 1; i < CURVE.length; i++) {
    const [p0, d0] = CURVE[i - 1], [p1, d1] = CURVE[i];
    if (p <= p1) return d0 + ((d1 - d0) * (p - p0)) / (p1 - p0);
  }
  return 10;
}
function fmtDb(db) {
  if (db === null || db === undefined || Number.isNaN(db)) return "–";
  if (db <= -83.9) return "−∞";
  return `${db > 0 ? "+" : ""}${db.toFixed(1)} dB`;
}

const STYLE = `
  :host { display: block; }
  ha-card { padding: 12px 12px 16px; }
  .title { font-size: 1.1em; font-weight: 500; padding: 0 4px 10px; color: var(--primary-text-color); }
  .strips { display: flex; gap: 10px; overflow-x: auto; justify-content: flex-start; }
  .strip { display: flex; flex-direction: column; align-items: center; gap: 8px; min-width: 76px; flex: 0 0 auto;
           padding: 8px 6px; border-radius: 12px; background: var(--secondary-background-color); }
  .strip.unavailable { opacity: 0.5; }
  .db { font-variant-numeric: tabular-nums; font-size: 0.85em; color: var(--secondary-text-color); min-height: 1.2em; }
  .fader-wrap { height: 220px; width: 48px; display: flex; align-items: center; justify-content: center; position: relative; }
  .scale { position: absolute; left: 0; top: 0; bottom: 0; width: 100%; pointer-events: none; }
  .tick { position: absolute; left: 2px; right: 2px; border-top: 1px solid var(--divider-color); }
  .tick.unity { border-top: 2px solid var(--primary-color); }
  input[type=range] { writing-mode: vertical-lr; direction: rtl; width: 32px; height: 210px; margin: 0;
                      accent-color: var(--primary-color); cursor: pointer; }
  button.mute { border: none; border-radius: 8px; padding: 6px 0; width: 64px; font-weight: 600; cursor: pointer;
                background: var(--card-background-color); color: var(--primary-text-color);
                box-shadow: inset 0 0 0 1px var(--divider-color); }
  button.mute.on { background: var(--error-color, #db4437); color: #fff; box-shadow: none; }
  .name { font-size: 0.8em; text-align: center; max-width: 76px; overflow: hidden; text-overflow: ellipsis;
          white-space: nowrap; color: var(--primary-text-color); }
  .link { font-size: 0.7em; color: var(--secondary-text-color); }
  .warn { color: var(--error-color); padding: 8px; }
`;

class StudioLiveMixerCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._strips = new Map();
    this._dragging = new Set();
    this._timers = new Map();
  }

  static getConfigElement() {
    return document.createElement("studiolive-mixer-card-editor");
  }

  static getStubConfig(hass) {
    const ents = Object.keys(hass.states).filter(
      (e) => e.startsWith("media_player.") && hass.states[e].attributes.path !== undefined,
    );
    return { title: "StudioLive", entities: ents.slice(0, 4) };
  }

  setConfig(config) {
    if (!config || !Array.isArray(config.entities) || config.entities.length === 0) {
      throw new Error("Add at least one StudioLive media_player entity under 'entities'.");
    }
    this._config = {
      title: config.title,
      entities: config.entities.map((e) => (typeof e === "string" ? { entity: e } : e)),
    };
    this._build();
  }

  getCardSize() { return 6; }
  getGridOptions() { return { columns: 12, min_columns: 3, rows: 6 }; }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  _build() {
    const root = this.shadowRoot;
    root.textContent = "";
    const style = document.createElement("style");
    style.textContent = STYLE;
    const card = document.createElement("ha-card");
    if (this._config.title) {
      const t = document.createElement("div");
      t.className = "title";
      t.textContent = this._config.title;
      card.appendChild(t);
    }
    const strips = document.createElement("div");
    strips.className = "strips";
    this._strips.clear();
    for (const cfg of this._config.entities) {
      const strip = this._makeStrip(cfg);
      strips.appendChild(strip.el);
      this._strips.set(cfg.entity, strip);
    }
    card.appendChild(strips);
    root.append(style, card);
    this._update();
  }

  _makeStrip(cfg) {
    const el = document.createElement("div");
    el.className = "strip";
    const db = document.createElement("div");
    db.className = "db";
    const wrap = document.createElement("div");
    wrap.className = "fader-wrap";
    const scale = document.createElement("div");
    scale.className = "scale";
    for (const [pos, unity] of [[0.7466, true], [0.492, false], [0.146, false]]) {
      const tick = document.createElement("div");
      tick.className = unity ? "tick unity" : "tick";
      tick.style.bottom = `${5 + pos * 210}px`;
      scale.appendChild(tick);
    }
    const fader = document.createElement("input");
    fader.type = "range";
    fader.min = "0";
    fader.max = "1";
    fader.step = "0.001";
    fader.setAttribute("aria-label", `${cfg.name || cfg.entity} volume`);
    wrap.append(scale, fader);
    const mute = document.createElement("button");
    mute.className = "mute";
    mute.textContent = "MUTE";
    const name = document.createElement("div");
    name.className = "name";
    const link = document.createElement("div");
    link.className = "link";

    fader.addEventListener("pointerdown", () => this._dragging.add(cfg.entity));
    const release = () => {
      this._dragging.delete(cfg.entity);
      this._send(cfg.entity, Number(fader.value), true);
    };
    fader.addEventListener("pointerup", release);
    fader.addEventListener("change", release);
    fader.addEventListener("input", () => {
      db.textContent = fmtDb(posToDb(Number(fader.value)));
      this._send(cfg.entity, Number(fader.value), false);
    });
    mute.addEventListener("click", () => {
      const st = this._hass?.states[cfg.entity];
      if (!st) return;
      this._hass.callService("media_player", "volume_mute", {
        entity_id: cfg.entity,
        is_volume_muted: !st.attributes.is_volume_muted,
      });
    });
    el.append(db, wrap, mute, name, link);
    return { el, db, fader, mute, name, link, cfg };
  }

  _send(entity, value, final) {
    // throttle to ~10 updates/s while dragging; always send the final value
    if (this._timers.has(entity) && !final) return;
    clearTimeout(this._timers.get(entity));
    this._hass.callService("media_player", "volume_set", { entity_id: entity, volume_level: value });
    this._timers.set(entity, setTimeout(() => this._timers.delete(entity), 100));
  }

  _update() {
    if (!this._hass || !this._config) return;
    for (const [entity, s] of this._strips) {
      const st = this._hass.states[entity];
      if (!st) {
        s.name.textContent = entity;
        s.db.textContent = "not found";
        s.el.classList.add("unavailable");
        continue;
      }
      const a = st.attributes;
      const ok = st.state !== "unavailable";
      s.el.classList.toggle("unavailable", !ok);
      s.fader.disabled = !ok;
      s.mute.disabled = !ok;
      s.name.textContent = s.cfg.name || a.friendly_name || entity;
      s.name.title = a.friendly_name || entity;
      s.link.textContent = a.linked_with ? "linked pair" : "";
      s.mute.classList.toggle("on", Boolean(a.is_volume_muted));
      s.mute.setAttribute("aria-pressed", a.is_volume_muted ? "true" : "false");
      if (!this._dragging.has(entity) && typeof a.volume_level === "number") {
        s.fader.value = String(a.volume_level);
        s.db.textContent = fmtDb(typeof a.volume_db === "number" ? a.volume_db : posToDb(a.volume_level));
      }
    }
  }
}

class StudioLiveMixerCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._render();
  }
  set hass(hass) {
    this._hass = hass;
    this._render();
  }
  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) => ({ title: "Title", entities: "Bus media players" })[s.name] || s.name;
      this._form.addEventListener("value-changed", (ev) => {
        this._config = { ...this._config, ...ev.detail.value };
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = [
      { name: "title", selector: { text: {} } },
      { name: "entities", selector: { entity: { multiple: true, filter: { integration: "presonus_studiolive", domain: "media_player" } } } },
    ];
    this._form.data = {
      title: this._config.title || "",
      entities: (this._config.entities || []).map((e) => (typeof e === "string" ? e : e.entity)),
    };
  }
}

if (!customElements.get("studiolive-mixer-card")) {
  customElements.define("studiolive-mixer-card", StudioLiveMixerCard);
  customElements.define("studiolive-mixer-card-editor", StudioLiveMixerCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "studiolive-mixer-card",
    name: "StudioLive Mixer",
    description: "Faders and mutes for PreSonus StudioLive buses",
    preview: false,
    documentationURL: "https://switch180.github.io/ha-presonus-studiolive/card/",
  });
  console.info(`%c STUDIOLIVE-MIXER-CARD %c ${VERSION} `, "background:#1a73e8;color:#fff", "");
}
