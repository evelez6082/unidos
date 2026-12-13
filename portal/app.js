(function () {
"use strict";
var $ = function (i) { return document.getElementById(i); };
var REPORT = "593996491082";
var S = { view: "lista", cur: [], pts: [], avisos: [], fin: [], T: null, me: null, sel: { p: "", k: "", r: "" }, loaded: null };
var LS = window.localStorage;
/* Vista previa desde el panel: /?vista=<id> muestra solo esa ficha, tal como se verá (requiere sesión del panel) */
var VISTA = (location.search.match(/[?&]vista=([\w-]+)/) || [])[1];
function ls(k, v) { try { if (v === undefined) return JSON.parse(LS.getItem(k)); LS.setItem(k, JSON.stringify(v)); } catch (e) {} return null; }
function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
function norm(s) { return String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase(); }
function get(u) { return fetch(u).then(function (r) { if (!r.ok) throw 0; return r.json(); }); }

/* distancia (semiverseno) */
function hav(a, b, c, d) {
  var R = 6371, r = Math.PI / 180, dl = (c - a) * r, dn = (d - b) * r;
  var x = Math.sin(dl / 2) * Math.sin(dl / 2) + Math.cos(a * r) * Math.cos(c * r) * Math.sin(dn / 2) * Math.sin(dn / 2);
  return 2 * R * Math.asin(Math.sqrt(x));
}
function fmtKm(k) { return k < 10 ? k.toFixed(1).replace(".", ",") : String(Math.ceil(k)); }

/* punto en polígono */
function inRing(x, y, ring) {
  var ins = false;
  for (var i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    var xi = ring[i][0], yi = ring[i][1], xj = ring[j][0], yj = ring[j][1];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) ins = !ins;
  }
  return ins;
}
function findIn(list, lat, lng) {
  for (var i = 0; i < list.length; i++) for (var j = 0; j < list[i].r.length; j++) if (inRing(lng, lat, list[i].r[j])) return list[i];
  return null;
}
function nearestCanton(lat, lng) {
  var b = null, bd = 1e9;
  S.T.cantones.forEach(function (c) { var d = hav(lat, lng, c.lat, c.lng); if (d < bd) { bd = d; b = c; } });
  return bd <= 60 ? b : null;
}

/* verificación: pasadas 48 h vuelve a "por confirmar" */
function estado(p) {
  if (p.estado === "verificado" && p.verificado_en && (Date.now() - Date.parse(p.verificado_en)) / 36e5 <= 48) return "v";
  return "c";
}
function fechaHora(iso) {
  var d = new Date(iso); if (isNaN(d)) return "";
  return d.toLocaleString("es-EC", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

/* catálogo territorial */
function fillSel(el, items, first) {
  el.innerHTML = '<option value="">' + first + "</option>" + items.map(function (i) { return '<option value="' + i.c + '">' + esc(i.l || i.n) + "</option>"; }).join("");
}
function syncSelects() {
  var T = S.T, s = S.sel;
  fillSel($("sp"), T.provincias, "Todas"); $("sp").value = s.p;
  $("sc").disabled = !s.p; fillSel($("sc"), s.p ? T.cantones.filter(function (c) { return c.p === s.p; }) : [], "Todos"); $("sc").value = s.k;
  $("sr").disabled = !s.k; fillSel($("sr"), s.k ? T.parroquias.filter(function (r) { return r.k === s.k; }) : [], "Todas"); $("sr").value = s.r;
}
function canton(c) { return S.T && S.T.cantones.filter(function (x) { return x.c === c; })[0]; }

/* ubicación del dispositivo: solo tras tocar el botón; no sale del teléfono */
function geolocate(fin) {
  var b = $("geo"), bm = $("mme");
  function ocupado(on) {
    b.disabled = bm.disabled = on; b.firstElementChild.textContent = on ? "Buscando ubicación…" : "Ver los centros más cercanos";
    bm.lastChild.textContent = on ? "Buscando…" : "Encontrarme";
  }
  if (!navigator.geolocation) { note("Este teléfono no permite ubicación. Elija su cantón abajo."); return; }
  ocupado(true);
  navigator.geolocation.getCurrentPosition(function (pos) {
    ocupado(false);
    var lat = pos.coords.latitude, lng = pos.coords.longitude;
    S.me = { lat: lat, lng: lng };
    Promise.all([get("data/geo-cantones.json"), get("data/geo-parroquias.json").catch(function () { return null; })]).then(function (g) {
      var k = findIn(g[0], lat, lng), r = g[1] && findIn(g[1], lat, lng), c = k ? canton(k.c) : nearestCanton(lat, lng);
      if (c) S.sel = { p: c.p, k: c.c, r: r && r.k === c.c ? r.c : "" };
      done(c ? "" : "Su ubicación está fuera de Ecuador o del mapa cargado. Se ordena por distancia.", fin);
    }).catch(function () {
      var c = nearestCanton(lat, lng);
      if (c) S.sel = { p: c.p, k: c.c, r: "" };
      done("", fin);
    });
  }, function () {
    ocupado(false);
    if (fin) { $("mnote").textContent = "No se pudo obtener su ubicación. Revise que el navegador tenga permiso de ubicación."; return; }
    note("No se pudo obtener su ubicación. Elija provincia y cantón abajo; el listado sigue completo.");
  }, { enableHighAccuracy: false, timeout: 12000, maximumAge: 300000 });
}
function done(msg, fin) { ls("loc", { me: S.me, sel: S.sel }); syncSelects(); render(); if (fin) return fin(msg); if (msg) note(msg); else { var t = $("cnt"); if (t && t.scrollIntoView) t.scrollIntoView({ behavior: "smooth", block: "start" }); } }
function note(t) { var e = $("loc"); e.hidden = false; e.textContent = t; $("fil").open = true; $("manual").open = true; }
function locLine() {
  var e = $("loc"), k = canton(S.sel.k), txt = "";
  var pr = S.sel.r && S.T.parroquias.filter(function (r) { return r.c === S.sel.r; })[0], pv = S.sel.p && S.T.provincias.filter(function (r) { return r.c === S.sel.p; })[0];
  var donde = [pr && pr.n, k && k.n, pv && pv.n].filter(function (x, i, l) { return x && l.indexOf(x) === i; }).join(", ");
  if (S.me) txt = "Está en " + (donde || "una zona fuera del mapa") + ". Ordenado de más cerca a más lejos. ";
  else if (k) txt = "Ordenado desde " + k.n + ". ";
  if (txt) { e.hidden = false; e.innerHTML = esc(txt) + '<button type="button" id="chg">Cambiar ubicación</button>'; $("chg").onclick = reset; }
  else e.hidden = true;
}
function reset() { S.me = null; S.sel = { p: "", k: "", r: "" }; ls("loc", null); syncSelects(); render(); }

/* orden y filtro */
function dist(p) {
  if (S.me && p.lat != null && p.lng != null) return { km: hav(S.me.lat, S.me.lng, p.lat, p.lng), exact: true };
  var o = S.me || canton(S.sel.k), c = canton(p.canton);
  if (o && c) return { km: hav(o.lat, o.lng, c.lat, c.lng), exact: false, same: !S.me && c.c === S.sel.k };
  return null;
}
function haystack(p) {
  return norm([p.nombre, p.organizacion, p.sector, p.direccion, p.referencia, (canton(p.canton) || {}).n, (p.recibe || []).concat(p.urgente || []).join(" ")].join(" "));
}
function byName(a, b) { return a.nombre.localeCompare(b.nombre, "es"); }
var chipSel = "", needSel = "";
function render() {
  var q = norm($("q").value.trim()), onlyV = $("ov").checked, rad = +$("rd").value;
  var hasLoc = !!(S.me || S.sel.k);
  var list = S.pts.filter(function (p) {
    p._e = estado(p);
    if (onlyV && p._e !== "v") return false;
    if (q && haystack(p).indexOf(q) < 0) return false;
    if (S.sel.p && p.provincia !== S.sel.p) return false;
    if (chipSel && p.canton !== chipSel) return false;
    if (needSel && (p.urgente || []).indexOf(needSel) < 0) return false;
    return true;
  });
  list.forEach(function (p) { p._d = hasLoc ? dist(p) : null; });
  if (hasLoc && rad && !chipSel && !q) list = list.filter(function (p) { return !p._d || p._d.km <= rad || p.canton === S.sel.k; });
  var primary, noC = [];
  if (hasLoc) {
    primary = list.filter(function (p) { return !S.me || p.lat != null; });
    noC = S.me ? list.filter(function (p) { return p.lat == null; }) : [];
    primary.sort(function (a, b) {
      var ak = a.canton === S.sel.k ? 0 : 1, bk = b.canton === S.sel.k ? 0 : 1;
      if (!S.me && ak !== bk) return ak - bk;
      return (a._d ? a._d.km : 1e9) - (b._d ? b._d.km : 1e9) || byName(a, b);
    });
  } else {
    primary = list.slice().sort(function (a, b) {
      return (a._e === b._e ? 0 : a._e === "v" ? -1 : 1) || ((canton(a.canton) || { n: "" }).n).localeCompare((canton(b.canton) || { n: "" }).n, "es") || byName(a, b);
    });
  }
  var html = primary.map(card).join("");
  if (noC.length) {
    var g = {}; noC.sort(byName).forEach(function (p) { var n = (canton(p.canton) || {}).n || "Sin cantón"; (g[n] = g[n] || []).push(p); });
    html += '<h2 class="grp">Sin ubicación en mapa · por cantón</h2>';
    Object.keys(g).sort().forEach(function (n) { html += '<p class="meta"><b>' + esc(n) + "</b></p>" + g[n].map(card).join(""); });
  }
  var shown = list.length, ver = list.filter(function (p) { return p._e === "v"; }).length;
  $("cnt").textContent = shown ? shown + (shown === 1 ? " punto" : " puntos") + " · " + ver + (ver === 1 ? " verificado" : " verificados") : "";
  if (!shown) html = '<div class="empty"><b>' + (S.pts.length ? "No hay puntos con esos criterios." : "Aún no hay puntos publicados.") + "</b><br>" +
    (S.pts.length ? "Pruebe otro cantón, amplíe el radio o quite filtros. " : "Estamos verificando los primeros por teléfono. ") + "Si conoce un centro de acopio, use los botones Reportar por WhatsApp o Registrar centro de acopio más abajo.</div>";
  $("list").innerHTML = html;
  S.cur = list;
  setView(S.view, true);
  locLine();
}
function waNum(t) { var n = String(t).replace(/\D/g, ""); return n.indexOf("593") === 0 ? n : "593" + n.replace(/^0/, ""); }
/* Fechas puntuales: hoy en Ecuador (UTC-5), formato legible y si ya pasaron todas */
function hoyEC() { return new Date(Date.now() - 5 * 36e5).toISOString().slice(0, 10); }
function fDia(f) { return new Date(f + "T12:00:00-05:00").toLocaleDateString("es-EC", { weekday: "long", day: "numeric", month: "long", timeZone: "America/Guayaquil" }).replace(",", ""); }
function yLista(l) { return l.length > 1 ? l.slice(0, -1).join(", ") + " y " + l[l.length - 1] : l.join(""); }
function pasado(p) { return !!(p.fechas && p.fechas.length) && p.fechas[p.fechas.length - 1] < hoyEC(); }
function cuando(p) {
  if (!p.fechas || !p.fechas.length) return "";
  var h = hoyEC(), fut = p.fechas.filter(function (f) { return f >= h; }), hoy = fut[0] === h, otras = fut.filter(function (f) { return f !== h; });
  if (!fut.length) return "";
  if (hoy) return '<div class="fx hoy"><b>Hoy recibe donaciones.</b>' + (otras.length ? " También el " + yLista(otras.map(fDia)) + "." : " Solo por hoy.") + "</div>";
  return '<div class="fx"><b>Solo recibe el ' + yLista(fut.map(fDia)) + ".</b></div>";
}
function tags(t, l, cls, urg) {
  if (!l || !l.length) return "";
  return '<div class="its' + cls + '"><span class="itt">' + t + '</span><ul>' + l.map(function (x) {
    return '<li' + (urg && urg.indexOf(x) >= 0 ? ' class="u" title="Lo necesita con urgencia"' : "") + ">" + esc(x) + "</li>";
  }).join("") + "</ul></div>";
}
function card(p) {
  var e = p._e, c = canton(p.canton), phones = p.telefonos || [], d = p._d, ds = "";
  if (d) ds = d.same ? "En su cantón" : d.exact ? fmtKm(d.km) + " km" : "≈ " + fmtKm(d.km) + " km";
  var q = p.lat != null && p.lng != null ? p.lat + "," + p.lng : [p.direccion, c && c.n, "Ecuador"].join(", ");
  var pr = p.parroquia && S.T.parroquias.filter(function (r) { return r.c === p.parroquia; })[0];
  function ln(k, v) { return v ? '<div class="kv"><span>' + k + "</span>" + esc(v) + "</div>" : ""; }
  var ac = function (a) { return ' data-acc="' + a + '" data-pid="' + esc(p.id) + '"'; };  // para contar toques (anónimo)
  var tel = phones[0] ? '<a class="btn k" href="tel:' + esc(phones[0].replace(/[^\d+]/g, "")) + '"' + ac("llamar") + '>Llamar</a>' : "";
  var how = '<a class="btn p" href="https://www.google.com/maps/search/?api=1&amp;query=' + encodeURIComponent(q) + '" rel="noopener"' + ac("llegar") + '>Cómo llegar</a>';
  var wa = phones[0] ? '<a class="btn sm" href="https://wa.me/' + waNum(phones[0]) + '" rel="noopener"' + ac("wa") + '>WhatsApp</a>' : "";
  var more = phones.slice(1).map(function (t) { return '<a class="btn sm" href="tel:' + esc(t.replace(/[^\d+]/g, "")) + '"' + ac("llamar") + '>Llamar ' + esc(t) + "</a>"; }).join("");
  return '<article class="card"><div class="top2"><span class="tag ' + e + '">' + (e === "v" ? "Verificado" : "Por confirmar") + "</span>" + (ds ? '<span class="dist">' + esc(ds) + "</span>" : "") + "</div>" +
    "<h3>" + esc(p.nombre) + "</h3>" +
    (p.organizacion ? '<p class="org">' + esc(p.organizacion) + "</p>" : "") +
    (p.direccion ? '<p class="dir"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2a7 7 0 0 0-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z"/></svg><span class="vh">Dirección: </span>' + esc(p.direccion) + "</p>" : "") +
    '<p class="meta">' + esc([p.tipo, (c ? c.n : "") + (pr ? ", " + pr.n : "") + (p.sector ? " · " + p.sector : "")].filter(Boolean).join(" · ")) + "</p>" +
    (p.urgente && p.urgente.length ? '<div class="urg"><b>Necesita hoy:</b> ' + p.urgente.map(esc).join(", ") + "</div>" : "") +
    cuando(p) +
    (e === "c" ? '<p class="l1"><b>' + (phones.length ? "Llame antes de ir." : "Confirme antes de ir: no tiene teléfono registrado.") + "</b></p>" : "") +
    ((p.referencia || p.horario) ? '<div class="kvs">' + ln("Horario", p.horario) + ln("Referencia", p.referencia) + "</div>" : "") +
    '<div class="acts">' + how + tel + wa + more + "</div>" +
    tags("Recibe", p.recibe, "", p.urgente) + tags("Ya tiene suficiente", p.saturado, " no") +
    '<p class="src">Fuente: ' + esc(p.fuente || "") + (p.verificado_en && p.estado === "verificado" ? " · Confirmado " + esc(fechaHora(p.verificado_en)) : "") + "</p></article>";
}


/* ---------- vista de mapa: SVG propio, sin teselas ni servicios externos ---------- */
var M = { vb: [-81.2, -1.6, 6, 6.6], geo: null, base: "", sel: null, drag: 0, tried: false };
var EC = [-81.1, -5.1, -75.2, 1.5];
function setView(v, quiet) {
  S.view = v;
  $("tl").setAttribute("aria-selected", v === "lista"); $("tm").setAttribute("aria-selected", v === "mapa");
  $("list").hidden = v === "mapa"; $("mapw").hidden = v !== "mapa";
  if (v === "mapa") drawMap(quiet);
}
$("tl").onclick = function () { setView("lista"); };
$("tm").onclick = function () { setView("mapa"); };
function mapPts() { return S.cur.filter(function (p) { return p.lat != null && p.lng != null; }); }
function fit(lista, min) {
  var pts = (lista || mapPts()).map(function (p) { return [p.lng, p.lat]; });
  if (S.me && !lista) pts.push([S.me.lng, S.me.lat]);
  var b = pts.length ? [1e9, 1e9, -1e9, -1e9] : EC.slice();
  pts.forEach(function (q) { b[0] = Math.min(b[0], q[0]); b[1] = Math.min(b[1], q[1]); b[2] = Math.max(b[2], q[0]); b[3] = Math.max(b[3], q[1]); });
  var w = Math.max(b[2] - b[0], min || .35), hh = Math.max(b[3] - b[1], min || .35), cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2;
  var el = $("map"), ar = (el.clientWidth || 360) / (el.clientHeight || 400);
  w *= 1.25; hh *= 1.25;
  if (w / hh > ar) hh = w / ar; else w = hh * ar;
  M.vb = [cx - w / 2, -cy - hh / 2, w, hh];
}
function basePaths() {
  if (M.base || !M.geo) return;
  M.base = M.geo.map(function (c) {
    return '<path class="cn" data-c="' + c.c + '" d="' + c.r.map(function (r) { return "M" + r.map(function (q) { return q[0] + " " + (-q[1]); }).join("L") + "Z"; }).join("") + '"/>';
  }).join("");
}
function drawMap(quiet) {
  var el = $("map");
  if (!M.geo && !M.tried) {
    M.tried = true;
    get("data/geo-cantones.json").then(function (g) { M.geo = g; drawMap(); }).catch(function () { M.tried = false; M.geo = null; M.fail = true; drawMap(); });
    $("mnote").textContent = "Cargando mapa…";
  }
  if (!M.cab && !M.ctried) {  // nombres de las cabeceras cantonales, para orientarse
    M.ctried = true;
    get("data/cabeceras.json").then(function (c) { M.cab = c; if (S.view === "mapa") place(); }).catch(function () { M.ctried = false; });
  }
  basePaths();
  var pts = mapPts(), n = S.cur.length - pts.length;
  el.innerHTML = '<g id="mb">' + M.base + '</g><g id="tz" aria-hidden="true"></g><g id="lb" aria-hidden="true"></g><g id="mk">' + pts.map(function (p) {
    var e = p._e === "v" ? "v" : "c", nm = p.nombre + ". " + (e === "v" ? "Verificado" : "Por confirmar");
    return '<g class="mk ' + e + (p.id === M.sel ? " sel" : "") + '" data-id="' + esc(p.id) + '" tabindex="0" role="button" aria-label="' + esc(nm) + '"><circle class="hit" fill="transparent"/><path class="pin"/><circle class="pi"/>' + (e === "v" ? '<path class="pg"/>' : '<circle class="pd"/>') + "</g>";
  }).join("") + '</g><g id="cl"></g><g id="mu"></g>';
  var kc = S.sel.k; if (kc) { var pe = el.querySelector('.cn[data-c="' + kc + '"]'); if (pe) pe.classList.add("on"); }
  if (!quiet || !M.fitted) { fit(); M.fitted = true; }
  place();
  $("mnote").textContent = M.fail ? "No se pudo cargar el contorno del país; se muestran solo los puntos." : (pts.length ? pts.length + " en el mapa" : "No hay puntos con ubicación para mostrar") + (n > 0 ? " · " + n + " sin ubicación (véalos en la vista Lista)" : "");
  if (M.sel) showSel(M.sel);
}
function place() {
  var el = $("map"), v = M.vb; el.setAttribute("viewBox", v.join(" "));
  var u = v[2] / (el.clientWidth || 360), pxs = {}; S.cur.forEach(function (p) { pxs[p.id] = p; });
  el.querySelectorAll(".mk").forEach(function (g) {
    var p = pxs[g.getAttribute("data-id")]; if (!p) return;
    // Pin de ubicación de ~25×33 px: la punta queda sobre las coordenadas del centro, sea cual sea el zoom
    var x = p.lng, y = -p.lat, k = 1.05 * u, ht = g.querySelector(".hit"), cy = y - 19 * k, f = function (n) { return +n.toFixed(6); };
    ht.setAttribute("cx", f(x)); ht.setAttribute("cy", f(y - 12 * k)); ht.setAttribute("r", f(19 * k));
    g.querySelector(".pin").setAttribute("d", "M" + f(x) + " " + f(y) + "C" + f(x) + " " + f(y) + " " + f(x - 10 * k) + " " + f(y - 11.5 * k) + " " + f(x - 10 * k) + " " + f(cy) +
      "A" + f(10 * k) + " " + f(10 * k) + " 0 0 1 " + f(x + 10 * k) + " " + f(cy) + "C" + f(x + 10 * k) + " " + f(y - 11.5 * k) + " " + f(x) + " " + f(y) + " " + f(x) + " " + f(y) + "Z");
    var pi = g.querySelector(".pi"); pi.setAttribute("cx", f(x)); pi.setAttribute("cy", f(cy)); pi.setAttribute("r", f(5.2 * k));
    var pg = g.querySelector(".pg"), pd = g.querySelector(".pd");
    if (pg) pg.setAttribute("d", "M" + f(x - 2.6 * k) + " " + f(cy + .2 * k) + "L" + f(x - .6 * k) + " " + f(cy + 2.3 * k) + "L" + f(x + 2.8 * k) + " " + f(cy - 1.9 * k));
    if (pd) { pd.setAttribute("cx", f(x)); pd.setAttribute("cy", f(cy)); pd.setAttribute("r", f(2 * k)); }
  });
  grupos(el, v, u);
  var calles = teselas(el, v, u);
  if (calles) $("lb").innerHTML = ""; else labels(el, v, u);  // con calles, los nombres ya vienen en el fondo
  var mu = $("mu"); if (S.me && mu) { var x = S.me.lng, y = -S.me.lat;
    mu.innerHTML = '<circle class="halo" cx="' + x + '" cy="' + y + '" r="' + 17 * u + '"/><circle class="you" cx="' + x + '" cy="' + y + '" r="' + 7 * u + '"/>'; }
}
/* Calles: al acercarse (vista de menos de ~0,6°) se ponen debajo las teselas de OpenStreetMap. Cerca de la línea
   equinoccial la proyección de las teselas coincide casi exacto con la del dibujo (lng, -lat), así que cada tesela
   se coloca con sus bordes reales. Si no hay señal, queda el contorno de los cantones como antes. */
function teselas(el, v, u) {
  var tz = $("tz"), at = $("mattr"); if (!tz) return false;
  if (v[2] > .6) { tz.innerHTML = ""; M.tz = {}; at.hidden = true; return false; }
  at.hidden = false;
  var z = Math.min(19, Math.max(0, Math.round(Math.log(360 / (256 * u)) / Math.LN2))), n = Math.pow(2, z);
  var tx = function (lng) { return Math.floor((lng + 180) / 360 * n); };
  var ty = function (lat) { var r = lat * Math.PI / 180; return Math.floor((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2 * n); };
  var lt = function (y) { return Math.atan(Math.sinh(Math.PI * (1 - 2 * y / n))) * 180 / Math.PI; };
  var x0 = tx(v[0]), x1 = tx(v[0] + v[2]), y0 = ty(-v[1]), y1 = ty(-(v[1] + v[3])), want = {}, o = .5 * u, f = function (q) { return +q.toFixed(7); };
  M.tz = M.tz || {};
  for (var x = x0; x <= x1; x++) for (var y = y0; y <= y1; y++) {
    var k = z + "/" + x + "/" + y; want[k] = 1; if (M.tz[k] && M.tz[k].parentNode === tz) continue;
    var im = document.createElementNS("http://www.w3.org/2000/svg", "image"), a = lt(y), b = lt(y + 1);
    im.setAttribute("href", "https://tile.openstreetmap.org/" + k + ".png");
    im.setAttribute("x", f(x / n * 360 - 180 - o)); im.setAttribute("y", f(-a - o));
    im.setAttribute("width", f(360 / n + 2 * o)); im.setAttribute("height", f(a - b + 2 * o)); im.setAttribute("preserveAspectRatio", "none");
    tz.appendChild(im); M.tz[k] = im;
  }
  Object.keys(M.tz).forEach(function (k) { if (!want[k]) { var e = M.tz[k]; if (e.parentNode) e.parentNode.removeChild(e); delete M.tz[k]; } });
  return true;
}
/* Grupos: pines a menos de ~34 px en pantalla se juntan en un círculo con el número; al tocarlo se acerca */
function grupos(el, v, u) {
  var cl = $("cl"); if (!cl) return;
  var R = 34, ms = [], h = "", f = function (n) { return +n.toFixed(6); };
  el.querySelectorAll(".mk").forEach(function (g) {
    var id = g.getAttribute("data-id"), p = S.cur.filter(function (x) { return x.id === id; })[0]; g.classList.remove("hid");
    if (p && id !== M.sel) ms.push({ g: g, p: p, x: (p.lng - v[0]) / u, y: (-p.lat - v[1]) / u });
  });
  ms.forEach(function (m) {
    if (m.k) return;
    var gr = ms.filter(function (o) { return !o.k && Math.hypot(o.x - m.x, o.y - m.y) < R; });
    if (gr.length < 2) return;
    gr.forEach(function (o) { o.k = 1; o.g.classList.add("hid"); });
    var lng = gr.reduce(function (s, o) { return s + o.p.lng; }, 0) / gr.length, lat = gr.reduce(function (s, o) { return s + o.p.lat; }, 0) / gr.length;
    var nv = gr.filter(function (o) { return o.p._e === "v"; }).length, cls = nv === gr.length ? "v" : nv ? "m" : "c";
    h += '<g class="cl ' + cls + '" tabindex="0" role="button" data-ids="' + esc(gr.map(function (o) { return o.p.id; }).join(",")) + '" aria-label="' + gr.length + ' centros juntos. Toque para acercar">' +
      '<circle class="ch" cx="' + f(lng) + '" cy="' + f(-lat) + '" r="' + f(22 * u) + '"/><circle class="cc" cx="' + f(lng) + '" cy="' + f(-lat) + '" r="' + f((gr.length > 9 ? 17 : 15) * u) + '"/>' +
      '<text x="' + f(lng) + '" y="' + f(-lat + 4.6 * u) + '" font-size="' + f(13 * u) + '" text-anchor="middle">' + gr.length + "</text></g>";
  });
  cl.innerHTML = h;
}
function cerca(msg) {
  if (!S.me) return;
  var l = S.cur.filter(function (p) { return p.lat != null && p.lng != null; }).map(function (p) { p._e = estado(p); p._d = dist(p); return p; })
    .sort(function (a, b) { return a._d.km - b._d.km; }).slice(0, 5);
  M.sel = null; fit(l.slice(0, 3).concat([{ lat: S.me.lat, lng: S.me.lng }]), .05); place();
  var el = $("map"); if (el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "center" });
  $("mdet").innerHTML = (msg ? '<p class="meta">' + esc(msg) + "</p>" : "") + (l.length ? '<p class="mgr">Los ' + (l.length > 1 ? l.length + " más cercanos" : "más cercano") + " a usted</p>" + l.map(card).join("") : '<p class="mgr">No hay centros con ubicación en el mapa.</p>');
}
function abrirGrupo(ids) {
  // Al tocar un grupo: se muestran sus fichas debajo del mapa y el mapa se acerca con moderación (sin calles, un
  // acercamiento extremo deja la vista vacía). Si ya no conviene acercar más, solo se muestran las fichas.
  var l = S.cur.filter(function (p) { return ids.indexOf(p.id) >= 0; }); if (!l.length) return;
  var MIN = .07, la = l.map(function (p) { return p.lat; }), ln = l.map(function (p) { return p.lng; });
  var sep = Math.max(Math.max.apply(0, la) - Math.min.apply(0, la), Math.max.apply(0, ln) - Math.min.apply(0, ln));
  M.sel = null; $("map").querySelectorAll(".mk.sel").forEach(function (g) { g.classList.remove("sel"); });
  if (sep > .0015 && M.vb[2] > MIN * 1.3) { fit(l, MIN); place(); }
  $("mdet").innerHTML = '<p class="mgr">' + l.length + " centros en esta zona</p>" + l.sort(byName).map(function (p) { p._e = estado(p); p._d = S.me || S.sel.k ? dist(p) : null; return card(p); }).join("");
}
/* Rótulos de ciudades: tamaño fijo en pantalla; primero las capitales de provincia, y se omite el que se encima con otro */
function labels(el, v, u) {
  var lb = $("lb"); if (!lb || !M.cab) return;
  var W = el.clientWidth || 360, H = el.clientHeight || 400, box = [], h = "", con = {};
  S.pts.forEach(function (p) { con[p.canton] = 1; });
  // prioridad: San Vicente (foco del portal), capitales de provincia, cantones con centros de acopio, el resto
  var pr = function (c) { return c.c === "1322" ? 4 : c.p ? 3 : con[c.c] ? 2 : 1; };
  M.cab.slice().sort(function (a, b) { return pr(b) - pr(a); }).forEach(function (c) {
    var px = (c.lng - v[0]) / u, py = (-c.lat - v[1]) / u; if (px < 0 || py < 0 || px > W || py > H) return;
    var tw = c.n.length * (c.p ? 7.2 : 6.4), izq = px + 10 + tw > W;  // cerca del borde derecho: el nombre va a la izquierda del punto
    var b = izq ? [px - 10 - tw, py - 9, px + 4, py + 6] : [px - 4, py - 9, px + 10 + tw, py + 6];
    if (box.some(function (o) { return b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]; })) return;
    box.push(b);
    var f = function (n) { return +n.toFixed(6); };
    h += '<circle class="cd" cx="' + f(c.lng) + '" cy="' + f(-c.lat) + '" r="' + f(2.6 * u) + '"/><text class="ct' + (c.p ? " cp" : "") + '"' + (izq ? ' text-anchor="end"' : "") + ' x="' + f(c.lng + (izq ? -6 : 6) * u) + '" y="' + f(-c.lat + 4 * u) + '" font-size="' + f((c.p ? 12.5 : 11.5) * u) + '" stroke-width="' + f(3 * u) + '">' + esc(c.n) + "</text>";
  });
  lb.innerHTML = h;
}
function zoom(f, px, py) {
  var el = $("map"), v = M.vb, rw = el.clientWidth || 360, rh = el.clientHeight || 400;
  var fx = px == null ? .5 : px / rw, fy = py == null ? .5 : py / rh;
  var nw = Math.min(Math.max(v[2] * f, .02), 12), nh = nw * v[3] / v[2];
  M.vb = [v[0] + (v[2] - nw) * fx, v[1] + (v[3] - nh) * fy, nw, nh]; place();
}
function showSel(id) {
  var p = S.pts.filter(function (x) { return x.id === id; })[0]; M.sel = id; place();  // el seleccionado sale de su grupo
  $("map").querySelectorAll(".mk").forEach(function (g) {
    var on = g.getAttribute("data-id") === id; g.classList.toggle("sel", on);
    if (on && g.parentNode.lastChild !== g) g.parentNode.appendChild(g);  // el seleccionado queda por encima de los demás
  });
  if (!p) { $("mdet").innerHTML = ""; return; }
  p._e = estado(p); p._d = S.me || S.sel.k ? dist(p) : null; $("mdet").innerHTML = card(p);
}
(function () {
  var el = $("map"), pts = {}, last = 0, start = null, ht = null;
  function rect() { return el.getBoundingClientRect(); }
  // Como un mapa incrustado de Google: con un dedo se desplaza la página; el mapa se mueve con dos dedos (o con el ratón)
  function hint(t) { var h = $("mhint"); h.textContent = t; h.classList.add("on"); clearTimeout(ht); ht = setTimeout(function () { h.classList.remove("on"); }, 1400); }
  var mac = /Mac|iPhone|iPad/.test(navigator.platform || "");
  el.addEventListener("touchmove", function (e) { if (e.touches.length > 1 && e.cancelable) e.preventDefault(); }, { passive: false });
  el.addEventListener("pointerdown", function (e) { el.setPointerCapture(e.pointerId); pts[e.pointerId] = { x: e.clientX, y: e.clientY }; M.drag = 0; start = { x: e.clientX, y: e.clientY }; last = 0; });
  el.addEventListener("pointermove", function (e) {
    var p = pts[e.pointerId]; if (!p) return;
    var ids = Object.keys(pts), r = rect(), u = M.vb[2] / r.width;
    if (ids.length === 2) {
      var o = pts[ids[0] == e.pointerId ? ids[1] : ids[0]], d0 = Math.hypot(p.x - o.x, p.y - o.y), d1 = Math.hypot(e.clientX - o.x, e.clientY - o.y);
      pts[e.pointerId] = { x: e.clientX, y: e.clientY };
      M.vb = [M.vb[0] - (e.clientX - p.x) / 2 * u, M.vb[1] - (e.clientY - p.y) / 2 * u, M.vb[2], M.vb[3]];  // el punto medio de los dos dedos arrastra el mapa
      if (d0 > 0 && d1 > 0) zoom(d0 / d1, (e.clientX + o.x) / 2 - r.left, (e.clientY + o.y) / 2 - r.top); M.drag = 9; return;
    }
    var dx = e.clientX - p.x, dy = e.clientY - p.y; pts[e.pointerId] = { x: e.clientX, y: e.clientY };
    if (start && Math.hypot(e.clientX - start.x, e.clientY - start.y) > 6) M.drag = 9;
    if (e.pointerType === "touch") { if (M.drag && ids.length === 1) hint("Use dos dedos para mover el mapa"); return; }
    if (M.drag) { M.vb = [M.vb[0] - dx * u, M.vb[1] - dy * u, M.vb[2], M.vb[3]]; place(); }
  });
  function up(e) { delete pts[e.pointerId]; }
  el.addEventListener("pointerup", function (e) {
    up(e); if (M.drag) return;
    var t = document.elementFromPoint(e.clientX, e.clientY), c = t && t.closest && t.closest(".cl"), g = t && t.closest && t.closest(".mk");
    if (c) abrirGrupo(c.getAttribute("data-ids").split(",")); else if (g) showSel(g.getAttribute("data-id"));
  });
  el.addEventListener("pointercancel", up);
  el.addEventListener("wheel", function (e) {
    if (!e.ctrlKey && !e.metaKey) { hint(mac ? "Para acercar: ⌘ + rueda, o pellizque el trackpad" : "Para acercar: Ctrl + rueda"); return; }  // la rueda sola desplaza la página
    e.preventDefault(); var r = rect(); zoom(e.deltaY > 0 ? 1.25 : .8, e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  el.addEventListener("keydown", function (e) {
    if ((e.key === "Enter" || e.key === " ") && e.target.classList && e.target.classList.contains("mk")) { e.preventDefault(); showSel(e.target.getAttribute("data-id")); }
    if ((e.key === "Enter" || e.key === " ") && e.target.classList && e.target.classList.contains("cl")) { e.preventDefault(); abrirGrupo(e.target.getAttribute("data-ids").split(",")); }
  });
  $("mz+").onclick = function () { zoom(.6); }; $("mz-").onclick = function () { zoom(1.6); };
  $("mfit").onclick = function () { fit(); place(); };
  $("mme").onclick = function () { geolocate(cerca); };
  window.addEventListener("resize", function () { if (S.view === "mapa") place(); });
})();

/* chips de cantón: se generan de los datos */
function chips() {
  var seen = {}, ks = [], box = $("chips");
  S.pts.forEach(function (p) { if (!seen[p.canton]) { seen[p.canton] = 1; ks.push(p.canton); } });
  if (ks.length < 2) { box.hidden = true; return; }
  box.hidden = false;
  var names = ks.map(function (k) { return { c: k, n: (canton(k) || { n: k }).n }; }).sort(function (a, b) { return a.n.localeCompare(b.n, "es"); });
  box.innerHTML = [{ c: "", n: "Todos" }].concat(names).map(function (x) { return '<button type="button" class="chip" data-c="' + x.c + '" aria-pressed="' + (x.c === chipSel) + '">' + esc(x.n) + "</button>"; }).join("");
}
function needs() {
  var cnt = {}, box = $("needc");
  S.pts.forEach(function (p) { (p.urgente || []).forEach(function (t) { cnt[t] = (cnt[t] || 0) + 1; }); });
  var ks = Object.keys(cnt).sort(function (a, b) { return cnt[b] - cnt[a] || a.localeCompare(b, "es"); }).slice(0, 8);
  $("nd").hidden = !ks.length;
  box.innerHTML = ks.map(function (k) { return '<button type="button" class="chip" data-n="' + esc(k) + '" aria-pressed="' + (k === needSel) + '">' + esc(k) + " (" + cnt[k] + ")</button>"; }).join("");
}
$("needc").onclick = function (ev) { var b = ev.target.closest(".chip"); if (!b) return; var k = b.getAttribute("data-n"); needSel = needSel === k ? "" : k; needs(); render(); };
$("chips").onclick = function (ev) { var b = ev.target.closest(".chip"); if (!b) return; chipSel = b.getAttribute("data-c"); chips(); render(); };

function avisos() {
  var now = Date.now(), a = (S.avisos || []).filter(function (x) { return !x.caduca_en || Date.parse(x.caduca_en) > now; });
  $("avisos").hidden = !a.length;
  $("avl").innerHTML = a.map(function (x) { return "<li>" + esc(x.texto) + "</li>"; }).join("");
}
$("rep").onclick = function () {
  var t = "Punto de acopio a reportar\nNombre: \nCantón: \nDirección: \nTeléfono: \nQué recibe: \nHorario: \n(Puede adjuntar la foto del volante)";
  location.href = "https://wa.me/" + REPORT + "?text=" + encodeURIComponent(t);
};
$("shr").onclick = function () {
  var u = location.href.split("#")[0], t = "Unidos por San Vicente: dónde donar, centros de acopio verificados por teléfono.";
  if (navigator.share) navigator.share({ title: "Unidos por San Vicente", text: t, url: u }).catch(function () {});
  else location.href = "https://wa.me/?text=" + encodeURIComponent(t + " " + u);
};

$("geo").onclick = function () { geolocate(); };
$("q").oninput = render; $("ov").onchange = render; $("rd").onchange = render;
$("sp").onchange = function () { S.sel = { p: this.value, k: "", r: "" }; S.me = null; ls("loc", this.value ? { sel: S.sel } : null); syncSelects(); render(); };
$("sc").onchange = function () { S.sel.k = this.value; S.sel.r = ""; S.me = null; ls("loc", { sel: S.sel }); syncSelects(); render(); };
$("sr").onchange = function () { S.sel.r = this.value; ls("loc", { sel: S.sel, me: S.me }); render(); };

function stale(ts) {
  var e = $("stale"); e.style.display = "block";
  e.textContent = "Sin conexión. Se muestra la copia del " + (ts ? fechaHora(ts) : "último acceso") + ". Puede estar desactualizada: llame antes de ir.";
}
var t = VISTA ? get("/api/puntos/" + VISTA).then(function (p) { S.pts = [p]; S.avisos = []; vista(p); }) : get("data/publicado.json?t=" + Math.floor(Date.now() / 6e4)).then(function (d) {
  S.pts = (d.puntos || []).filter(function (p) { return !pasado(p); }); S.avisos = d.avisos || []; S.fin = d.finalizados || []; ls("copia", d);
}).catch(function () {
  var d = ls("copia"); if (!d) throw 0;
  S.pts = (d.puntos || []).filter(function (p) { return !pasado(p); }); S.avisos = d.avisos || []; S.fin = d.finalizados || []; stale(d.actualizado);
});
var g = get("data/territorio.json").then(function (T) { S.T = T; }).catch(function () { S.T = { provincias: [], cantones: [], parroquias: [] }; });
Promise.all([t, g]).then(function () {
  var saved = VISTA ? null : ls("loc");
  if (saved && saved.sel) { S.sel = saved.sel; if (saved.me) S.me = saved.me; }
  syncSelects(); if (S.sel.k) $("fil").open = true; avisos(); chips(); needs(); render(); gracias();
}).catch(function () { $("list").innerHTML = VISTA ? '<div class="empty"><b>No se pudo cargar la vista previa.</b><br>Vuelva a ingresar al panel e intente de nuevo.</div>' : '<div class="empty"><b>No se pudo cargar el listado.</b><br>Revise su conexión e intente de nuevo.</div>'; });
/* Centros que terminaron su labor: salen del listado y quedan aquí en agradecimiento */
function gracias() {
  var l = S.fin || [], e = $("gracias"); if (!e || VISTA) return;
  e.hidden = !l.length; if (!l.length) return;
  var md = function (f) { return f ? new Date(f + "T12:00:00-05:00").toLocaleDateString("es-EC", { day: "numeric", month: "long", timeZone: "America/Guayaquil" }) : ""; };
  $("gn").textContent = l.length;
  $("gl").innerHTML = l.map(function (p) {
    var c = canton(p.canton), per = p.desde && p.hasta ? "Del " + md(p.desde) + " al " + md(p.hasta) : p.hasta ? "Hasta el " + md(p.hasta) : "";
    return "<li><b>" + esc(p.nombre) + "</b>" + (p.organizacion && p.organizacion !== p.nombre ? '<span class="go">' + esc(p.organizacion) + "</span>" : "") +
      '<span class="gm">' + esc([c && c.n, per].filter(Boolean).join(" · ")) + "</span></li>";
  }).join("");
}
function vista(p) {
  document.body.classList.add("vista");
  var n = { borrador: "Borrador: todavía NO aparece en el portal. Así se verá cuando se publique.", por_confirmar: "Publicado como «Por confirmar». Así lo ve la gente en el portal.", verificado: "Publicado. Así lo ve la gente en el portal.", cerrado: "Cerrado: NO aparece en el portal.", finalizado: "Finalizó: ya NO aparece en el listado; su nombre está en «Gracias»." }[p.estado] || "";
  if (pasado(p)) { n = "Sus fechas ya pasaron: NO aparece en el portal."; S.pts = [p]; }
  var b = document.createElement("div"); b.id = "vbar"; b.innerHTML = "<b>Vista previa</b> · " + esc(n);
  var m = document.querySelector("main"); m.insertBefore(b, m.firstChild);
}
if (VISTA) {} else if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(function () {});
/* Contador anónimo: el teléfono recuerda si ya se contó hoy; al servidor solo llegan dos marcas sí/no */
(function () {
  if (VISTA) return;
  var hoy = new Date(Date.now() - 5 * 36e5).toISOString().slice(0, 10), nuevo = !ls("visto"), dia = ls("vdia") !== hoy;
  ls("visto", 1); ls("vdia", hoy);
  try { fetch("/api/visita", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dia: dia, nuevo: nuevo }) }).catch(function () {}); } catch (e) {}
  // Toques en Cómo llegar / Llamar / WhatsApp: solo qué botón y de qué centro; keepalive para que llegue aunque se abra otra app
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-acc]"); if (!a) return;
    try { fetch("/api/clic", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ acc: a.getAttribute("data-acc"), id: a.getAttribute("data-pid") }) }).catch(function () {}); } catch (x) {}
  });
})();
})();

/* Carrusel de la portada: fotos decorativas, cambia cada 5 s; se pausa con la pestaña oculta o con el botón */
(function(){
 var c=document.querySelector(".hero-s"),b=document.getElementById("hp");if(!c)return;
 var im=[].slice.call(c.querySelectorAll("img")),i=0,t=null,quieto=matchMedia("(prefers-reduced-motion:reduce)").matches,man=quieto;
 function carga(k){var m=im[k];if(m&&m.dataset.src){m.src=m.dataset.src;delete m.dataset.src}}
 function ir(){var n=(i+1)%im.length;carga(n);var m=im[n];
  var go=function(){im[i].classList.remove("on");m.classList.add("on");i=n};
  if(m.complete&&m.naturalWidth)go();else{m.onload=go}}
 function play(){stop();if(!man&&!document.hidden)t=setInterval(ir,5000)}
 function stop(){clearInterval(t);t=null}
 function ui(){if(b){b.textContent=man?"▶":"❚❚";b.setAttribute("aria-label",man?"Reanudar fotos":"Pausar fotos")}}
 if(b)b.onclick=function(){man=!man;ui();play()};
 document.addEventListener("visibilitychange",play);
 ui();
 if(im.length>1)setTimeout(function(){carga(1);play()},2500);else if(b)b.hidden=true;
})();
