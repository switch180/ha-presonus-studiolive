/*
 * StudioLive mixer card for Home Assistant.
 * Vertical faders (dB), live level meters, mute buttons and linked-pair labels for PreSonus
 * StudioLive buses. No dependencies; every value from Home Assistant is written with textContent
 * or numeric styles, never innerHTML.
 *
 * Meters arrive over the integration's own websocket subscription (never as entity states, so
 * they stay out of the recorder) and are drawn at most once per animation frame.
 *
 *   type: custom:studiolive-mixer-card
 *   title: Monitors
 *   meters: true         # live level meters (default true)
 *   entities:            # media_player entities from the A2 for StudioLive Series III integration
 *     - media_player.studiolive_24r_aux_5_6_monitors
 *     - media_player.studiolive_24r_aux_7_sub
 */
// The integration serves this file as a dashboard resource with ?v=<integration version>.
const VERSION = (() => {
  try {
    return new URL(import.meta.url).searchParams.get("v") || "dev";
  } catch (_err) {
    return "dev";
  }
})();
const METER_WS = "presonus_studiolive/subscribe_meters";
const FADER_WS = "presonus_studiolive/set_fader";
const METER_MIN_DB = -60;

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
// Meter level (dBFS) -> bar height in percent, linear in dB from METER_MIN_DB to 0.
function meterPct(db) {
  if (typeof db !== "number" || Number.isNaN(db)) return 0;
  return Math.min(100, Math.max(0, ((db - METER_MIN_DB) / -METER_MIN_DB) * 100));
}
// Meter paths for a bus: main is metered as left/right; a linked pair shows both sides.
function meterPaths(attrs) {
  const path = attrs.path;
  if (typeof path !== "string") return [];
  if (path === "main/ch1") return ["main/ch1/L", "main/ch1/R"];
  if (typeof attrs.linked_with === "string") return [path, attrs.linked_with];
  return [path];
}
// Entity name without its device's name ("StudioLive 24R Aux 7 Sub" -> "Aux 7 Sub").
function stripDevice(hass, entity, name) {
  const devId = hass.entities?.[entity]?.device_id;
  const dev = devId ? hass.devices?.[devId] : undefined;
  const devName = dev ? dev.name_by_user || dev.name : "";
  if (devName && typeof name === "string" && name.startsWith(`${devName} `) && name.length > devName.length + 1) {
    return name.slice(devName.length + 1);
  }
  return name;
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
  .strips { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; }
  .strip { display: flex; flex-direction: column; align-items: center; gap: 8px; min-width: 84px; flex: 0 1 auto;
           padding: 8px 6px; border-radius: 12px; background: var(--secondary-background-color); }
  .strip.unavailable { opacity: 0.5; }
  .db { font-variant-numeric: tabular-nums; font-size: 0.85em; color: var(--secondary-text-color); min-height: 1.2em; }
  .fader-wrap { height: 220px; width: 52px; display: flex; align-items: center; justify-content: center; position: relative; }
  .scale { position: absolute; left: 0; top: 0; bottom: 0; width: 100%; pointer-events: none; }
  .tick { position: absolute; left: 2px; right: 2px; border-top: 1px solid var(--divider-color); }
  .tick.unity { border-top: 2px solid var(--primary-color); }
  input[type=range] { writing-mode: vertical-lr; direction: rtl; width: 44px; height: 210px; margin: 0;
                      accent-color: var(--primary-color); cursor: pointer; touch-action: none; }
  button.mute { border: none; border-radius: 8px; padding: 0; width: 72px; min-height: 44px; font-size: 0.95em;
                font-weight: 600; cursor: pointer; touch-action: manipulation;
                background: var(--card-background-color); color: var(--primary-text-color);
                box-shadow: inset 0 0 0 1px var(--divider-color); }
  button.mute.on { background: var(--error-color, #db4437); color: #fff; box-shadow: none; }
  .name { font-size: 0.85em; text-align: center; max-width: 84px; overflow: hidden; text-overflow: ellipsis;
          white-space: nowrap; color: var(--primary-text-color); }
  .link { font-size: 0.7em; color: var(--secondary-text-color); }
  .warn { color: var(--error-color); padding: 8px; }
  .fader-row { display: flex; align-items: center; gap: 4px; }
  .meters { display: flex; gap: 2px; height: 210px; }
  .meters.hidden { display: none; }
  .bar { position: relative; width: 6px; height: 100%; border-radius: 3px; overflow: hidden;
         background: linear-gradient(to top, #2e7d32 0%, #43a047 70%, #fdd835 80%, #fb8c00 92%, #e53935 100%); }
  .bar .mask { position: absolute; left: 0; right: 0; top: 0; height: 100%;
               background: var(--card-background-color, #1c1c1c); opacity: 0.92; }
  .bar .peak { position: absolute; left: 0; right: 0; height: 2px; bottom: 0;
               background: var(--primary-text-color); opacity: 0; }
`;

class StudioLiveMixerCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._strips = new Map();
    this._dragging = new Set();
    this._timers = new Map();
    this._levels = new Map();       // meter path -> [level_db, peak_db]
    this._meterSubs = [];           // promises of unsubscribe functions
    this._meterKey = "";
    this._meterGen = 0;             // bumped on every (re)subscribe; stale callbacks are ignored
    this._meterRetryAt = 0;         // after a failed subscribe, retry no sooner than this
    this._meterBackoff = 0;
    this._raf = 0;
  }

  connectedCallback() {
    this._syncMeters();
  }

  disconnectedCallback() {
    this._unsubscribeMeters();
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = 0;
  }

  static getConfigElement() {
    return document.createElement("studiolive-mixer-card-editor");
  }

  static getStubConfig(hass) {
    const ents = Object.keys(hass.states).filter(
      (e) => e.startsWith("media_player.") && hass.entities?.[e]?.platform === "presonus_studiolive",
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
      meters: config.meters !== false,
    };
    this._unsubscribeMeters();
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
    fader.setAttribute("aria-label", `${cfg.name || cfg.entity} fader`);
    wrap.append(scale, fader);
    const meters = document.createElement("div");
    meters.className = this._config.meters ? "meters" : "meters hidden";
    meters.setAttribute("aria-hidden", "true");
    const row = document.createElement("div");
    row.className = "fader-row";
    row.append(meters, wrap);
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
    fader.addEventListener("pointercancel", release);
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
    el.append(db, row, mute, name, link);
    return { el, db, fader, mute, name, link, cfg, meters, bars: [], paths: [], device: "" };
  }

  _send(entity, value, final) {
    // throttle to ~10 updates/s while dragging; always send the final value
    if (this._timers.has(entity) && !final) return;
    clearTimeout(this._timers.get(entity));
    // The fader is the raw console fader (up to +10 dB), independent of the media player's
    // "max level at 100%" option; older integrations only offer volume_set.
    const attrs = this._hass.states[entity]?.attributes;
    if (typeof attrs?.fader_position === "number") {
      this._hass
        .callWS({ type: FADER_WS, entity_id: entity, position: value })
        .catch((err) => console.warn("studiolive-mixer-card: fader write failed", err));
    } else {
      this._hass.callService("media_player", "volume_set", { entity_id: entity, volume_level: value });
    }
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
      s.name.textContent = s.cfg.name || stripDevice(this._hass, entity, a.friendly_name) || entity;
      s.name.title = a.friendly_name || entity;
      s.link.textContent = a.linked_with ? "linked pair" : "";
      s.mute.classList.toggle("on", Boolean(a.is_volume_muted));
      s.mute.setAttribute("aria-pressed", a.is_volume_muted ? "true" : "false");
      this._setMeterPaths(s, ok && this._config.meters ? meterPaths(a) : []);
      const pos = typeof a.fader_position === "number" ? a.fader_position : a.volume_level;
      if (!this._dragging.has(entity) && typeof pos === "number") {
        s.fader.value = String(pos);
        s.db.textContent = fmtDb(typeof a.volume_db === "number" ? a.volume_db : posToDb(pos));
      }
    }
    this._syncMeters();
  }

  // ------------------------------------------------------------------ meters
  _setMeterPaths(s, paths) {
    const device = this._hass?.entities?.[s.cfg.entity]?.device_id || "";
    if (device === s.device && paths.length === s.paths.length && paths.every((p, i) => p === s.paths[i])) return;
    s.paths = paths;
    s.device = device;
    s.meters.textContent = "";
    s.bars = paths.map((path) => {
      const bar = document.createElement("div");
      bar.className = "bar";
      const mask = document.createElement("div");
      mask.className = "mask";
      const peak = document.createElement("div");
      peak.className = "peak";
      bar.append(mask, peak);
      s.meters.appendChild(bar);
      return { key: `${s.device}|${path}`, mask, peak };
    });
    s.meters.classList.toggle("hidden", paths.length === 0);
    this._paintStrip(s);
  }

  // One subscription per console (device), covering the meter paths of its strips.
  _syncMeters() {
    if (!this._hass || !this._config || !this.isConnected) return;
    const groups = new Map();
    if (this._config.meters) {
      for (const [entity, s] of this._strips) {
        if (s.paths.length === 0) continue;
        const device = this._hass.entities?.[entity]?.device_id || "";
        const g = groups.get(device) || { entity_id: entity, paths: new Set() };
        s.paths.forEach((p) => g.paths.add(p));
        groups.set(device, g);
      }
    }
    const wanted = [...groups.entries()].map(([device, g]) => ({
      device,
      entity_id: g.entity_id,
      paths: [...g.paths].sort(),
    }));
    const key = JSON.stringify(wanted);
    if (key === this._meterKey) {
      // unchanged: keep healthy subscriptions; after a failure wait for the backoff to pass
      if (this._meterRetryAt === 0 || Date.now() < this._meterRetryAt) return;
    }
    this._unsubscribeMeters();
    this._meterKey = key;
    const conn = this._hass.connection;
    if (!conn || typeof conn.subscribeMessage !== "function") return;
    const gen = this._meterGen;
    for (const w of wanted) {
      const sub = conn
        .subscribeMessage((msg) => {
          if (gen === this._meterGen) this._onMeters(w.device, msg);
        }, { type: METER_WS, entity_id: w.entity_id, paths: w.paths })
        .then((unsub) => {
          if (gen === this._meterGen) this._meterBackoff = 0;
          return unsub;
        })
        .catch((err) => {
          console.warn("studiolive-mixer-card: meters unavailable", err && err.message);
          if (gen === this._meterGen) {
            // retry on a later hass update, backing off 5 s .. 60 s
            this._meterBackoff = Math.min(60000, Math.max(5000, this._meterBackoff * 2));
            this._meterRetryAt = Date.now() + this._meterBackoff;
          }
          return null;
        });
      this._meterSubs.push(sub);
    }
  }

  _unsubscribeMeters() {
    for (const sub of this._meterSubs) {
      sub.then((unsub) => (typeof unsub === "function" ? unsub() : undefined)).catch(() => {});
    }
    this._meterSubs = [];
    this._meterKey = "";
    this._meterRetryAt = 0;
    this._meterGen += 1;
  }

  _onMeters(device, msg) {
    if (!msg || typeof msg !== "object") return;
    for (const [path, v] of Object.entries(msg)) {
      if (Array.isArray(v) && v.length === 2) {
        this._levels.set(`${device}|${path}`, [Number(v[0]), Number(v[1])]);
      }
    }
    if (!this._raf) {
      this._raf = requestAnimationFrame(() => {
        this._raf = 0;
        for (const s of this._strips.values()) this._paintStrip(s);
      });
    }
  }

  _paintStrip(s) {
    for (const b of s.bars) {
      const lv = this._levels.get(b.key);
      const level = lv ? meterPct(lv[0]) : 0;
      const peak = lv ? meterPct(lv[1]) : 0;
      b.mask.style.height = `${100 - level}%`;
      b.peak.style.bottom = `calc(${peak}% - 2px)`;
      b.peak.style.opacity = peak > 0 ? "0.9" : "0";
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
      this._form.computeLabel = (s) =>
        ({ title: "Title", entities: "Bus media players", meters: "Live level meters" })[s.name] || s.name;
      this._form.addEventListener("value-changed", (ev) => {
        const value = { ...ev.detail.value };
        if (Array.isArray(value.entities)) {
          // keep per-strip options (e.g. name:) of entities that stay in the list; the same
          // entity may be listed twice with different names, so match by entity + occurrence
          const before = new Map();
          const seen = new Map();
          const key = (id) => {
            const n = seen.get(id) || 0;
            seen.set(id, n + 1);
            return `${id}#${n}`;
          };
          for (const e of this._config.entities || []) {
            const item = typeof e === "string" ? { entity: e } : e;
            before.set(key(item.entity), item);
          }
          seen.clear();
          value.entities = value.entities.map((id) => {
            const old = before.get(key(id));
            return old && Object.keys(old).length > 1 ? old : id;
          });
        }
        this._config = { ...this._config, ...value };
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = [
      { name: "title", selector: { text: {} } },
      { name: "entities", selector: { entity: { multiple: true, filter: { integration: "presonus_studiolive", domain: "media_player" } } } },
      { name: "meters", selector: { boolean: {} } },
    ];
    this._form.data = {
      title: this._config.title || "",
      entities: (this._config.entities || []).map((e) => (typeof e === "string" ? e : e.entity)),
      meters: this._config.meters !== false,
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
    description: "Faders, live meters and mutes for StudioLive Series III buses",
    preview: true,
    documentationURL: "https://switch180.github.io/ha-presonus-studiolive/card/",
  });
  console.info(`%c STUDIOLIVE-MIXER-CARD %c ${VERSION} `, "background:#1a73e8;color:#fff", "");
}
