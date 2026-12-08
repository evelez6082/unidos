#!/usr/bin/env python3
"""Genera portal/data/cabeceras.json: nombre y ubicación de la ciudad cabecera de cada cantón,
para rotular el mapa del portal.

Fuente de la ubicación: OpenStreetMap (ODbL), nodos place=city|town|village de Ecuador.
Se obtienen una vez con Overpass y se guardan en un archivo:
  curl -s --data-urlencode 'data=[out:json][timeout:180];area["ISO3166-1"="EC"][admin_level=2]->.a;node(area.a)[place~"^(city|town|village)$"][name];out qt;' \
       https://overpass-api.de/api/interpreter -o places.json
Para cada cantón se busca, dentro del polígono de su parroquia cabecera (código xx50), el lugar cuyo
nombre coincide con el de la cabecera o el cantón; luego, el lugar con ese nombre en todo el cantón
(con un margen de ~3 km para pueblos en la costa que el contorno simplificado deja fuera); si no, el
más importante dentro de la cabecera (city > town > village). Si no hay ninguno, queda sin rótulo.
Uso: python3 tools/build_cabeceras.py places.json portal/data
"""
import json, os, sys, unicodedata

RANGO = {"city": 3, "town": 2, "village": 1}
CORTO = {"Santo Domingo de los Tsáchilas": "Santo Domingo", "Puerto Francisco de Orellana": "Coca"}
# Cantones donde OSM no trae un nodo útil para la cabecera: nombre fijo, posición en el centro de la parroquia cabecera
FIJO = {"0307": "Suscal", "0505": "Salcedo", "1413": "Sevilla Don Bosco", "1907": "Zumbi", "2104": "Shushufindi",
        "2105": "La Bonita", "2403": "Salinas"}
CAPITAL = {"1701"}  # Quito viene en OSM con capital=yes

def norm(t):
    t = unicodedata.normalize("NFD", t or "").encode("ascii", "ignore").decode().lower()
    return " ".join(w for w in t.replace("(", " ").replace(")", " ").split() if w not in ("de", "del", "la", "las", "los", "el", "san", "santa"))

def dentro(x, y, r):
    n, j = False, len(r) - 1
    for i in range(len(r)):
        (xi, yi), (xj, yj) = r[i], r[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi: n = not n
        j = i
    return n

def cerca(x, y, rings, m=0.03):
    return any(dentro(x, y, r) for r in rings) or any(abs(x - a) < m and abs(y - b) < m for r in rings for a, b in r)

def main(places, dst):
    pl = [e for e in json.load(open(places, encoding="utf-8"))["elements"] if e.get("lat") is not None]
    T = json.load(open(os.path.join(dst, "territorio.json"), encoding="utf-8"))
    G = {g["c"]: g["r"] for g in json.load(open(os.path.join(dst, "geo-parroquias.json"), encoding="utf-8"))}
    parr = {p["c"]: p["n"] for p in T["parroquias"]}
    K = {g["c"]: g["r"] for g in json.load(open(os.path.join(dst, "geo-cantones.json"), encoding="utf-8"))}
    out, faltan = [], []
    for c in T["cantones"]:
        cab = c["c"] + "50"; rings = G.get(cab, [])
        if c["c"] in FIJO:
            r = max(rings, key=len) if rings else None
            lat, lng = (sum(q[1] for q in r) / len(r), sum(q[0] for q in r) / len(r)) if r else (c["lat"], c["lng"])
            out.append({"c": c["c"], "n": FIJO[c["c"]], "lat": round(lat, 4), "lng": round(lng, 4)}); continue
        cand = [e for e in pl if any(dentro(e["lon"], e["lat"], r) for r in rings)]
        nombres = {norm(parr.get(cab, "")), norm(c["n"])}
        mismo = [e for e in pl if norm(e["tags"].get("name")) in nombres and cerca(e["lon"], e["lat"], K.get(c["c"], []))]
        if not any(norm(e["tags"].get("name")) in nombres for e in cand) and mismo: cand = mismo
        def puntaje(e):
            t = e["tags"]; nm = norm(t.get("name"))
            coincide = nm in nombres or any(nm and (nm in x or x in nm) for x in nombres if x)
            return (coincide, RANGO.get(t.get("place"), 0), int(t.get("population", "0").split()[0].replace(".", "").replace(",", "") or 0) if t.get("population", "0").split()[0].replace(".", "").replace(",", "").isdigit() else 0)
        if not cand: faltan.append(c["n"]); continue
        e = max(cand, key=puntaje)
        o = {"c": c["c"], "n": CORTO.get(e["tags"]["name"], e["tags"]["name"]), "lat": round(e["lat"], 4), "lng": round(e["lon"], 4)}
        if e["tags"].get("capital") in ("2", "4") or c["c"] in CAPITAL: o["p"] = 1
        out.append(o)
    json.dump(out, open(os.path.join(dst, "cabeceras.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(len(out), "cabeceras;", "sin rótulo:", ", ".join(faltan) or "ninguno")

main(*sys.argv[1:3])
