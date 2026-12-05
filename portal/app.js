(function () {
"use strict";
var $ = function (i) { return document.getElementById(i); };
var REPORT = "593996491082";
var S = { pts: [], avisos: [], T: null, me: null, sel: { p: "", k: "", r: "" }, loaded: null };
var LS = window.localStorage;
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
  el.innerHTML = '<option value="">' + first + "</option>" + items.map(function (i) { return '<option value="' + i.c + '">' + esc(i.n) + "</option>"; }).join("");
}
function syncSelects() {
  var T = S.T, s = S.sel;
  fillSel($("sp"), T.provincias, "Todas"); $("sp").value = s.p;
  $("sc").disabled = !s.p; fillSel($("sc"), s.p ? T.cantones.filter(function (c) { return c.p === s.p; }) : [], "Todos"); $("sc").value = s.k;
  $("sr").disabled = !s.k; fillSel($("sr"), s.k ? T.parroquias.filter(function (r) { return r.k === s.k; }) : [], "Todas"); $("sr").value = s.r;
}
function canton(c) { return S.T && S.T.cantones.filter(function (x) { return x.c === c; })[0]; }

/* ubicación del dispositivo: solo tras tocar el botón; no sale del teléfono */
function geolocate() {
  var b = $("geo");
  if (!navigator.geolocation) { note("Este teléfono no permite ubicación. Elija su cantón abajo."); return; }
  b.disabled = true; b.textContent = "Buscando ubicación…";
  navigator.geolocation.getCurrentPosition(function (pos) {
    b.disabled = false; b.textContent = "Ver los más cercanos";
    var lat = pos.coords.latitude, lng = pos.coords.longitude;
    S.me = { lat: lat, lng: lng };
    Promise.all([get("data/geo-cantones.json"), get("data/geo-parroquias.json").catch(function () { return null; })]).then(function (g) {
      var k = findIn(g[0], lat, lng), r = g[1] && findIn(g[1], lat, lng), c = k ? canton(k.c) : nearestCanton(lat, lng);
      if (c) S.sel = { p: c.p, k: c.c, r: r && r.k === c.c ? r.c : "" };
      done(c ? "" : "Su ubicación está fuera de Ecuador o del mapa cargado. Se ordena por distancia.");
    }).catch(function () {
      var c = nearestCanton(lat, lng);
      if (c) S.sel = { p: c.p, k: c.c, r: "" };
      done("");
    });
  }, function () {
    b.disabled = false; b.textContent = "Ver los más cercanos";
    note("No se pudo obtener su ubicación. Elija provincia y cantón abajo; el listado sigue completo.");
  }, { enableHighAccuracy: false, timeout: 12000, maximumAge: 300000 });
}
function done(msg) { ls("loc", { me: S.me, sel: S.sel }); syncSelects(); render(); if (msg) note(msg); }
function note(t) { var e = $("loc"); e.hidden = false; e.textContent = t; }
function locLine() {
  var e = $("loc"), k = canton(S.sel.k), txt = "";
  if (S.me) txt = "Ordenado por distancia a su ubicación" + (k ? " · " + k.n : "") + ". ";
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
var chipSel = "";
function render() {
  var q = norm($("q").value.trim()), onlyV = $("ov").checked, rad = +$("rd").value;
  var hasLoc = !!(S.me || S.sel.k);
  var list = S.pts.filter(function (p) {
    p._e = estado(p);
    if (onlyV && p._e !== "v") return false;
    if (q && haystack(p).indexOf(q) < 0) return false;
    if (S.sel.p && p.provincia !== S.sel.p) return false;
    if (chipSel && p.canton !== chipSel) return false;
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
    (S.pts.length ? "Pruebe otro cantón, amplíe el radio o quite filtros. " : "Estamos verificando los primeros por teléfono. ") + "Si conoce un centro de acopio, use el botón Reportar por WhatsApp más abajo.</div>";
  $("list").innerHTML = html;
  locLine();
}
function waNum(t) { var n = String(t).replace(/\D/g, ""); return n.indexOf("593") === 0 ? n : "593" + n.replace(/^0/, ""); }
function card(p) {
  var e = p._e, c = canton(p.canton), phones = p.telefonos || [], d = p._d, ds = "";
  if (d) ds = d.same ? "En su cantón" : d.exact ? fmtKm(d.km) + " km" : "≈ " + fmtKm(d.km) + " km (entre cantones)";
  function dd(k, v) { return v ? "<dt>" + k + "</dt><dd>" + esc(v) + "</dd>" : ""; }
  function ls_(t, a, cls) { return a && a.length ? '<div class="need"><b>' + t + '</b><span class="' + (cls || "") + '">' + a.map(esc).join(", ") + "</span></div>" : ""; }
  var tel = phones.map(function (t) { return '<a class="btn" href="tel:' + esc(t.replace(/[^\d+]/g, "")) + '">Llamar ' + esc(t) + "</a>"; }).join("");
  var wa = phones[0] ? '<a class="btn" href="https://wa.me/' + waNum(phones[0]) + '" rel="noopener">WhatsApp</a>' : "";
  var q = p.lat != null && p.lng != null ? p.lat + "," + p.lng : [p.direccion, c && c.n, "Ecuador"].join(", ");
  var how = '<a class="btn" href="https://www.google.com/maps/search/?api=1&amp;query=' + encodeURIComponent(q) + '" rel="noopener">Cómo llegar</a>';
  var pr = p.parroquia && S.T.parroquias.filter(function (r) { return r.c === p.parroquia; })[0];
  return '<article class="card"><span class="tag ' + e + '">' + (e === "v" ? "Verificado" : "Por confirmar") + "</span>" + (ds ? '<span class="dist">' + esc(ds) + "</span>" : "") +
    "<h3>" + esc(p.nombre) + "</h3>" +
    '<p class="meta">' + esc([p.tipo, p.organizacion].filter(Boolean).join(" · ")) + " · " + esc((c ? c.n : "") + (pr ? ", " + pr.n : "") + (p.sector ? " · " + p.sector : "")) + "</p>" +
    (e === "c" ? "<p><b>Llame antes de ir.</b></p>" : "") +
    "<dl>" + dd("Dirección", p.direccion) + dd("Referencia", p.referencia) + dd("Horario", p.horario) + "</dl>" +
    ls_("Necesita con urgencia", p.urgente, "u") + ls_("Recibe", p.recibe) + ls_("Ya tiene suficiente", p.saturado) +
    '<div class="acts">' + tel + wa + how + "</div>" +
    '<p class="src">Fuente: ' + esc(p.fuente || "") + (p.verificado_en && p.estado === "verificado" ? " · Confirmado " + esc(fechaHora(p.verificado_en)) : "") + "</p></article>";
}

/* chips de cantón: se generan de los datos */
function chips() {
  var seen = {}, ks = [], box = $("chips");
  S.pts.forEach(function (p) { if (!seen[p.canton]) { seen[p.canton] = 1; ks.push(p.canton); } });
  if (ks.length < 2) { box.hidden = true; return; }
  box.hidden = false;
  var names = ks.map(function (k) { return { c: k, n: (canton(k) || { n: k }).n }; }).sort(function (a, b) { return a.n.localeCompare(b.n, "es"); });
  box.innerHTML = [{ c: "", n: "Todos" }].concat(names).map(function (x) { return '<button type="button" class="chip" data-c="' + x.c + '" aria-pressed="' + (x.c === chipSel) + '">' + esc(x.n) + "</button>"; }).join("");
}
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
  var u = location.href.split("#")[0], t = "Acopio Manabí: dónde donar, verificado por teléfono.";
  if (navigator.share) navigator.share({ title: "Acopio Manabí", text: t, url: u }).catch(function () {});
  else location.href = "https://wa.me/?text=" + encodeURIComponent(t + " " + u);
};

$("geo").onclick = geolocate;
$("q").oninput = render; $("ov").onchange = render; $("rd").onchange = render;
$("sp").onchange = function () { S.sel = { p: this.value, k: "", r: "" }; S.me = null; ls("loc", this.value ? { sel: S.sel } : null); syncSelects(); render(); };
$("sc").onchange = function () { S.sel.k = this.value; S.sel.r = ""; S.me = null; ls("loc", { sel: S.sel }); syncSelects(); render(); };
$("sr").onchange = function () { S.sel.r = this.value; ls("loc", { sel: S.sel, me: S.me }); render(); };

function stale(ts) {
  var e = $("stale"); e.style.display = "block";
  e.textContent = "Sin conexión. Se muestra la copia del " + (ts ? fechaHora(ts) : "último acceso") + ". Puede estar desactualizada: llame antes de ir.";
}
var t = get("data/publicado.json?t=" + Math.floor(Date.now() / 6e4)).then(function (d) {
  S.pts = d.puntos || []; S.avisos = d.avisos || []; ls("copia", d);
}).catch(function () {
  var d = ls("copia"); if (!d) throw 0;
  S.pts = d.puntos || []; S.avisos = d.avisos || []; stale(d.actualizado);
});
var g = get("data/territorio.json").then(function (T) { S.T = T; }).catch(function () { S.T = { provincias: [], cantones: [], parroquias: [] }; });
Promise.all([t, g]).then(function () {
  var saved = ls("loc");
  if (saved && saved.sel) { S.sel = saved.sel; if (saved.me) S.me = saved.me; }
  syncSelects(); avisos(); chips(); render();
}).catch(function () { $("list").innerHTML = '<div class="empty"><b>No se pudo cargar el listado.</b><br>Revise su conexión e intente de nuevo.</div>'; });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(function () {});
})();
