// Carte de pression touristique — front statique (MapLibre GL JS, sans backend).
// Toutes les valeurs viennent de web/data/*.json produits par le pipeline Python.

const MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"];
const MOIS_C = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];
// Divergente bleu (calme) → gris neutre → rouge (saturé), 3 pas par bras.
const COLORS = ["#184f95", "#3987e5", "#9ec5f4", "#efede8", "#f3ab9b", "#e34948", "#a11d1c"];
const ND_COLOR = "#a9a8a3";
const SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]; // comparateur : ordre catégoriel fixe
const CAL_COLOR = "#6250d6"; // indice de calendrier : teinte distincte de l'échelle calme/saturé
const IND = {
  IP: { label: "Indice de pression", fmt: v => v.toFixed(0) },
  I: { label: "Touristes pour 100 habitants", fmt: v => fmtNum(v, v < 10 ? 1 : 0) },
  D: { label: "Touristes par km²", fmt: v => fmtNum(v, v < 10 ? 1 : 0) },
  S: { label: "Saisonnalité (1 = mois moyen)", fmt: v => v.toFixed(2).replace(".", ",") },
  N: { label: "Nuitées par mois", fmt: v => fmtCompact(v) },
};
const LAYERS = { pays: "pays", regions: "région NUTS 2", nuts3: "unité NUTS 3", zones: "zone touristique" };
const TYPE_FR = { littoral: "littoral", montagne: "montagne", ville: "ville", nature: "nature", ile: "île", culturel: "culturel" };
const NEIGHBOURS = {
  NO: ["SE", "FI", "DK", "IS", "FO"], SE: ["NO", "FI", "DK"], FI: ["SE", "NO", "EE"], DK: ["DE", "SE", "NO"],
  IS: ["NO", "FO"], FO: ["IS", "NO", "DK"], DE: ["DK", "NL", "BE", "LU", "FR", "CH", "AT", "CZ", "PL"],
  FR: ["BE", "LU", "DE", "CH", "IT", "ES"], IT: ["FR", "CH", "AT", "SI", "MT", "HR"], ES: ["FR", "PT"], PT: ["ES"],
  AT: ["DE", "CZ", "SK", "HU", "SI", "IT", "CH", "LI"], CH: ["DE", "FR", "IT", "AT", "LI"], LI: ["CH", "AT"],
  HR: ["SI", "HU", "RS", "ME", "IT"], SI: ["IT", "AT", "HU", "HR"], EL: ["AL", "MK", "BG", "CY", "IT"], CY: ["EL"],
  MT: ["IT"], BE: ["FR", "NL", "DE", "LU"], NL: ["BE", "DE"], LU: ["BE", "DE", "FR"], PL: ["DE", "CZ", "SK", "LT"],
  CZ: ["DE", "PL", "SK", "AT"], SK: ["CZ", "PL", "HU", "AT"], HU: ["AT", "SK", "RO", "RS", "HR", "SI"],
  RO: ["HU", "BG", "RS"], BG: ["RO", "EL", "RS", "MK"], RS: ["HU", "RO", "BG", "MK", "ME", "HR"], ME: ["HR", "RS", "AL"],
  AL: ["ME", "MK", "EL"], MK: ["RS", "BG", "EL", "AL"], LT: ["LV", "PL"], LV: ["LT", "EE"], EE: ["LV", "FI"],
  IE: ["UK"], UK: ["IE", "FR"],
};
const DEFAULT_W = { I: 0.45, D: 0.35, S: 0.20 };

const state = {
  layer: "regions", period: "ref", indicator: "IP", month: 7, months: null, // months: null = mois seul
  w: { ...DEFAULT_W }, calm: 7, selected: null, compare: [], breaks: null,
};
const cache = {};        // data_{layer}_{period}
const geoms = {};        // FeatureCollection par couche
const calendars = {};    // calendar_{layer}
let meta = null, zonesMeta = null, map = null, hoverId = null, playTimer = null;

// ---------- utilitaires ----------
function fmtNum(v, nd = 0) { return v.toLocaleString("fr-FR", { maximumFractionDigits: nd, minimumFractionDigits: nd }); }
function fmtCompact(v) {
  if (v >= 1e6) return fmtNum(v / 1e6, v >= 1e7 ? 0 : 1) + " M";
  if (v >= 1e3) return fmtNum(v / 1e3, v >= 1e4 ? 0 : 1) + " k";
  return fmtNum(v, 0);
}
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const at = (x, i) => (Array.isArray(x) ? x[i] : x);
const curData = () => cache[`${state.layer}_${state.period}`];
const feat = (geo, layer = state.layer) => geoms[layer]?.features.find(f => f.properties.geo === geo);
const quinz = q => `${q % 2 ? "2e" : "1re"} quinzaine ${["de janvier", "de février", "de mars", "d'avril", "de mai", "de juin", "de juillet", "d'août", "de septembre", "d'octobre", "de novembre", "de décembre"][q >> 1]}`;

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url} : ${r.status}`);
  return r.json();
}
async function loadData(layer, period) {
  const k = `${layer}_${period}`;
  if (!cache[k]) cache[k] = await getJSON(`data/data_${k}.json`);
  return cache[k];
}
async function loadGeom(layer) {
  if (!geoms[layer]) geoms[layer] = await getJSON(`data/geo_${layer}.geojson`);
  return geoms[layer];
}
async function loadCalendar(layer) {
  if (!calendars[layer]) calendars[layer] = await getJSON(`data/calendar_${layer}.json`).catch(() => ({}));
  return calendars[layer];
}

// Valeur mensuelle d'un indicateur pour une unité (IP recalculé avec les poids courants).
function monthly(u, ind, w = state.w) {
  if (!u) return Array(12).fill(null);
  if (ind !== "IP") return u[ind];
  const s = w.I + w.D + w.S || 1;
  return u.pI.map((_, i) => (u.pI[i] == null || u.pD[i] == null || u.pS[i] == null) ? null
    : (w.I * u.pI[i] + w.D * u.pD[i] + w.S * u.pS[i]) / s);
}
function valueFor(u, ind = state.indicator) {
  if (!u) return null;
  const arr = monthly(u, ind);
  const ms = state.months || [state.month];
  const vals = ms.map(m => arr[m - 1]).filter(v => v != null);
  if (!vals.length || vals.length < ms.length) return null;
  return vals.reduce((a, b) => a + b, 0) / vals.length;
}
function confFor(u) {
  const ms = state.months || [state.month];
  const order = { "n.d.": 0, "faible": 1, "moyen": 2, "élevé": 3 };
  return ms.map(m => at(u.conf, m - 1)).reduce((a, c) => order[c] < order[a] ? c : a, "élevé");
}

// Seuils des 7 classes = septiles du panel unités × 12 mois (couche, période, indicateur).
function computeBreaks(data, ind) {
  const all = [];
  for (const u of Object.values(data.units)) for (const v of monthly(u, ind)) if (v != null) all.push(v);
  all.sort((a, b) => a - b);
  if (!all.length) return [0, 0, 0, 0, 0, 0];
  const q = p => all[Math.min(all.length - 1, Math.floor(p * all.length))];
  return [1, 2, 3, 4, 5, 6].map(k => q(k / 7));
}
const POOL = ["regions", "nuts3", "zones"];
const breakCache = {};
// Seuils communs aux couches régions, NUTS 3 et zones (mêmes rangs percentiles, cf. D-031).
async function poolBreaks(ind) {
  if (state.layer === "pays") return computeBreaks(curData(), ind);
  const key = `${state.period}|${ind}|${ind === "IP" ? [state.w.I, state.w.D, state.w.S].join() : ""}`;
  if (!breakCache[key]) {
    const ds = await Promise.all(POOL.map(l => loadData(l, state.period)));
    const units = {};
    ds.forEach((d, i) => Object.entries(d.units).forEach(([g, u]) => { units[POOL[i] + ":" + g] = u; }));
    breakCache[key] = computeBreaks({ units }, ind);
  }
  return breakCache[key];
}
function classOf(v, br) {
  if (v == null) return -1;
  let c = 0;
  while (c < br.length && v >= br[c]) c++;
  return c;
}

// ---------- carte ----------
function hatchImage() {
  const s = 8, c = document.createElement("canvas");
  c.width = c.height = s;
  const g = c.getContext("2d");
  g.strokeStyle = "rgba(40,40,38,.75)"; g.lineWidth = 1.2;
  g.beginPath(); g.moveTo(0, s); g.lineTo(s, 0); g.moveTo(-2, 2); g.lineTo(2, -2); g.moveTo(s - 2, s + 2); g.lineTo(s + 2, s - 2); g.stroke();
  return g.getImageData(0, 0, s, s);
}
function firstSymbolLayer() { return map.getStyle().layers.find(l => l.type === "symbol")?.id; }

async function setLayer(layer) {
  state.layer = layer;
  const [fc] = await Promise.all([loadGeom(layer), loadData(layer, state.period)]);
  const before = firstSymbolLayer();
  if (!map.getSource("units")) {
    map.addSource("units", { type: "geojson", data: fc });
    map.addLayer({
      id: "units-fill", type: "fill", source: "units",
      paint: {
        "fill-color": ["match", ["coalesce", ["feature-state", "cls"], -1],
          0, COLORS[0], 1, COLORS[1], 2, COLORS[2], 3, COLORS[3], 4, COLORS[4], 5, COLORS[5], 6, COLORS[6], ND_COLOR],
        "fill-opacity": ["case", ["boolean", ["feature-state", "masked"], false], 0.12,
          ["==", ["coalesce", ["feature-state", "cls"], -1], -1], 0.7, 0.82],
      },
    }, before);
    map.addLayer({
      id: "units-hatch", type: "fill", source: "units",
      paint: { "fill-pattern": "hatch", "fill-opacity": ["case", ["boolean", ["feature-state", "faible"], false], 0.9, 0] },
    }, before);
    map.addLayer({
      id: "units-line", type: "line", source: "units",
      paint: {
        "line-color": ["case", ["boolean", ["feature-state", "sel"], false], "#1f1f1d", "rgba(255,255,255,.85)"],
        "line-width": ["case", ["boolean", ["feature-state", "sel"], false], 2.4, ["boolean", ["feature-state", "hover"], false], 1.6, 0.5],
      },
    }, before);
    map.addSource("contour", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addLayer({ id: "zones-contour", type: "line", source: "contour",
      paint: { "line-color": "#55544f", "line-width": 0.9, "line-opacity": 0.8 } }, before);
    map.addLayer({ id: "zones-sel", type: "line", source: "contour", filter: ["==", ["get", "geo"], ""],
      paint: { "line-color": "#1f1f1d", "line-width": 2.6 } }, before);
    wireMapEvents();
  } else {
    map.removeFeatureState({ source: "units" });
    map.getSource("units").setData(fc);
  }
  const isZones = layer === "zones";
  map.setPaintProperty("units-line", "line-opacity", isZones ? 0 : 1);
  map.getSource("contour").setData(isZones ? await getJSON("data/geo_zones_contour.geojson") : { type: "FeatureCollection", features: [] });
  $("#warn-size").textContent = isZones
    ? "Zones : périmètres définis par communes (Norvège, données SSB) ou par unités NUTS (approximation signalée dans la fiche). Gris = pas encore de donnée communale."
    : "⚠ Une grande région dilue ses points chauds : un fjord bondé dans un comté peu peuplé peut paraître bleu. Utilisez la couche « zones touristiques » pour les destinations.";
  fillSearch();
  await refresh();
}

async function refresh() {
  const data = await loadData(state.layer, state.period);
  state.breaks = await poolBreaks(state.indicator);
  state.ipBreaks = await poolBreaks("IP");
  for (const f of geoms[state.layer].features) {
    const u = data.units[f.properties.geo];
    const cls = classOf(valueFor(u), state.breaks);
    map.setFeatureState({ source: "units", id: f.id }, {
      cls, masked: cls >= state.calm, faible: u ? confFor(u) === "faible" : false,
      sel: state.selected === f.properties.geo,
    });
  }
  map.setFilter("zones-sel", ["==", ["get", "geo"], state.layer === "zones" ? (state.selected || "") : ""]);
  renderLegend();
  if (state.selected) renderFiche();
  renderCompare();
}

function wireMapEvents() {
  const tip = $("#tooltip");
  map.on("mousemove", "units-fill", e => {
    const f = e.features[0];
    if (hoverId !== null && hoverId !== f.id) map.setFeatureState({ source: "units", id: hoverId }, { hover: false });
    hoverId = f.id;
    map.setFeatureState({ source: "units", id: f.id }, { hover: true });
    map.getCanvas().style.cursor = "pointer";
    const v = valueFor(curData()?.units[f.properties.geo]);
    tip.innerHTML = `<b>${esc(f.properties.nom)}</b><br><span class="tv">${IND[state.indicator].label} : ${v == null ? "n.d." : IND[state.indicator].fmt(v)}</span>`;
    tip.hidden = false;
    tip.style.left = Math.min(e.point.x + 14, window.innerWidth - 270) + "px";
    tip.style.top = (e.point.y + 14) + "px";
  });
  map.on("mouseleave", "units-fill", () => {
    if (hoverId !== null) map.setFeatureState({ source: "units", id: hoverId }, { hover: false });
    hoverId = null; tip.hidden = true; map.getCanvas().style.cursor = "";
  });
  map.on("click", "units-fill", e => select(e.features[0].properties.geo));
}

function select(geo, fly = false) {
  const prev = feat(state.selected);
  if (prev) map.setFeatureState({ source: "units", id: prev.id }, { sel: false });
  state.selected = geo;
  const f = feat(geo);
  if (!f) return;
  map.setFeatureState({ source: "units", id: f.id }, { sel: true });
  map.setFilter("zones-sel", ["==", ["get", "geo"], state.layer === "zones" ? geo : ""]);
  if (fly) map.fitBounds(bbox(f.geometry), { padding: 80, maxZoom: 8, duration: 800 });
  renderFiche();
}

function bbox(g) {
  let b = [180, 90, -180, -90];
  const walk = c => typeof c[0] === "number"
    ? (b = [Math.min(b[0], c[0]), Math.min(b[1], c[1]), Math.max(b[2], c[0]), Math.max(b[3], c[1])])
    : c.forEach(walk);
  walk(g.coordinates);
  return [[b[0], b[1]], [b[2], b[3]]];
}
const centers = {};
function center(f) {
  const k = state.layer + f.properties.geo;
  if (!centers[k]) { const [[a, b], [c, d]] = bbox(f.geometry); centers[k] = [(a + c) / 2, (b + d) / 2]; }
  return centers[k];
}
function distKm(a, b) {
  const r = Math.PI / 180, x = (b[0] - a[0]) * r * Math.cos((a[1] + b[1]) / 2 * r), y = (b[1] - a[1]) * r;
  return Math.hypot(x, y) * 6371;
}

// ---------- légende ----------
function renderLegend() {
  const ind = IND[state.indicator];
  const per = state.period === "ref" ? "réf. 2023-2025" : state.period;
  $("#legend").innerHTML = `
    <div class="ttl">${ind.label} — ${labelPeriod()} (${per})</div>
    <div class="bar">${COLORS.map((c, i) => `<span style="background:${c}" title="Classe ${i + 1}"></span>`).join("")}</div>
    <div class="ticks"><span></span>${state.breaks.map(v => `<span>${ind.fmt(v)}</span>`).join("")}</div>
    <div class="ends"><span>calme</span><span>${state.layer === "pays" ? "7 classes à effectifs égaux" : "classes communes régions · NUTS 3 · zones"}</span><span>saturé</span></div>
    <div class="extra"><span><i class="sw nd"></i>n.d.</span><span><i class="sw hatch"></i>confiance faible</span></div>`;
}
function labelPeriod() {
  if (!state.months) return MOIS[state.month - 1].toLowerCase();
  return { "12,1,2": "hiver (DJF)", "3,4,5": "printemps (MAM)", "6,7,8": "été (JJA)", "9,10,11": "automne (SON)" }[state.months.join(",")] || "année entière";
}

// ---------- alternatives plus calmes ----------
function alternatives(geo) {
  const data = curData();
  const f = feat(geo), u = data.units[geo];
  const br = state.ipBreaks;
  const c = classOf(valueFor(u, "IP"), br);
  if (c < 2) return { list: [], reason: c < 0 ? "pas de valeur ce mois-ci" : "déjà parmi les plus calmes" };
  const types = f.properties.types || [];
  const cc = f.properties.pays, near = new Set([cc, ...(NEIGHBOURS[cc] || [])]);
  const here = center(f);
  const cand = geoms[state.layer].features
    .filter(g => g.properties.geo !== geo && data.units[g.properties.geo])
    .map(g => ({ g, v: valueFor(data.units[g.properties.geo], "IP") }))
    .filter(x => x.v != null && classOf(x.v, br) <= c - 2)
    .map(x => ({ ...x, common: (x.g.properties.types || []).filter(t => types.includes(t)).length,
      d: distKm(here, center(x.g)), same: x.g.properties.pays === cc, near: near.has(x.g.properties.pays) }))
    .filter(x => !types.length || x.common > 0);
  const sorter = (a, b) => (b.same - a.same) || (b.common - a.common) || (a.d - b.d);
  // proximité réaliste : même pays ou voisin à moins de 1 500 km ; sinon élargissement jusqu'à 2 500 km
  let list = cand.filter(x => x.near && x.d <= 1500).sort(sorter).slice(0, 5);
  let far = false;
  if (!list.length) {
    list = cand.filter(x => x.d <= 2500).sort((a, b) => a.d - b.d).slice(0, 5);
    far = list.length > 0;
  }
  return { list, far, cls: c, reason: list.length ? null : "aucun lieu comparable nettement plus calme à moins de 2 500 km ce mois-ci" };
}

// ---------- fiche ----------
function sourcesFor(geo) {
  const codes = { pays: ["tour_occ_nin2m", "tour_ce_omr", "demo_r_pjanaggr3", "reg_area3"],
    regions: ["tour_occ_nin2m", "tour_ce_omn12", "demo_r_pjanaggr3", "reg_area3"],
    nuts3: ["tour_occ_nin2m", "tour_occ_nin3", "tour_ce_omn12", "tour_ce_oan3", "demo_r_pjanaggr3", "reg_area3"],
    zones: ["tour_occ_nin2m", "tour_occ_nin3", "tour_ce_omn12", "tour_ce_oan3", "demo_r_pjanaggr3", "reg_area3"] }[state.layer];
  let list = [...codes];
  if (state.layer === "zones") {
    const z = zonesMeta[geo];
    const comm = { IT: "ISTAT communes", IS: "Hagstofa SAM01603", FI: "Statistics Finland 11lm", CH: "OFS HESTA communes" };
    if (z.mode === "communes_ssb") list = ["SSB 12894", "tour_occ_nin2m", "tour_ce_omn12", "tour_ce_oan3", "GISCO lau_2024"];
    else if (z.mode === "communes") list = comm[z.pays] ? [comm[z.pays], "tour_occ_nin2m", "tour_occ_nin3", "tour_ce_oan3", "GISCO lau_2024"] : ["GISCO lau_2024"];
    else if (z.mode !== "nuts") list = [];
  }
  list.push("OpenHolidays");
  return meta.sources.filter(s => list.includes(s.code));
}

function renderFiche() {
  const el = $("#fiche");
  const data = curData();
  const f = feat(state.selected);
  if (!f || !data) { el.classList.add("hidden"); return; }
  const geo = state.selected, u = data.units[geo];
  const z = state.layer === "zones" ? zonesMeta[geo] : null;
  el.classList.remove("hidden");
  const types = (f.properties.types || []).map(t => `<span class="badge">${esc(TYPE_FR[t] || t)}</span>`).join(" ");
  let head = `<button class="close" aria-label="Fermer">×</button><h2>${esc(f.properties.nom)}</h2>
    <div class="meta">${state.layer === "zones" ? "" : esc(geo) + " · "}${LAYERS[state.layer]} · ${labelPeriod()} · ${state.period === "ref" ? (u?.annees_reelles ? "moyenne " + esc(u.annees_reelles.replace(",", "-")) : "moyenne 2023-2025") : state.period}</div>
    ${types ? `<div style="margin:-4px 0 8px">${types}</div>` : ""}`;
  if (z) {
    const def = z.communes?.length ? `Communes : ${z.communes.map(esc).join(", ")}`
      : z.nuts ? `Unités NUTS : ${z.nuts.join(", ")}${z.approx ? " — <b>périmètre plus large que la destination</b>" : ""}`
      : z.nuts2021 ? `Géométrie NUTS 2021 : ${z.nuts2021.join(", ")}` : `Pays : ${esc(z.cntr)}`;
    head += `<div class="zone-def">${def}</div>`;
  }
  const v = u ? (k => valueFor(u, k)) : () => null;
  const nd = !u || v("N") == null && monthly(u, "N").every(x => x == null);
  if (nd) {
    el.innerHTML = head + `<p><span class="badge">n.d.</span> ${z ? zoneNdText(z) : "Aucune donnée mensuelle harmonisée pour cette unité (hors couverture Eurostat ; prévu en phase 3)."}</p>
      <div id="ctx"></div><h3>Sources</h3>${srcList(sourcesFor(geo))}`;
    el.querySelector(".close").onclick = closeFiche;
    if (z?.contexte) renderContext(z.contexte);
    return;
  }
  const ip = monthly(u, "IP");
  const fmt = (k, x) => x == null ? "n.d." : IND[k].fmt(x);
  const ranked = ip.map((x, i) => [x, i]).filter(d => d[0] != null).sort((a, b) => a[0] - b[0]);
  const calm = ranked.slice(0, 3).map(d => MOIS[d[1]]);
  const busy = ranked.slice(-3).reverse().map(d => MOIS[d[1]]);
  const conf = confFor(u);
  const ms = state.months || [state.month];
  const motifs = [...new Set(ms.map(m => data.motifs[at(u.motif, m - 1)]).filter(Boolean).join("; ").split("; ").filter(Boolean))];
  const niv = [...new Set(ms.map(m => at(u.niv, m - 1)))].join(", ");
  const ipBr = state.ipBreaks;
  const sous = z?.sous_estimation?.length ? z.sous_estimation : null;
  const alt = alternatives(geo);

  el.innerHTML = head + `
    <div class="kpis">
      <div class="kpi"><div class="v">${fmt("IP", v("IP"))}</div><div class="l">Indice de pression (0-100)</div></div>
      <div class="kpi"><div class="v">${fmt("N", v("N"))}</div><div class="l">Nuitées / mois</div></div>
      <div class="kpi"><div class="v">${fmt("I", v("I"))}</div><div class="l">Touristes pour 100 hab.</div></div>
      <div class="kpi"><div class="v">${fmt("D", v("D"))}</div><div class="l">Touristes par km²</div></div>
    </div>
    ${sous ? `<p class="under">⚠ Probablement sous-estimée : ${sous.map(esc).join(", ").replace("croisieres", "croisiéristes").replace("residences-secondaires", "résidences secondaires")} non comptés.</p>` : ""}
    <h3>Indice de pression sur 12 mois</h3>
    ${histogram(ip, ipBr)}
    <div class="months-list">
      <div><b>Mois les plus calmes</b><br>${calm.join(", ")}</div>
      <div><b>Mois les plus chargés</b><br>${busy.join(", ")}</div>
    </div>
    <h3>Alternatives plus calmes (${labelPeriod()})</h3>
    ${altHtml(alt)}
    <h3>Pics liés aux vacances scolaires</h3>
    <div id="cal">Chargement…</div>
    <h3>Composition des nuitées</h3>
    <div class="small">Hébergements officiels : ${fmt("N", v("N_off"))} · plateformes (après dédoublonnage ${Math.round((1 - meta.recouvrement_plateformes.defaut) * 100)} %) : ${v("N_plat") == null ? "n.d." : fmtCompact(v("N_plat"))}<br>
    Population : ${u.pop ? fmtNum(u.pop) : "n.d."} hab. · Surface : ${u.km2 ? fmtNum(u.km2) : "n.d."} km² <span title="${esc(u.surf_src || "")}">ⓘ</span></div>
    <h3>Fiabilité</h3>
    <div>Niveau de source : <span class="badge">${esc(niv)}</span> · Confiance : <span class="badge ${conf}">${conf}</span>
    ${motifs.length ? `<div class="small" style="margin-top:3px">${motifs.map(esc).join(" · ")}</div>` : ""}</div>
    <h3>Avertissements</h3>
    <ul class="warns">
      ${state.layer !== "zones" ? `<li>Biais de taille : ${u.km2 ? fmtNum(u.km2) + " km²" : "unité étendue"} — les sites saturés à l'intérieur sont dilués.</li>` : ""}
      <li>Non comptés : excursionnistes à la journée, croisiéristes, camping-cars hors camping, résidences secondaires, hébergement chez des proches.</li>
      ${u.I.some(x => x != null && x > 500) ? "<li>Intensité > 500 touristes / 100 hab. : valeur à vérifier.</li>" : ""}
    </ul>
    <h3>Sources</h3>${srcList(sourcesFor(geo))}
    <div style="margin-top:10px"><button class="btn" id="add-compare">${inCompare(state.layer, geo) ? "Déjà dans le comparateur" : "+ Ajouter au comparateur"}</button></div>`;
  el.querySelector(".close").onclick = closeFiche;
  $("#add-compare").onclick = () => { addCompare(state.layer, geo); renderFiche(); };
  el.querySelectorAll("[data-goto]").forEach(a => a.onclick = ev => { ev.preventDefault(); select(a.dataset.goto, true); });
  renderCalendar(geo);
}
function zoneNdText(z) {
  if (z.mode === "communes" && z.pays === "AT") return "Statistik Austria ne publie les nuitées par commune que dans STATcube (accès sur inscription), pas en données ouvertes. La géométrie est exacte ; l'unité NUTS 3 englobante donne le contexte ci-dessous, sans les excursionnistes qui font l'essentiel de la foule ici.";
  if (z.mode === "communes" && z.pays === "FR") return "L'INSEE ne publie pas de nuitées mensuelles par commune en données ouvertes. La géométrie est exacte ; l'unité NUTS 3 englobante donne le contexte ci-dessous, sans les excursionnistes qui font l'essentiel de la foule ici.";
  if (z.mode === "communes") return "Pas de nuitées mensuelles publiées pour ces communes. La géométrie est exacte ; l'unité NUTS 3 englobante donne le contexte ci-dessous.";
  if (z.pays === "UK") return "Royaume-Uni hors Eurostat depuis 2020 : données VisitScotland / VisitBritain à intégrer (phase 3).";
  if (z.pays === "FO") return "Îles Féroé hors Eurostat : données Hagstova à intégrer.";
  return "Aucune donnée disponible.";
}
async function renderContext(code) {
  const layer = code.length === 5 ? "nuts3" : "regions";
  const [d, g] = await Promise.all([loadData(layer, state.period), loadGeom(layer)]);
  const u = d.units[code], f = g.features.find(x => x.properties.geo === code);
  if (!u || !$("#ctx")) return;
  const ip = monthly(u, "IP"), br = state.ipBreaks;
  const ms = state.months || [state.month];
  const val = ms.map(m => ip[m - 1]).filter(x => x != null);
  const v = val.length ? val.reduce((a, b) => a + b) / val.length : null;
  $("#ctx").innerHTML = `<h3>Contexte : ${esc(f?.properties.nom || code)} (${code})</h3>
    <div class="small">Indice de pression ${labelPeriod()} : <b>${v == null ? "n.d." : v.toFixed(0)}</b>/100 (classe ${classOf(v, br) + 1}/7, échelle ${layer === "nuts3" ? "NUTS 3" : "NUTS 2"})</div>${histogram(ip, br)}`;
}
function altHtml(alt) {
  if (!alt.list.length) return `<div class="small muted">${alt.reason ? "Aucune : " + esc(alt.reason) + "." : "Aucune unité comparable nettement plus calme à proximité."}</div>`;
  return `${alt.far ? `<div class="small muted">Rien de comparable dans le même pays ou un pays voisin ; plus loin :</div>` : ""}
    <ul class="alts">${alt.list.map(x => `<li><a href="#" data-goto="${esc(x.g.properties.geo)}">${esc(x.g.properties.nom)}</a>
      <span class="small muted">${esc(x.g.properties.pays)} · ${fmtNum(Math.round(x.d / 10) * 10)} km</span>
      <span class="dot" style="background:${COLORS[classOf(x.v, state.ipBreaks)]}"></span> ${x.v.toFixed(0)}</li>`).join("")}</ul>`;
}
function srcList(list) {
  return `<ul class="srcs">${list.map(s => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.code)}</a> — ${esc(s.titre)} (extrait le ${esc(s.date_extraction)})</li>`).join("")}</ul>`;
}
async function renderCalendar(geo) {
  const cal = await loadCalendar(state.layer);
  const box = $("#cal");
  if (!box || state.selected !== geo) return;
  const c = cal[geo];
  if (!c || !c.K_quinzaine) {
    box.innerHTML = `<div class="small muted">Indice non calculé : les marchés émetteurs couverts par OpenHolidays ne représentent que ${c ? Math.round(c.couverture * 100) : "?"} % des nuitées (pays non couverts : Norvège, Suède, Danemark, Finlande, Islande, Royaume-Uni, Grèce…).</div>`;
    return;
  }
  const W = 320, H = 70, pad = { l: 4, r: 4, t: 4, b: 14 }, bw = (W - pad.l - pad.r) / 24;
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Part des marchés émetteurs en vacances par quinzaine">`;
  c.K_quinzaine.forEach((k, q) => {
    const h = (H - pad.t - pad.b) * k / 100, x = pad.l + q * bw;
    s += `<rect x="${x + 0.5}" y="${H - pad.b - h}" width="${bw - 1.5}" height="${Math.max(h, 0.5)}" rx="1.5" fill="${CAL_COLOR}" opacity="${0.35 + 0.65 * k / 100}"><title>${quinz(q)} : ${k.toFixed(0)} % de la clientèle en vacances scolaires</title></rect>`;
    if (q % 2 === 0) s += `<text x="${x + bw}" y="${H - 3}" font-size="9" text-anchor="middle" fill="#85847e">${MOIS_C[q / 2]}</text>`;
  });
  s += "</svg>";
  const peaks = (c.pics || []).map(p => `<li><b>${quinz(p.quinzaine)}</b> (${p.K.toFixed(0)} %) : ${p.marches.map(m =>
    `${esc(m.vacances.length ? m.vacances[0] : m.pays)} <span class="muted">(${m.contribution.toFixed(0)} pts)</span>`).join(", ")}</li>`).join("");
  box.innerHTML = `${s}<div class="small muted">Part de la clientèle (pondérée par marché émetteur) en vacances scolaires · couverture ${Math.round(c.couverture * 100)} % des nuitées · part domestique ${Math.round(c.part_domestique * 100)} %</div>
    <ul class="warns">${peaks}</ul>`;
}
function closeFiche() {
  const f = feat(state.selected);
  if (f) map.setFeatureState({ source: "units", id: f.id }, { sel: false });
  state.selected = null;
  map.setFilter("zones-sel", ["==", ["get", "geo"], ""]);
  $("#fiche").classList.add("hidden");
}

function histogram(vals, br) {
  const W = 320, H = 110, pad = { l: 24, r: 4, t: 6, b: 18 };
  const bw = (W - pad.l - pad.r) / 12;
  const y = v => pad.t + (H - pad.t - pad.b) * (1 - v / 100);
  const sel = state.months || [state.month];
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Indice de pression par mois">`;
  for (const t of [0, 50, 100]) s += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(t)}" y2="${y(t)}" stroke="#e4e2dc" stroke-width="1"/><text x="${pad.l - 4}" y="${y(t) + 3}" font-size="9" fill="#85847e" text-anchor="end">${t}</text>`;
  vals.forEach((v, i) => {
    const x = pad.l + i * bw + 1;
    const on = sel.includes(i + 1);
    if (v != null) {
      const top = y(v), base = y(0);
      s += `<path d="M${x},${base} V${top + 3} q0,-3 3,-3 H${x + bw - 5} q3,0 3,3 V${base} Z" fill="${COLORS[classOf(v, br)]}" stroke="${on ? "#1f1f1d" : "none"}" stroke-width="${on ? 1.5 : 0}"><title>${MOIS[i]} : ${v.toFixed(0)}/100</title></path>`;
    }
    s += `<text x="${x + (bw - 2) / 2}" y="${H - 5}" font-size="9.5" text-anchor="middle" fill="${on ? "#1f1f1d" : "#85847e"}" font-weight="${on ? 700 : 400}">${MOIS_C[i]}</text>`;
  });
  return s + "</svg>";
}

// ---------- comparateur (toutes couches) ----------
const cmpKey = c => `${c.layer}:${c.geo}`;
function inCompare(layer, geo) { return state.compare.some(c => c.layer === layer && c.geo === geo); }
function addCompare(layer, geo) {
  if (!inCompare(layer, geo) && state.compare.length < 4) state.compare.push({ layer, geo });
  renderCompare();
}
async function renderCompare() {
  const el = $("#compare");
  if (!state.compare.length && !state.compareOpen) { el.classList.add("hidden"); return; }
  el.classList.remove("hidden");
  await Promise.all(state.compare.map(c => Promise.all([loadData(c.layer, state.period), loadGeom(c.layer)])));
  const W = 640, H = 150, pad = { l: 26, r: 130, t: 8, b: 18 };
  const x = i => pad.l + i * (W - pad.l - pad.r) / 11;
  const y = v => pad.t + (H - pad.t - pad.b) * (1 - v / 100);
  const name = c => geoms[c.layer]?.features.find(f => f.properties.geo === c.geo)?.properties.nom || c.geo;
  const unit = c => cache[`${c.layer}_${state.period}`]?.units[c.geo];
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Comparaison de l'indice sur 12 mois">`;
  for (const t of [0, 50, 100]) svg += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(t)}" y2="${y(t)}" stroke="#e4e2dc"/><text x="${pad.l - 4}" y="${y(t) + 3}" font-size="9" fill="#85847e" text-anchor="end">${t}</text>`;
  MOIS_C.forEach((m, i) => svg += `<text x="${x(i)}" y="${H - 4}" font-size="9.5" text-anchor="middle" fill="${(state.months || [state.month]).includes(i + 1) ? "#1f1f1d" : "#85847e"}">${m}</text>`);
  const labels = [];
  state.compare.forEach((c, k) => {
    const u = unit(c);
    if (!u) return;
    const ip = monthly(u, "IP"), nom = name(c);
    const pts = ip.map((v, i) => v == null ? null : [x(i), y(v)]);
    const d = pts.map((p, i) => p ? `${i && pts[i - 1] ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}` : "").join("");
    svg += `<path d="${d}" fill="none" stroke="${SERIES[k]}" stroke-width="2"/>`;
    pts.forEach((p, i) => p && (svg += `<circle cx="${p[0]}" cy="${p[1]}" r="4" fill="${SERIES[k]}" stroke="#fcfcfb" stroke-width="2"><title>${esc(nom)} — ${MOIS[i]} : ${ip[i].toFixed(0)}/100</title></circle>`));
    if (pts[11]) labels.push({ y: pts[11][1], nom });
  });
  labels.sort((a, b) => a.y - b.y).forEach((l, i, arr) => { if (i && l.y - arr[i - 1].y < 11) l.y = arr[i - 1].y + 11; });
  labels.forEach(l => svg += `<text x="${W - pad.r + 8}" y="${l.y + 3}" font-size="10.5" fill="#1f1f1d">${esc(l.nom.length > 22 ? l.nom.slice(0, 21) + "…" : l.nom)}</text>`);
  svg += "</svg>";
  const fmt = (k, v) => v == null ? "n.d." : IND[k].fmt(v);
  const rows = state.compare.map((c, k) => {
    const u = unit(c);
    const v = kk => u ? valueFor(u, kk) : null;
    const conf = u ? confFor(u) : "n.d.";
    return `<tr><td><i class="sw" style="background:${SERIES[k]}"></i>${esc(name(c))}<div class="muted">${LAYERS[c.layer]}${u?.km2 ? " · " + fmtNum(u.km2) + " km²" : ""}</div></td>
      <td class="num"><b>${fmt("IP", v("IP"))}</b></td><td class="num">${fmt("I", v("I"))}</td><td class="num">${fmt("D", v("D"))}</td>
      <td class="num">${fmt("N", v("N"))}</td><td><span class="badge ${conf}">${conf}</span></td>
      <td><button class="link-btn" data-rm="${esc(cmpKey(c))}" aria-label="Retirer">×</button></td></tr>`;
  }).join("");
  el.innerHTML = `<div class="head"><h3>Comparateur — ${labelPeriod()} (${state.period === "ref" ? "réf." : state.period})</h3>
      <span><button class="link-btn" id="cmp-clear">Vider</button> <button class="link-btn" id="cmp-close">Fermer</button></span></div>
    <div class="row"><input id="cmp-search" type="search" list="cmp-list" placeholder="Ajouter un lieu, toutes couches (ex. Senja, Valais, Béarn)…" ${state.compare.length >= 4 ? "disabled" : ""}><datalist id="cmp-list"></datalist></div>
    ${state.compare.length ? `<table class="cmp"><thead><tr><th></th><th>Indice</th><th>Tour./100 hab.</th><th>Tour./km²</th><th>Nuitées/mois</th><th>Confiance</th><th></th></tr></thead><tbody>${rows}</tbody></table>${svg}
    <div class="small muted">Indice et classes calculés sur un panel commun (régions, NUTS 3, zones) : les lieux sont comparables entre couches. Une grande unité dilue ses points chauds : comparez des échelles proches quand c'est possible.</div>` : `<div class="small muted">Ajoutez 2 à 4 lieux depuis une fiche ou avec la recherche ci-dessus.</div>`}`;
  $("#cmp-clear").onclick = () => { state.compare = []; renderCompare(); if (state.selected) renderFiche(); };
  $("#cmp-close").onclick = () => { state.compare = []; state.compareOpen = false; renderCompare(); if (state.selected) renderFiche(); };
  el.querySelectorAll("[data-rm]").forEach(b => b.onclick = () => { state.compare = state.compare.filter(c => cmpKey(c) !== b.dataset.rm); renderCompare(); });
  fillCompareSearch();
}
let cmpIndex = null;
async function fillCompareSearch() {
  if (!cmpIndex) {
    const gs = await Promise.all(POOL.map(loadGeom));
    cmpIndex = [];
    gs.forEach((g, i) => g.features.forEach(f => cmpIndex.push({ layer: POOL[i], geo: f.properties.geo, nom: f.properties.nom })));
  }
  const dl = $("#cmp-list");
  if (dl) dl.innerHTML = cmpIndex.map(e => `<option value="${esc(e.nom)} — ${LAYERS[e.layer]} [${esc(e.layer)}:${esc(e.geo)}]"></option>`).join("");
  const inp = $("#cmp-search");
  if (inp) inp.onchange = e => {
    const m = e.target.value.match(/\[([a-z0-9]+):([^\]]+)\]\s*$/);
    let hit = m ? { layer: m[1], geo: m[2] } : null;
    if (!hit) {
      const q = e.target.value.trim().toLowerCase();
      hit = cmpIndex.find(x => x.layer === "zones" && x.nom.toLowerCase().includes(q)) || cmpIndex.find(x => x.nom.toLowerCase().includes(q));
    }
    if (hit) addCompare(hit.layer, hit.geo);
  };
}

// ---------- recherche ----------
function fillSearch() {
  $("#search-list").innerHTML = geoms[state.layer].features
    .map(f => `<option value="${esc(f.properties.nom)} (${esc(f.properties.geo)})"></option>`).join("");
}
function onSearch(e) {
  const m = e.target.value.match(/\(([A-Za-z0-9-]+)\)\s*$/);
  let geo = m && m[1];
  if (!geo) {
    const q = e.target.value.trim().toLowerCase();
    if (!q) return;
    geo = geoms[state.layer].features.find(f => f.properties.nom.toLowerCase().includes(q))?.properties.geo;
  }
  if (geo) select(geo, true);
}

// ---------- contrôles ----------
function setMonth(m) {
  state.month = m;
  $("#month").value = m;
  $("#month-label").textContent = MOIS[m - 1];
  if (state.months) setSeason("m");
  refresh();
}
function setSeason(sel) {
  state.months = sel === "m" ? null : sel.split(",").map(Number);
  document.querySelectorAll("#seasons .chip").forEach(b => b.classList.toggle("on", b.dataset.sel === sel));
  $("#month-label").style.opacity = state.months ? 0.35 : 1;
}
function wireControls() {
  $("#month").addEventListener("input", e => setMonth(+e.target.value));
  $("#play").onclick = () => {
    const b = $("#play");
    if (playTimer) { clearInterval(playTimer); playTimer = null; b.textContent = "▶"; b.classList.remove("on"); return; }
    b.textContent = "❚❚"; b.classList.add("on");
    playTimer = setInterval(() => setMonth(state.month % 12 + 1), 900);
  };
  document.querySelectorAll("#seasons .chip").forEach(b => b.onclick = () => { setSeason(b.dataset.sel); refresh(); });
  $("#layer").onchange = e => { closeFiche(); setLayer(e.target.value); };
  $("#open-compare").onclick = () => { state.compareOpen = true; renderCompare(); };
  $("#indicator").onchange = e => { state.indicator = e.target.value; refresh(); };
  $("#period").onchange = async e => { state.period = e.target.value; await loadData(state.layer, state.period); refresh(); };
  $("#calm").onchange = e => { state.calm = +e.target.value; refresh(); };
  $("#search").addEventListener("change", onSearch);
  const ws = [["I", "#w-I"], ["D", "#w-D"], ["S", "#w-S"]];
  const sync = () => ws.forEach(([k, s]) => { $(s).value = state.w[k]; $(s).nextElementSibling.textContent = state.w[k].toFixed(2).replace(".", ","); });
  ws.forEach(([k, s]) => $(s).addEventListener("input", e => { state.w[k] = +e.target.value; sync(); refresh(); }));
  $("#w-reset").onclick = () => { state.w = { ...DEFAULT_W }; sync(); refresh(); };
  sync();
  document.addEventListener("keydown", e => {
    if (e.target.matches("input[type=search], select")) return;
    if (e.key === "ArrowRight") setMonth(state.month % 12 + 1);
    if (e.key === "ArrowLeft") setMonth((state.month + 10) % 12 + 1);
    if (e.key === "Escape") closeFiche();
  });
}

// ---------- démarrage ----------
async function main() {
  [meta, zonesMeta] = await Promise.all([getJSON("data/meta.json"), getJSON("data/zones_meta.json")]);
  Object.assign(DEFAULT_W, { I: meta.poids.intensite, D: meta.poids.densite, S: meta.poids.saisonnalite });
  state.w = { ...DEFAULT_W };
  const params = new URLSearchParams(location.search);
  if (params.get("couche") && LAYERS[params.get("couche")]) { state.layer = params.get("couche"); $("#layer").value = state.layer; }
  if (params.get("mois")) { state.month = +params.get("mois"); $("#month").value = state.month; $("#month-label").textContent = MOIS[state.month - 1]; }
  $("#build").textContent = "Données : " + meta.build.slice(0, 10);
  map = new maplibregl.Map({
    container: "map", style: "https://tiles.openfreemap.org/styles/positron",
    center: [12, 54], zoom: 3.2, minZoom: 1.5, maxZoom: 11,
    attributionControl: { customAttribution: "Données : Eurostat, SSB, OpenHolidays · Limites : © EuroGeographics (GISCO)" },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
  wireControls();
  map.on("load", async () => {
    map.addImage("hatch", hatchImage());
    await setLayer(state.layer);
    if (params.get("sel")) select(params.get("sel"), true);
    window.__ready = true;
  });
}
main().catch(err => { document.body.insertAdjacentHTML("beforeend", `<p style="position:absolute;top:50%;left:40%;z-index:9">Erreur : ${esc(err.message)}</p>`); console.error(err); });
window.__state = state;
