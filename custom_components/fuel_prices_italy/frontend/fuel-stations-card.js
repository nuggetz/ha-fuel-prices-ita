/* Fuel Stations Card – the cheapest stations of a Fuel Prices Italy "cheapest" sensor, with price,
 * distance and when each price was reported. Tap a station to open it in a maps app.
 * Served and loaded by the fuel_prices_italy integration: no resource to add.
 *
 * type: custom:fuel-stations-card
 * entity: sensor.fuel_prices_italy_gasoline_self_service_cheapest_5
 * title: Petrol            # optional
 * max_rows: 10             # optional, default all the sensor has
 * show_date: true          # optional
 * layout: list             # optional: list (default) or sign, a roadside price board per station
 */

// ---------- logic (exported for the tests) ----------

export const STRINGS = {
  en: {
    no_data: "No stations: check the entity, it must be a \"cheapest\" sensor of Fuel Prices Italy.",
    today: "today", open_with: "Open with", apple: "Apple Maps", google: "Google Maps", osm: "OpenStreetMap",
    here: "Map here", other: "Other…", cancel: "Cancel", station: "Fuel station",
    f_entity: "Cheapest stations sensor", f_title: "Title", f_max_rows: "Rows to show", f_show_date: "Show when each price was reported",
    f_layout: "Look", layout_list: "List", layout_sign: "Price signs", cheapest: "cheapest", per_litre: "euro per litre",
  },
  it: {
    no_data: "Nessun distributore: controlla l'entità, deve essere un sensore \"più economiche\" di Fuel Prices Italy.",
    today: "oggi", open_with: "Apri con", apple: "Apple Mappe", google: "Google Maps", osm: "OpenStreetMap",
    here: "Mappa qui", other: "Altro…", cancel: "Annulla", station: "Distributore",
    f_entity: "Sensore dei distributori più economici", f_title: "Titolo", f_max_rows: "Righe da mostrare", f_show_date: "Mostra quando è stato comunicato ogni prezzo",
    f_layout: "Aspetto", layout_list: "Elenco", layout_sign: "Insegne prezzi", cheapest: "più economico", per_litre: "euro al litro",
  },
};

export function lang(hass) {
  const l = hass?.locale?.language || hass?.language || "en";
  return l.toLowerCase().startsWith("it") ? "it" : "en";
}

export const t = (lg, key) => STRINGS[lg]?.[key] ?? STRINGS.en[key] ?? key;

export function normalizeConfig(raw) {
  const empty = (v) => v == null || v === "";
  if (!raw || empty(raw.entity)) throw new Error("fuel-stations-card: 'entity' is required");
  const c = {};
  for (const [k, v] of Object.entries(raw)) if (!empty(v)) c[k] = v;
  c.show_date ??= true;
  c.layout = c.layout === "sign" ? "sign" : "list";
  return c;
}

export function rows(stateObj, max) {
  const list = stateObj?.attributes?.stations;
  if (!Array.isArray(list)) return [];
  return list.slice(0, max > 0 ? max : undefined).map((s) => ({ ...s, title: s.brand || s.name || "" }));
}

/** Lowest price in the list (null when none has a price): every station at that price is highlighted. */
export function cheapest(list) {
  const p = list.map((s) => s.price).filter((v) => typeof v === "number" && Number.isFinite(v));
  return p.length ? Math.min(...p) : null;
}

/** 1.829 -> { big: [1, 8, 2], small: 9 }, the way price signs show it; null without a price. */
export function signDigits(price) {
  if (typeof price !== "number" || !Number.isFinite(price) || price < 0 || price >= 10) return null;
  const d = price.toFixed(3).replace(".", "").split("").map(Number);
  return { big: d.slice(0, 3), small: d[3] };
}

/** MIMIT addresses: drop the postcode and town ("VIA ROMA 1 00100, ROMA" -> "Via Roma 1"), all-caps to title case. */
export function shortAddress(a) {
  const address = String(a || "");
  const town = address.lastIndexOf(", ");
  const street = town < 0 ? address : address.slice(0, town);
  const s = street.replace(/[\s,-]+\d{5}\s*,.*$/, "")
    .replace(/[\s,-]*\d{5}[\s,-]*$/, "").replace(/[\s,-]+$/, "").trim().replace(/\s{2,}/g, " ");
  if (s !== s.toUpperCase()) return s;
  return s.replace(/\p{L}[\p{L}.\d]*/gu, (word) => {
    if (/^(?:S\.?[SP]|K\.?M|S\.?N(?:\.?C)?)\.?\d*$/.test(word)) return word;
    return word[0] + word.slice(1).toLowerCase();
  });
}

/** "16/12/2026 08:51:00" -> "today 08:51" when it is today, else "16/12". */
export function when(updated, now, lg) {
  const m = /^(\d{2})\/(\d{2})\/(\d{4})\s+(\d{2}):(\d{2})/.exec(updated || "");
  if (!m) return "";
  const [, d, mo, y, h, mi] = m;
  const today = now.getDate() === +d && now.getMonth() + 1 === +mo && now.getFullYear() === +y;
  return today ? `${t(lg, "today")} ${h}:${mi}` : `${d}/${mo}`;
}

export function mapLinks(s) {
  const lat = s.latitude, lon = s.longitude, q = encodeURIComponent(s.brand || s.name || "Fuel");
  return {
    apple: `https://maps.apple.com/?daddr=${lat},${lon}&dirflg=d&q=${q}`,
    google: `https://www.google.com/maps/dir/?api=1&destination=${lat},${lon}&travelmode=driving`,
    osm: `https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=%3B${lat}%2C${lon}`,
    geo: `geo:${lat},${lon}?q=${lat},${lon}(${q})`,
    embed: `https://www.openstreetmap.org/export/embed.html?bbox=${lon - 0.006},${lat - 0.004},${lon + 0.006},${lat + 0.004}&layer=mapnik&marker=${lat},${lon}`,
  };
}

export function formSchema(lg) {
  return [
    { name: "entity", required: true, selector: { entity: { domain: "sensor", integration: "fuel_prices_italy" } } },
    { name: "title", selector: { text: {} } },
    { name: "max_rows", selector: { number: { min: 1, max: 30, mode: "box" } } },
    { name: "show_date", selector: { boolean: {} } },
    { name: "layout", selector: { select: { mode: "dropdown", options: ["list", "sign"].map((v) => ({ value: v, label: t(lg, `layout_${v}`) })) } } },
  ].map((f) => ({ ...f, label: t(lg, `f_${f.name}`) }));
}

// ---------- map sheet ----------

const PUMP = `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M18 10a1 1 0 0 1-1-1 1 1 0 0 1 1-1 1 1 0 0 1 1 1 1 1 0 0 1-1 1m-6 0H6V5h6m7.77 2.23.01-.01-3.72-3.72L15 4.56l2.11 2.11C16.17 7 15.5 7.93 15.5 9a2.5 2.5 0 0 0 2.5 2.5c.36 0 .69-.08 1-.21v7.21a1 1 0 0 1-1 1 1 1 0 0 1-1-1V14a2 2 0 0 0-2-2h-1V5a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v16h10v-7.5h1.5v5a2.5 2.5 0 0 0 2.5 2.5 2.5 2.5 0 0 0 2.5-2.5V9c0-.69-.28-1.32-.73-1.77Z"/></svg>`;

function openStation(s, lg) {
  if (s.latitude == null || s.longitude == null) return;
  const L = mapLinks(s);
  // Android: geo: opens the default maps app; if nothing took it, show the sheet.
  if (/Android/i.test(navigator.userAgent)) {
    location.href = L.geo;
    setTimeout(() => { if (document.visibilityState === "visible") sheet(s, L, lg); }, 1500);
    return;
  }
  sheet(s, L, lg);
}

function sheet(s, L, lg) {
  document.getElementById("fuel-stations-sheet")?.remove();
  const title = s.brand || s.name || t(lg, "station");
  const root = document.createElement("div");
  root.id = "fuel-stations-sheet";
  root.innerHTML = `<style>
#fuel-stations-sheet{position:fixed;inset:0;z-index:10000;display:flex;align-items:flex-end;justify-content:center;background:rgba(0,0,0,.35);font-family:var(--ha-font-family-body,system-ui,sans-serif)}
#fuel-stations-sheet .sheet{width:min(480px,100%);box-sizing:border-box;margin:0 8px calc(8px + env(safe-area-inset-bottom));padding:14px;border-radius:22px;background:var(--card-background-color,#fff);color:var(--primary-text-color,#111);box-shadow:0 10px 40px rgba(0,0,0,.3)}
#fuel-stations-sheet h3{margin:2px 4px;font-size:17px}
#fuel-stations-sheet p{margin:0 4px 12px;font-size:13px;opacity:.65}
#fuel-stations-sheet button{display:block;width:100%;margin:6px 0;padding:14px;border:0;border-radius:14px;font:inherit;font-size:16px;text-align:left;cursor:pointer;color:inherit;background:var(--secondary-background-color,#f1f1f1)}
#fuel-stations-sheet button.cancel{text-align:center;background:transparent;opacity:.7}
#fuel-stations-sheet iframe{width:100%;height:300px;border:0;border-radius:14px;margin-bottom:6px}
</style>
<div class="sheet" role="dialog">
  <h3></h3><p></p>
  <div class="choices">${["apple", "google", "osm", "here", "other"].map((k) => `<button data-k="${k}">${t(lg, k)}</button>`).join("")}</div>
  <button class="cancel">${t(lg, "cancel")}</button>
</div>`;
  root.querySelector(".sheet").setAttribute("aria-label", t(lg, "open_with"));
  root.querySelector("h3").textContent = title;
  root.querySelector("p").textContent = s.address || t(lg, "open_with");
  const close = () => root.remove();
  root.addEventListener("click", (e) => { if (e.target === root) close(); });
  root.querySelector(".cancel").onclick = close;
  root.querySelectorAll(".choices button").forEach((b) => {
    b.onclick = async () => {
      const k = b.dataset.k;
      if (k === "here") {
        const f = document.createElement("iframe");
        f.src = L.embed; f.title = title;
        root.querySelector(".choices").replaceChildren(f);
        return;
      }
      if (k === "other") {
        // share sheet = any other maps app (Waze, …): most of them read a Google Maps link
        if (navigator.share) {
          try { await navigator.share({ title, text: `${s.latitude},${s.longitude}`, url: L.google }); } catch (_) { /* cancelled */ }
        } else window.open(L.google, "_blank");
        close();
        return;
      }
      window.open(L[k], "_blank");
      close();
    };
  });
  document.body.appendChild(root);
}

// ---------- price sign ----------

// Seven segments a..g in a 30x50 box, each a stretched hexagon 6 units thick (W = half the thickness)
const W = 3;
const hSeg = (y) => `6,${y} ${6 + W},${y - W} ${24 - W},${y - W} 24,${y} ${24 - W},${y + W} ${6 + W},${y + W}`;
const vSeg = (x, y1, y2) => `${x},${y1} ${x + W},${y1 + W} ${x + W},${y2 - W} ${x},${y2} ${x - W},${y2 - W} ${x - W},${y1 + W}`;
const SEG = { a: hSeg(4), b: vSeg(25, 5, 24), c: vSeg(25, 26, 45), d: hSeg(46), e: vSeg(5, 26, 45), f: vSeg(5, 5, 24), g: hSeg(25) };
const LIT = ["abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc", "abcdefg", "abcdfg"];
const digitSvg = (n, cls) => `<svg class="${cls}" viewBox="0 0 30 50" aria-hidden="true">${Object.entries(SEG)
  .map(([k, pts]) => `<polygon points="${pts}" class="${LIT[n]?.includes(k) ? "on" : "off"}"/>`).join("")}</svg>`;

function board(price, best, label) {
  const b = document.createElement("div");
  b.className = best ? "board best" : "board";
  b.setAttribute("role", "img");
  b.setAttribute("aria-label", label);
  const d = signDigits(price);
  // only digits 0-9 and fixed markup reach innerHTML
  b.innerHTML = d
    ? `${digitSvg(d.big[0], "big")}<i class="dot"></i>${digitSvg(d.big[1], "big")}${digitSvg(d.big[2], "big")}${digitSvg(d.small, "small")}`
    : `${digitSvg(-1, "big")}<i class="dot"></i>${digitSvg(-1, "big")}${digitSvg(-1, "big")}${digitSvg(-1, "small")}`;
  return b;
}

// ---------- card ----------

const STYLE = `
ha-card { padding: 6px 0 4px; }
.title { padding: 10px 16px 4px; font-size: 18px; font-weight: 600; color: var(--primary-text-color); }
.empty { padding: 14px 16px; color: var(--secondary-text-color); font-size: 14px; }
.row { display: flex; align-items: center; gap: 12px; padding: 9px 16px; cursor: pointer; border-top: 1px solid var(--divider-color, rgba(127,127,127,.15)); }
.row:first-of-type { border-top: 0; }
.row:hover { background: var(--secondary-background-color, rgba(127,127,127,.06)); }
.logo { flex: 0 0 36px; height: 36px; border-radius: 9px; background: #fff center / contain no-repeat; box-shadow: 0 0 0 1px rgba(0,0,0,.06);
  display: flex; align-items: center; justify-content: center; color: #8a8580; }
.logo svg { width: 20px; height: 20px; }
.name { flex: 1; min-width: 0; font-size: 15px; color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.right { text-align: right; font-variant-numeric: tabular-nums; }
.price { font-size: 15px; font-weight: 700; color: var(--primary-text-color); white-space: nowrap; }
.price span { font-weight: 500; color: var(--secondary-text-color); }
.date { font-size: 11px; color: var(--secondary-text-color); }
/* layout: sign */
ha-card.sign { padding: 8px 0; }
.sign .row { border-top: 0; background: var(--secondary-background-color, rgba(127,127,127,.06)); margin: 0 8px; padding: 8px 10px; border-radius: 10px; border-left: 4px solid #ffd200; }
.sign .row + .row { margin-top: 6px; }
.sign .row.best { border-left-color: #4caf50; }
.sign .logo { flex-basis: 40px; height: 40px; }
.text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.text > div { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sign .name { font-weight: 700; }
.addr { font-size: 12px; color: var(--secondary-text-color); }
.meta { font-size: 11px; font-weight: 600; color: var(--secondary-text-color); margin-top: 2px; }
.meta b { color: #4caf50; }
.board { flex: none; display: flex; align-items: flex-start; gap: 1px; padding: 5px 6px; background: #050505;
  border: 2px solid #333; border-radius: 8px; --led: #ffd200; }
.board.best { --led: #5dff7a; }
.board svg { display: block; transform: skewX(-4deg); }
.board .big { width: 17px; height: 29px; }
.board .small { width: 9px; height: 15px; margin-left: 2px; }
.board .on { fill: var(--led); }
.board .off { fill: rgba(255, 255, 255, .07); }
.board .dot { width: 5px; height: 5px; align-self: flex-end; margin: 0 1px 1px; background: var(--led); }
`;

const Base = globalThis.HTMLElement ?? class {};

class FuelStationsCard extends Base {
  setConfig(c) {
    this._config = normalizeConfig(c);
    this._key = null;
    this._render();
  }
  set hass(h) { this._hass = h; this._render(); }
  getCardSize() { return 1 + Math.min(rows(this._hass?.states?.[this._config?.entity], this._config?.max_rows).length || 1, 10); }

  static getConfigForm() {
    const lg = lang(document.querySelector("home-assistant")?.hass);
    return { schema: formSchema(lg), computeLabel: (f) => f.label ?? f.name };
  }

  static getStubConfig(hass) {
    const id = Object.keys(hass?.states || {}).find((e) => e.startsWith("sensor.") && Array.isArray(hass.states[e].attributes?.stations));
    return { entity: id || "" };
  }

  _render() {
    const h = this._hass, c = this._config;
    if (!h || !c) return;
    const stateObj = h.states[c.entity];
    const lg = lang(h);
    // redraw only when something shown changes (hass is set on every state change in HA)
    const key = JSON.stringify([stateObj?.attributes?.stations, lg, c, new Date().toDateString()]);
    if (key === this._key) return;
    this._key = key;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });

    const list = rows(stateObj, c.max_rows);
    const num = h.locale?.language || h.language || "en";
    const price = (v) => v == null ? "–" : Number(v).toLocaleString(num, { minimumFractionDigits: 3, maximumFractionDigits: 3 });
    const km = (v) => v == null ? "" : ` · ${Number(v).toLocaleString(num, { maximumFractionDigits: 1, minimumFractionDigits: 1 })} km`;
    const now = new Date();

    const card = document.createElement("ha-card");
    const sign = c.layout === "sign";
    if (sign) card.className = "sign";
    const low = sign ? cheapest(list) : null;
    if (c.title) {
      const ti = document.createElement("div"); ti.className = "title"; ti.textContent = c.title; card.append(ti);
    }
    if (!list.length) {
      const e = document.createElement("div"); e.className = "empty"; e.textContent = t(lg, "no_data"); card.append(e);
    }
    for (const s of list) {
      const row = document.createElement("div");
      row.className = "row"; row.tabIndex = 0; row.setAttribute("role", "button");
      const logo = document.createElement("div");
      logo.className = "logo";
      // logo URLs come from the integration (same origin, fixed path): no user text in the CSS
      if (s.logo && /^\/fuel_prices_italy\/logos\/[\w.-]+$/.test(s.logo)) logo.style.backgroundImage = `url("${s.logo}")`;
      else logo.innerHTML = PUMP;
      const name = document.createElement("div"); name.className = "name"; name.textContent = s.title;
      if (sign) {
        const best = low != null && s.price === low;
        if (best) row.classList.add("best");
        const text = document.createElement("div"); text.className = "text";
        text.append(name);
        const address = shortAddress(s.address);
        if (address) {
          const addr = document.createElement("div"); addr.className = "addr"; addr.textContent = address;
          text.append(addr);
        }
        const meta = document.createElement("div"); meta.className = "meta";
        if (best) { const b = document.createElement("b"); b.textContent = `● ${t(lg, "cheapest")}`; meta.append(b, " · "); }
        meta.append(km(s.distance_km).replace(/^ · /, ""), c.show_date && s.updated ? ` · ${when(s.updated, now, lg)}` : "");
        text.append(meta);
        row.append(logo, text, board(s.price, best, `${price(s.price)} ${t(lg, "per_litre")}`));
      } else {
        const right = document.createElement("div"); right.className = "right";
        const p = document.createElement("div"); p.className = "price";
        p.textContent = `${price(s.price)} €`;
        const d = document.createElement("span"); d.textContent = km(s.distance_km); p.append(d);
        right.append(p);
        if (c.show_date) { const w = document.createElement("div"); w.className = "date"; w.textContent = when(s.updated, now, lg); right.append(w); }
        row.append(logo, name, right);
      }
      const go = () => openStation(s, lg);
      row.addEventListener("click", go);
      row.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
      card.append(row);
    }
    const style = document.createElement("style"); style.textContent = STYLE;
    this.shadowRoot.replaceChildren(style, card);
  }
}

if (typeof customElements !== "undefined" && !customElements.get("fuel-stations-card")) {
  customElements.define("fuel-stations-card", FuelStationsCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "fuel-stations-card", name: "Fuel Stations", preview: true,
    description: "The cheapest fuel stations near you (Fuel Prices Italy)" });
}
