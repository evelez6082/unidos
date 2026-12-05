#!/usr/bin/env python3
"""Genera el catálogo territorial estático del portal a partir de geoecu.

Fuente: geoecu_dpa_baja.gpkg (CONALI, CC BY), release datos-v0.3.0 de f-slg/geoecu.
Uso: python3 tools/build_territorio.py ruta/geoecu_dpa_baja.gpkg portal/data
Requiere: shapely
Salidas:
  territorio.json     provincias, cantones (con centroide) y parroquias. Carga inicial.
  geo-cantones.json   polígonos simplificados de cantón. Solo se pide al tocar "Ver los más cercanos".
  geo-parroquias.json ídem para parroquias.
"""
import json, sqlite3, struct, sys, os
from shapely import wkb
from shapely.geometry import mapping

MIN = {"de", "del", "la", "las", "los", "el", "y", "en"}
def tc(t):
    w = t.lower().split(" ")
    return " ".join(x if (i and x in MIN) else x[:1].upper() + x[1:] if not x.startswith("(") else "(" + x[1:2].upper() + x[2:]
                    for i, x in enumerate(w))

def geom(blob):
    # Cabecera GeoPackage: magic(2) version(1) flags(1) srs(4) + envelope según flags
    flags = blob[3]
    env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(flags >> 1) & 7]
    return wkb.loads(blob[8 + env:])

def rings(g, tol, nd):
    out = []
    polys = g.simplify(tol, preserve_topology=True)
    polys = list(polys.geoms) if polys.geom_type == "MultiPolygon" else [polys]
    for p in polys:
        if p.is_empty or p.geom_type != "Polygon":
            continue
        out.append([[round(x, nd), round(y, nd)] for x, y in p.exterior.coords])
    return out

def main(src, dst):
    os.makedirs(dst, exist_ok=True)
    c = sqlite3.connect(src)
    prov = [{"c": r[0], "n": tc(r[1])} for r in
            c.execute("select dpa_provin, provincia from provincias where tipo not like '%estudio%' order by dpa_provin")]
    cant, gcant = [], []
    for code, name, p, blob in c.execute(
            "select dpa_canton, canton, dpa_provin, geom from cantones where tipo not like '%estudio%' order by dpa_canton"):
        g = geom(blob)
        cen = g.representative_point() if not g.contains(g.centroid) else g.centroid
        cant.append({"c": code, "n": tc(name), "p": p,
                     "lat": round(cen.y, 4), "lng": round(cen.x, 4)})
        gcant.append({"c": code, "r": rings(g, 0.004, 3)})
    parr, gparr = [], []
    for code, name, k, blob in c.execute(
            "select dpa_parroq, parroquia, dpa_canton, geom from parroquias where tipo not like '%estudio%' order by dpa_parroq"):
        parr.append({"c": code, "n": tc(name), "k": k})
        gparr.append({"c": code, "k": k, "r": rings(geom(blob), 0.003, 3)})
    dump = lambda f, o: open(os.path.join(dst, f), "w", encoding="utf-8").write(
        json.dumps(o, ensure_ascii=False, separators=(",", ":")))
    dump("territorio.json", {"fuente": "CONALI · geoecu (CC BY)", "provincias": prov,
                             "cantones": cant, "parroquias": parr})
    dump("geo-cantones.json", gcant)
    dump("geo-parroquias.json", gparr)
    for f in ("territorio.json", "geo-cantones.json", "geo-parroquias.json"):
        print(f, os.path.getsize(os.path.join(dst, f)))

main(sys.argv[1], sys.argv[2])
