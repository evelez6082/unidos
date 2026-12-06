#!/usr/bin/env python3
"""Genera el catálogo territorial estático del portal a partir de geoecu.

Fuente: geoecu_dpa_baja.gpkg (CONALI, CC BY), release datos-v0.3.0 de f-slg/geoecu.
Parroquias urbanas (opcional): geoecu_dpa_baja.gpkg de la release datos-v0.1.0. CONALI no
publica sus límites, así que la DPA vigente las funde en la cabecera cantonal (código xx50).
Se toman de la 0.1.0, recortadas a la cabecera vigente; las que quedaron fuera (ya son
rurales, p. ej. Jambelí o Juan Montalvo) se omiten.
Uso: python3 tools/build_territorio.py ruta/dpa_baja_v0.3.0.gpkg portal/data [ruta/dpa_baja_v0.1.0.gpkg]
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

# La 0.1.0 viene sin tildes
TILDES = dict(w.split("=") for w in """CALAZACON=CALAZACÓN MARIN=MARÍN ANDRES=ANDRÉS ANIBAL=ANÍBAL BAHIA=BAHÍA
CARAQUEZ=CARÁQUEZ BARTOLOME=BARTOLOMÉ CESAR=CÉSAR CARRION=CARRIÓN CARCELEN=CARCELÉN HISTORICO=HISTÓRICO
COLON=COLÓN COMITE=COMITÉ MORAN=MORÁN ANGEL=ÁNGEL BATAN=BATÁN GUAYACAN=GUAYACÁN PARAISO=PARAÍSO
SEBASTIAN=SEBASTIÁN ENRIQUEZ=ENRÍQUEZ RAMIREZ=RAMÍREZ DAVALOS=DÁVALOS GONZALEZ=GONZÁLEZ SUAREZ=SUÁREZ
GUAMANI=GUAMANÍ CAPAC=CÁPAC ITCHIMBIA=ITCHIMBÍA JORDAN=JORDÁN JOSE=JOSÉ MARIA=MARÍA JUMON=JUMÓN
SATELITE=SATÉLITE CONCEPCION=CONCEPCIÓN MANA=MANÁ PENINSULA=PENÍNSULA UNION=UNIÓN LEONIDAS=LEÓNIDAS
GUTIERREZ=GUTIÉRREZ MACARA=MACARÁ MACHANGARA=MACHÁNGARA NICOLAS=NICOLÁS DIAZ=DÍAZ LEON=LEÓN
PICOAZA=PICOAZÁ PILLARO=PÍLLARO PUENGASI=PUENGASÍ JELI=JELÍ RIO=RÍO SAMBORONDON=SAMBORONDÓN
CRISTOBAL=CRISTÓBAL SANGOLQUI=SANGOLQUÍ SIMON=SIMÓN BOLIVAR=BOLÍVAR TULCAN=TULCÁN YARUQUIES=YARUQUÍES
BOMBOLI=BOMBOLÍ CARIGAN=CARIGÁN JAMBELI=JAMBELÍ""".split())
NOMBRES = {"130106": "Andrés de Vera"}  # nombre oficial; la 0.1.0 dice "Andres Vera"
def tilde(t): return " ".join(TILDES.get(w.strip("()"), w.strip("()")).join(w.split(w.strip("()"))) if w.strip("()") else w for w in t.split(" "))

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

def urbanas(src, cab):
    """Parroquias urbanas de la 0.1.0 (código xx01-xx49) recortadas a su cabecera vigente."""
    out = []
    for code, name, k, blob in sqlite3.connect(src).execute(
            "select dpa_parroq, parroquia, dpa_canton, geom from parroquias "
            "where cast(substr(dpa_parroq, 5, 2) as int) < 50 order by dpa_parroq"):
        if k + "50" not in cab:
            continue
        g = geom(blob).buffer(0)
        dentro = g.intersection(cab[k + "50"])
        if not g.area or dentro.area / g.area < 0.1:
            print("omitida (ya no es urbana):", code, name)
            continue
        out.append((code, NOMBRES.get(code) or tc(tilde(name)), k, dentro))
    return out

def main(src, dst, src_urb=None):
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
    parr, gparr, cab = [], [], {}
    for code, name, k, blob in c.execute(
            "select dpa_parroq, parroquia, dpa_canton, geom from parroquias where tipo not like '%estudio%' order by dpa_parroq"):
        g = geom(blob)
        parr.append({"c": code, "n": tc(name), "k": k})
        gparr.append({"c": code, "k": k, "r": rings(g, 0.003, 3)})
        if code.endswith("50"):
            cab[code] = g.buffer(0)
    if src_urb:
        urb = urbanas(src_urb, cab)
        con = {code[:4] for code, _, _, _ in urb}
        for p in parr:  # la cabecera sigue como opción que abarca todas sus urbanas
            if p["c"].endswith("50") and p["k"] in con:
                p["l"] = p["n"] + " (toda la cabecera)"
        parr += [{"c": code, "n": n, "k": k, "u": 1} for code, n, k, _ in urb]
        # orden en el selector: cabecera, urbanas, rurales
        parr.sort(key=lambda p: (p["k"], not p["c"].endswith("50"), not p.get("u"), p["c"]))
        # las urbanas van primero: el GPS toma el primer polígono que contiene el punto
        gparr = [{"c": code, "k": k, "r": rings(g, 0.0015, 4)} for code, _, k, g in urb] + gparr
        print("urbanas:", len(urb), "en", len(con), "cantones")
    dump = lambda f, o: open(os.path.join(dst, f), "w", encoding="utf-8").write(
        json.dumps(o, ensure_ascii=False, separators=(",", ":")))
    dump("territorio.json", {"fuente": "CONALI · geoecu (CC BY); parroquias urbanas: geoecu datos-v0.1.0", "provincias": prov,
                             "cantones": cant, "parroquias": parr})
    dump("geo-cantones.json", gcant)
    dump("geo-parroquias.json", gparr)
    for f in ("territorio.json", "geo-cantones.json", "geo-parroquias.json"):
        print(f, os.path.getsize(os.path.join(dst, f)))

main(*sys.argv[1:4])
