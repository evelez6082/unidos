#!/usr/bin/env python3
"""Dónde donar en Manabí · API y panel de administración (Python + MongoDB).

Uso:
  python3 admin/server.py crear-usuario CORREO "Nombre" operador|administrador
  python3 admin/server.py                      # sirve la API y el panel en :8080

Cada escritura aprobada regenera portal/data/publicado.json (RA-02).
Variables: MONGO_URL, MONGO_DB, PORTAL_DIR, ACOPIO_PORT, ACOPIO_HTTPS=1 (cookie Secure), ACOPIO_URL (enlace público).
La clave de la API de IA y los datos de Meta (WhatsApp) se guardan desde el panel (Configuración); las variables
ANTHROPIC_API_KEY, WA_VERIFY_TOKEN y WA_APP_SECRET siguen valiendo como respaldo.
"""
import base64, hashlib, hmac, json, math, os, re, secrets, struct, sys, time, uuid
import threading, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import ia
PORTAL = os.environ.get("PORTAL_DIR", os.path.join(ROOT, "..", "portal"))
HTTPS = os.environ.get("ACOPIO_HTTPS") == "1"
ESTADOS = ("borrador", "por_confirmar", "verificado", "cerrado", "finalizado")  # finalizado: terminó su labor; sale del listado y queda en «Gracias»
MEDIOS = ("llamada", "visita", "documento oficial")
OBLIG = ("nombre", "tipo", "provincia", "canton", "direccion", "recibe", "fuente")  # teléfono opcional: sin él no se muestra «Llamar»
TIPOS = ("Acopio público", "Acopio privado", "Albergue", "Cocina comunitaria", "Punto móvil")

def now(): return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

_DB = None
def db():
    global _DB
    if _DB is None:
        url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
        if url == "mongomock":  # solo pruebas
            import mongomock; _DB = mongomock.MongoClient()["acopio"]
        else:
            import pymongo; _DB = pymongo.MongoClient(url, serverSelectionTimeoutMS=8000)[os.environ.get("MONGO_DB", "acopio")]
    return _DB

def init():
    d = db()
    d.usuarios.create_index("correo", unique=True)
    d.sesiones.create_index("expira_en", expireAfterSeconds=0)
    d.limites.create_index("ts", expireAfterSeconds=3600)
    d.puntos.create_index([("estado", 1)]); d.puntos.create_index([("canton", 1)])
    d.auditoria.create_index([("punto_id", 1), ("ts", -1)])
    d.reportes.create_index("recibido_en")
    d.capturas.create_index("ts")
    for c in d.capturas.find({"estado": "procesando"}, {"_id": 1}): lanzar(c["_id"])  # retoma lo que quedó a medias al reiniciar

# ---------- configuración (panel) ----------
def cfg(nombre):
    """Configuración guardada desde el panel; las variables de entorno sirven de respaldo."""
    c = db().config.find_one({"_id": nombre}) or {}
    if nombre == "meta":
        c.setdefault("verify_token", os.environ.get("WA_VERIFY_TOKEN", "")); c.setdefault("app_secret", os.environ.get("WA_APP_SECRET", ""))
    return c
def ia_lista(): return bool(ia.clave(cfg("ia")))
def oculto(v): return ("••••" + v[-4:]) if v else ""

# ---------- capturas: la IA extrae centros y los deja como reportes por revisar ----------
def territorio():
    T = json.load(open(os.path.join(PORTAL, "data", "territorio.json"), encoding="utf-8"))
    try: cab = json.load(open(os.path.join(PORTAL, "data", "cabeceras.json"), encoding="utf-8"))
    except Exception: cab = []
    return T, cab
def lanzar(cid): threading.Thread(target=procesar, args=(cid,), daemon=True).start()
def procesar(cid):
    C = db().capturas; c = C.find_one({"_id": cid})
    if not c: return
    try:
        if c.get("canal") == "whatsapp" and not c.get("data"):  # la imagen se descarga de Meta aquí, fuera del webhook
            data, mt = ia.wa_media(cfg("meta"), c["media_id"]); C.update_one({"_id": cid}, {"$set": {"data": data, "media_type": mt}}); c.update(data=data, media_type=mt)
        centros, obs = ia.extraer(cfg("ia"), c["data"], c["media_type"], c.get("texto", ""))
        T, cab = territorio(); n = 0
        fuente = ("Reporte por WhatsApp, %s" if c.get("canal") == "whatsapp" else "Publicación en redes sociales, %s") % hoy_ec()
        for x in centros:
            o = ia.a_datos(x, T, cab, fuente)
            if c.get("texto") and c.get("canal") != "whatsapp": o["notas"] = (o["notas"] + " Fuente indicada al subir: " + c["texto"]).strip()
            o = dict(limpiar(o), fuente=fuente)
            if o.get("tipo") not in TIPOS: o.pop("tipo", None)
            if not o.get("nombre"): continue
            txt = "%s%s · %s\nDirección: %s\nTeléfonos: %s\nCuándo: %s\nRecibe: %s%s%s" % (
                o["nombre"], (" · " + o["tipo"]) if o.get("tipo") else "", lugar(o) or "lugar sin identificar", o.get("direccion") or "—",
                ", ".join(o["telefonos"]) or "sin teléfono", ("solo " + ", ".join(o["fechas"])) if o["fechas"] else (o.get("horario") or "no indica"),
                ", ".join(o["recibe"]) or "—", ("\nUrgente: " + ", ".join(o["urgente"])) if o.get("urgente") else "", ("\nNotas: " + o["notas"]) if o.get("notas") else "")
            db().reportes.insert_one({"_id": str(uuid.uuid4()), "canal": "captura" if c.get("canal") != "whatsapp" else "whatsapp", "ia": 1,
                                      "remitente": c.get("por", ""), "contenido": txt, "datos": o, "captura_id": cid, "estado": "nuevo", "recibido_en": now()})
            n += 1
        C.update_one({"_id": cid}, {"$set": {"estado": "listo", "n": n, "observaciones": obs, "fin": now()}})
        if c.get("canal") == "whatsapp":
            ia.wa_responder(cfg("meta"), c["por"], ("¡Gracias! Recibimos %d centro(s) de acopio de su imagen. El equipo los revisará antes de publicarlos." % n) if n
                            else "Gracias por su mensaje. No encontramos un centro de acopio en la imagen; si es uno, envíe nombre, dirección y qué recibe.")
    except Exception as e:
        msg = str(e) if isinstance(e, RuntimeError) else "No se pudo procesar la imagen (%s)." % type(e).__name__
        C.update_one({"_id": cid}, {"$set": {"estado": "error", "error": msg, "fin": now()}})

# ---------- credenciales ----------
def hpw(pw, salt): return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
def totp(secret, t=None):
    k = base64.b32decode(secret); n = int((t or time.time()) // 30)
    h = hmac.new(k, struct.pack(">Q", n), "sha1").digest(); o = h[-1] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o+4])[0] & 0x7fffffff) % 10**6)
def totp_ok(secret, code):
    return any(hmac.compare_digest(totp(secret, time.time() + d * 30), str(code).strip()) for d in (-1, 0, 1))

def crear_usuario(correo, nombre, rol):
    if rol not in ("operador", "administrador"): raise ValueError("rol")
    pw = secrets.token_urlsafe(9); salt = secrets.token_hex(16); sec = base64.b32encode(secrets.token_bytes(10)).decode()
    db().usuarios.insert_one({"_id": str(uuid.uuid4()), "nombre": nombre, "correo": correo.lower(), "rol": rol, "activo": 1,
                              "pw": hpw(pw, salt), "salt": salt, "totp": sec, "ultimo_acceso": None, "intentos": 0, "bloqueado_hasta": 0})
    return pw, sec

# ---------- publicación (RA-02) ----------
PRIVADOS = ("verificado_por", "verificado_con", "reporte_id", "imagen", "notas", "finalizado_por")
def dia_ec(iso):
    """Fecha (AAAA-MM-DD) en hora de Ecuador de un instante ISO en UTC."""
    try: return (datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S") - timedelta(hours=5)).strftime("%Y-%m-%d")
    except (TypeError, ValueError): return ""
def regenerar():
    d = db(); pts = []
    for r in d.puntos.find({"estado": {"$in": ["por_confirmar", "verificado"]}}):
        o = dict(r["datos"]); o["id"] = r["_id"]; o["estado"] = r["estado"]
        for k in PRIVADOS: o.pop(k, None)
        pts.append(o)
    av = [{"texto": a["texto"], "caduca_en": a.get("caduca_en")} for a in d.avisos.find({"activo": 1})]
    # Centros que terminaron su labor: solo lo necesario para agradecerles (sin teléfonos ni dirección)
    fin = sorted(({"nombre": r["datos"].get("nombre", ""), "organizacion": r["datos"].get("organizacion", ""), "tipo": r["datos"].get("tipo", ""),
                   "canton": r["datos"].get("canton", ""), "desde": (r["datos"].get("creado_en") or r.get("creado_en") or "")[:10],
                   "hasta": dia_ec(r["datos"].get("finalizado_en"))} for r in d.puntos.find({"estado": "finalizado"})), key=lambda x: x["hasta"], reverse=True)
    out = {"actualizado": now(), "avisos": av, "puntos": pts, "finalizados": fin}
    dst = os.path.join(PORTAL, "data", "publicado.json"); tmp = dst + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, dst)
    html_nojs(out)

def esc(s): return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
def html_nojs(out):
    """Listado legible sin JavaScript (RNF-09)."""
    try: T = json.load(open(os.path.join(PORTAL, "data", "territorio.json"), encoding="utf-8"))
    except Exception: T = {"cantones": []}
    cn = {c["c"]: c["n"] for c in T["cantones"]}
    rows = []
    hoy = hoy_ec()
    for p in sorted(out["puntos"], key=lambda p: (p["estado"] != "verificado", cn.get(p["canton"], ""), p["nombre"])):
        if p.get("fechas") and max(p["fechas"]) < hoy: continue  # sus fechas ya pasaron
        v = p["estado"] == "verificado"; tels = ", ".join(p.get("telefonos", []))
        rows.append("<article class=card><span class='tag %s'>%s</span><h3>%s</h3><p class=meta>%s · %s</p>%s<p>%s · %s</p>%s<p>Recibe: %s</p><p class=src>Fuente: %s</p></article>" % (
            "v" if v else "c", "Verificado" if v else ("Por confirmar · Llame antes de ir" if tels else "Por confirmar · Confirme antes de ir"), esc(p["nombre"]), esc(p.get("tipo")), esc(cn.get(p["canton"])),
            ("<p><b>Solo recibe: %s</b></p>" % esc(", ".join(f for f in p["fechas"] if f >= hoy))) if p.get("fechas") else "",
            esc(p.get("direccion")), esc(p.get("horario")), ("<p>Tel: %s</p>" % esc(tels)) if tels else "", esc(", ".join(p.get("recibe", []))), esc(p.get("fuente"))))
    blk = "<!--NS--><p><b>Listado sin JavaScript.</b> Actualizado: %s</p>%s<!--/NS-->" % (esc(out["actualizado"]), "".join(rows))
    f = os.path.join(PORTAL, "index.html")
    try: s = open(f, encoding="utf-8").read()
    except OSError: return
    n = re.sub(r"<!--NS-->.*?<!--/NS-->", lambda m: blk, s, flags=re.S)
    if n != s: open(f, "w", encoding="utf-8").write(n)

def audit(user, accion, pid=None, antes=None, despues=None):
    """Solo se inserta; la API no tiene ninguna ruta para editar ni borrar la auditoría."""
    db().auditoria.insert_one({"ts": now(), "usuario": user, "accion": accion, "punto_id": pid, "antes": antes, "despues": despues})

def norm_tel(t):
    n = re.sub(r"\D", "", str(t))
    if n.startswith("593"): n = "0" + n[3:]
    return n if re.fullmatch(r"0\d{8,9}", n) else None

def limpiar(d):
    o = {}
    for k in ("nombre", "tipo", "organizacion", "provincia", "canton", "parroquia", "sector", "direccion", "referencia", "horario", "fuente", "notas"):
        if d.get(k) not in (None, ""): o[k] = str(d[k]).strip()[:200]
    for k, lim in (("lat", 90), ("lng", 180)):
        if d.get(k) not in (None, ""):
            v = float(d[k])
            if not math.isfinite(v) or abs(v) > lim: raise ValueError(k)
            o[k] = v
    for k in ("recibe", "urgente", "saturado"):
        o[k] = [str(x).strip().lower() for x in (d.get(k) or []) if str(x).strip()]
    o["telefonos"] = [x for x in (norm_tel(t) for t in (d.get("telefonos") or [])) if x]
    # Fechas puntuales (AAAA-MM-DD). Vacío = recibe de forma permanente.
    o["fechas"] = sorted({str(f) for f in (d.get("fechas") or []) if re.fullmatch(r"20\d\d-[01]\d-[0-3]\d", str(f))})[:31]
    return o

def lugar(o):
    """«Parroquia, Cantón, Provincia» con nombres, a partir de los códigos DPA."""
    try: T = json.load(open(os.path.join(PORTAL, "data", "territorio.json"), encoding="utf-8"))
    except Exception: return o.get("canton", "")
    n = lambda lista, c: next((x.get("n") for x in T.get(lista, []) if x["c"] == c), None)
    return ", ".join(x for x in (n("parroquias", o.get("parroquia")), n("cantones", o.get("canton")), n("provincias", o.get("provincia"))) if x)
def hoy_ec(): return datetime.now(timezone(timedelta(hours=-5))).strftime("%Y-%m-%d")
def faltan(o): return [k for k in OBLIG if not o.get(k)]
def lim48(): return (datetime.now(timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")

# ---------- HTTP ----------
class H(BaseHTTPRequestHandler):
    server_version = "Acopio"
    def log_message(self, *a): pass
    def out(self, code, body, ctype="application/json", extra=None):
        b = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False, default=str).encode() if ctype == "application/json" else body.encode())
        self.send_response(code); self.send_header("Content-Type", ctype + ("; charset=utf-8" if "json" in ctype or "text" in ctype else ""))
        self.send_header("Content-Length", str(len(b))); self.send_header("X-Content-Type-Options", "nosniff"); self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1_000_000: raise ValueError("grande")
        return self.rfile.read(n)
    def json(self):
        b = self.body(); return json.loads(b) if b else {}
    def user(self):
        m = re.search(r"sid=([\w-]+)", self.headers.get("Cookie", ""))
        if not m: return None
        s = db().sesiones.find_one({"_id": m.group(1)})
        if not s or s["expira"] < time.time(): return None
        return db().usuarios.find_one({"_id": s["usuario"], "activo": 1})
    def do_GET(self): self.route("GET")
    def do_POST(self): self.route("POST")
    def do_PUT(self): self.route("PUT")
    def do_DELETE(self): self.route("DELETE")

    def route(self, m):
        try:
            u = urllib.parse.urlparse(self.path); p = u.path; q = urllib.parse.parse_qs(u.query)
            if p == "/webhook": return self.webhook(m, q)
            if p == "/health": return self.out(200, {"ok": 1})
            if not p.startswith("/api/"): return self.static(p)
            if m != "GET" and "application/json" not in self.headers.get("Content-Type", ""): return self.out(415, {"error": "json"})
            if p == "/api/login" and m == "POST": return self.login()
            # Públicas: contador anónimo de visitas y registro de centros (entra como reporte, nunca se publica solo)
            if p == "/api/visita" and m == "POST": return self.visita()
            if p == "/api/clic" and m == "POST": return self.clic()
            if p == "/api/registro" and m == "POST": return self.registro()
            us = self.user()
            if not us: return self.out(401, {"error": "sesion"})
            adm = us["rol"] == "administrador"
            if p == "/api/me": return self.out(200, {"id": us["_id"], "nombre": us["nombre"], "rol": us["rol"]})
            if p == "/api/logout":
                db().sesiones.delete_many({"usuario": us["_id"]})
                return self.out(200, {"ok": 1}, extra={"Set-Cookie": "sid=; Max-Age=0; Path=/"})
            if p == "/api/tablero": return self.tablero()
            if p == "/api/geocodificar": return self.geo(q.get("q", [""])[0])
            if p == "/api/puntos" and m == "GET": return self.puntos_list()
            if p == "/api/puntos" and m == "POST": return self.punto_save(us, None)
            mm = re.fullmatch(r"/api/puntos/([\w-]+)(/estado|/despublicar|/historial)?", p)
            if mm:
                pid, sub = mm.groups()
                if m == "GET" and not sub: return self.punto_get(pid)
                if m == "GET" and sub == "/historial": return self.historial(pid)
                if m == "PUT" and not sub: return self.punto_save(us, pid)
                if m == "POST" and sub == "/estado": return self.punto_estado(us, pid)
                if m == "POST" and sub == "/despublicar":
                    if not adm: return self.out(403, {"error": "solo administrador"})
                    return self.cambiar_estado(us, pid, "cerrado", {})
                if m == "DELETE" and not sub: return self.punto_eliminar(us, pid)
            if p == "/api/reportes" and m == "GET":
                return self.out(200, [dict(r, id=r.pop("_id")) for r in db().reportes.find({"estado": "nuevo"}).sort("recibido_en", -1)])
            mm = re.fullmatch(r"/api/reportes/([\w-]+)/(convertir|duplicado|descartar)", p)
            if mm and m == "POST": return self.reporte_accion(us, *mm.groups())
            if p == "/api/avisos" and m == "GET":
                return self.out(200, [dict(a, id=a.pop("_id")) for a in db().avisos.find().sort("creado_en", -1)])
            if p == "/api/avisos" and m == "POST": return self.aviso_save(us)
            mm = re.fullmatch(r"/api/avisos/([\w-]+)", p)
            if mm and m == "DELETE":
                db().avisos.delete_one({"_id": mm.group(1)}); audit(us["correo"], "aviso_baja", None, {"aviso": mm.group(1)})
                regenerar(); return self.out(200, {"ok": 1})
            if p == "/api/usuarios" and adm:
                if m == "GET":
                    return self.out(200, [{"id": r["_id"], "nombre": r["nombre"], "correo": r["correo"], "rol": r["rol"], "activo": r["activo"], "ultimo_acceso": r.get("ultimo_acceso")} for r in db().usuarios.find()])
                if m == "POST":
                    d = self.json(); pw, sec = crear_usuario(d["correo"], d["nombre"], d["rol"]); return self.out(200, {"password": pw, "totp": sec})
            mm = re.fullmatch(r"/api/usuarios/([\w-]+)/clave", p)
            if mm and adm and m == "POST": return self.nueva_clave(us, mm.group(1))
            mm = re.fullmatch(r"/api/usuarios/([\w-]+)/rol", p)
            if mm and adm and m == "POST": return self.cambiar_rol(us, mm.group(1), self.json())
            if p == "/api/lote" and m == "POST": return self.lote(us)
            if p == "/api/ia": return self.out(200, {"lista": ia_lista()})
            if p == "/api/capturas" and m == "POST": return self.captura_subir(us)
            if p == "/api/capturas" and m == "GET":
                return self.out(200, [dict(c, id=c.pop("_id")) for c in db().capturas.find({}, {"data": 0, "media_id": 0}).sort("ts", -1).limit(40)])
            mm = re.fullmatch(r"/api/capturas/([\w-]+)/imagen", p)
            if mm and m == "GET":
                c = db().capturas.find_one({"_id": mm.group(1)}, {"data": 1, "media_type": 1})
                if not c or not c.get("data"): return self.out(404, {"error": "no existe"})
                return self.out(200, base64.b64decode(c["data"]), c["media_type"], extra={"Content-Disposition": "inline"})
            if p == "/api/config" and adm:
                if m == "GET": return self.config_ver()
                if m == "PUT": return self.config_guardar(us, self.json())
            if p == "/api/config/probar" and adm and m == "POST":
                try: return self.out(200, {"ok": 1, "modelo": ia.probar(cfg("ia"))})
                except RuntimeError as e: return self.out(200, {"ok": 0, "error": str(e)})
                except Exception as e: return self.out(200, {"ok": 0, "error": "%s: %s" % (type(e).__name__, getattr(e, "message", e))})
            return self.out(404, {"error": "no existe"})
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
            return self.out(400, {"error": "datos invalidos: %s" % e})
        except Exception as e:
            if type(e).__name__ == "DuplicateKeyError": return self.out(409, {"error": "ya existe"})
            raise

    def static(self, p):
        p = p[len("/panel"):] if p.startswith("/panel") else p
        f = "index.html" if p in ("/", "") else p.lstrip("/")
        base = os.path.join(ROOT, "static"); fp = os.path.normpath(os.path.join(base, f))
        if not fp.startswith(base + os.sep) or not os.path.isfile(fp): return self.out(404, "no encontrado", "text/plain")
        ct = {"html": "text/html", "js": "application/javascript", "css": "text/css"}.get(fp.rsplit(".", 1)[-1], "application/octet-stream")
        return self.out(200, open(fp, "rb").read(), ct)

    def login(self):
        d = self.json(); d0 = db(); u = d0.usuarios.find_one({"correo": str(d.get("correo", "")).lower(), "activo": 1})
        if not u: return self.out(401, {"error": "credenciales"})
        if u["bloqueado_hasta"] > time.time(): return self.out(429, {"error": "demasiados intentos; espere unos minutos"})
        ok = hmac.compare_digest(hpw(str(d.get("password", "")), u["salt"]), u["pw"])
        if ok and u["rol"] == "administrador": ok = totp_ok(u["totp"], d.get("codigo", ""))
        if not ok:
            n = u["intentos"] + 1
            d0.usuarios.update_one({"_id": u["_id"]}, {"$set": {"intentos": 0 if n >= 5 else n, "bloqueado_hasta": time.time() + 900 if n >= 5 else 0}})
            return self.out(401, {"error": "credenciales"})
        tok = secrets.token_urlsafe(32)
        d0.sesiones.insert_one({"_id": tok, "usuario": u["_id"], "expira": time.time() + 8 * 3600,
                                "expira_en": datetime.now(timezone.utc) + timedelta(hours=8)})
        d0.usuarios.update_one({"_id": u["_id"]}, {"$set": {"intentos": 0, "ultimo_acceso": now()}})
        ck = "sid=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=28800%s" % (tok, "; Secure" if HTTPS else "")
        return self.out(200, {"id": u["_id"], "nombre": u["nombre"], "rol": u["rol"]}, extra={"Set-Cookie": ck})

    def cambiar_rol(self, us, uid, d):
        """Cambia el rol. Al ascender a administrador se generan contraseña y clave TOTP nuevas (se muestran una vez). Cierra sus sesiones."""
        rol = d.get("rol"); U = db().usuarios; u = U.find_one({"_id": uid})
        if rol not in ("operador", "administrador"): return self.out(400, {"error": "rol no válido"})
        if not u: return self.out(404, {"error": "no existe"})
        if u["_id"] == us["_id"]: return self.out(400, {"error": "no puede cambiar su propio rol"})
        if u["rol"] == rol: return self.out(200, {"rol": rol})
        cambios = {"rol": rol}; res = {"rol": rol, "nombre": u["nombre"], "correo": u["correo"]}
        if rol == "administrador":
            pw = secrets.token_urlsafe(9); salt = secrets.token_hex(16)
            cambios.update({"pw": hpw(pw, salt), "salt": salt, "totp": base64.b32encode(secrets.token_bytes(10)).decode(), "intentos": 0, "bloqueado_hasta": 0})
            res.update({"password": pw, "totp": cambios["totp"]})
        U.update_one({"_id": uid}, {"$set": cambios}); db().sesiones.delete_many({"usuario": uid})
        audit(us["correo"], "usuario_cambio_rol", None, None, {"usuario": u["correo"], "de": u["rol"], "a": rol})
        return self.out(200, res)

    def nueva_clave(self, us, uid):
        """Contraseña nueva (y, si es administrador, clave TOTP nueva). Cierra sus sesiones abiertas."""
        U = db().usuarios; u = U.find_one({"_id": uid})
        if not u: return self.out(404, {"error": "no existe"})
        if u["_id"] == us["_id"]: return self.out(400, {"error": "otro administrador debe restablecer su propia contraseña"})
        pw = secrets.token_urlsafe(9); salt = secrets.token_hex(16); cambios = {"pw": hpw(pw, salt), "salt": salt, "intentos": 0, "bloqueado_hasta": 0}
        if u["rol"] == "administrador": cambios["totp"] = base64.b32encode(secrets.token_bytes(10)).decode()
        U.update_one({"_id": uid}, {"$set": cambios}); db().sesiones.delete_many({"usuario": uid})
        audit(us["correo"], "usuario_nueva_clave", None, None, {"usuario": u["correo"]})
        return self.out(200, {"password": pw, "totp": cambios.get("totp"), "nombre": u["nombre"], "correo": u["correo"], "rol": u["rol"]})

    def tablero(self):
        d = db(); por = {}
        for r in d.puntos.find({}, {"estado": 1}): por[r["estado"]] = por.get(r["estado"], 0) + 1
        venc = sum(1 for r in d.puntos.find({"estado": "verificado"}) if (r["datos"].get("verificado_en") or "") < lim48())
        vis = list(d.visitas.find().sort("_id", -1)); hoy = hoy_ec()
        v = {"personas": sum(x.get("personas_nuevas", 0) for x in vis), "visitas": sum(x.get("cargas", 0) for x in vis),
             "hoy": next((x.get("personas_dia", 0) for x in vis if x["_id"] == hoy), 0), "desde": vis[-1]["_id"] if vis else None,
             "dias": [{"fecha": x["_id"], "personas": x.get("personas_dia", 0)} for x in vis[:7]]}
        # Uso de los botones de las fichas: totales, hoy, últimos 7 días y los centros más consultados
        A = ("llegar", "llamar", "wa"); tot = dict.fromkeys(A, 0); hoyc = dict.fromkeys(A, 0); dias = {}; porp = {}
        for x in d.clics.find():
            for a in A:
                n = x.get(a, 0); tot[a] += n
                if x["dia"] == hoy: hoyc[a] += n
                dias.setdefault(x["dia"], dict.fromkeys(A, 0))[a] += n
                porp.setdefault(x["punto"], dict.fromkeys(A, 0))[a] += n
        top = sorted(porp.items(), key=lambda kv: -sum(kv[1].values()))[:10]
        nom = {r["_id"]: r["datos"].get("nombre", "") for r in d.puntos.find({"_id": {"$in": [k for k, _ in top]}}, {"datos.nombre": 1})}
        c = {"total": tot, "hoy": hoyc, "desde": min(dias) if dias else None,
             "dias": [dict(dias[k], fecha=k) for k in sorted(dias, reverse=True)[:7]],
             "top": [dict(v, id=k, nombre=nom.get(k) or "(eliminado)") for k, v in top]}
        return self.out(200, {"por_estado": por, "reportes_nuevos": d.reportes.count_documents({"estado": "nuevo"}), "propuestas": d.puntos.count_documents({"propuesta": {"$exists": True}}), "verificaciones_vencidas": venc, "visitas": v, "clics": c})

    def ip(self): return self.headers.get("X-Forwarded-For", "").split(",")[0].strip() or self.client_address[0]
    def limite(self, clave, n):
        """True si la clave ya hizo n o más peticiones en la última hora (la colección expira sola)."""
        L = db().limites
        if L.count_documents({"clave": clave}) >= n: return True
        L.insert_one({"clave": clave, "ts": datetime.now(timezone.utc)}); return False

    def visita(self):
        """Contador anónimo: no guarda IP ni identificadores, solo totales por día (hora de Ecuador).
        El portal marca en el propio teléfono si ya contó a esa persona hoy y si es su primera visita."""
        d = self.json()
        if self.limite("v:" + self.ip(), 1000): return self.out(200, {"ok": 1})
        inc = {"cargas": 1}
        if d.get("dia"): inc["personas_dia"] = 1
        if d.get("nuevo"): inc["personas_nuevas"] = 1
        db().visitas.update_one({"_id": hoy_ec()}, {"$inc": inc}, upsert=True)
        return self.out(200, {"ok": 1})

    def clic(self):
        """Toques en «Cómo llegar», «Llamar» y «WhatsApp» del portal. Anónimo como las visitas: solo totales por día y
        por centro; sin IP ni identificadores (la IP solo se usa para el límite por hora y no se guarda)."""
        d = self.json(); acc, pid = str(d.get("acc") or ""), str(d.get("id") or "")[:64]
        if acc not in ("llegar", "llamar", "wa") or not re.fullmatch(r"[\w-]+", pid): return self.out(200, {"ok": 1})
        if self.limite("c:" + self.ip(), 300): return self.out(200, {"ok": 1})
        if not db().puntos.find_one({"_id": pid, "estado": {"$in": ["verificado", "por_confirmar"]}}, {"_id": 1}): return self.out(200, {"ok": 1})
        dia = hoy_ec()
        db().clics.update_one({"_id": dia + "|" + pid}, {"$set": {"dia": dia, "punto": pid}, "$inc": {acc: 1}}, upsert=True)
        return self.out(200, {"ok": 1})

    def registro(self):
        """Formulario público /registrar: crea un reporte con los datos ya estructurados para que el equipo lo acepte."""
        d = self.json()
        if d.get("sitio_web"): return self.out(200, {"ok": 1})  # trampa para robots
        o = limpiar(d); o.pop("notas", None); o.pop("fuente", None)
        resp = str(d.get("responsable", "")).strip()[:120]; rtel = norm_tel(d.get("responsable_tel", ""))
        falta = [k for k in ("nombre", "tipo", "provincia", "canton", "direccion", "recibe") if not o.get(k)]
        if d.get("solo_fechas") and not o["fechas"]: falta.append("fechas")
        if not resp: falta.append("responsable")
        if not rtel: falta.append("responsable_tel")
        if o.get("tipo") and o["tipo"] not in TIPOS: falta.append("tipo")
        if o.get("canton") and not o["canton"].startswith(o.get("provincia", "-")): falta.append("canton")
        if o.get("parroquia") and not o["parroquia"].startswith(o.get("canton", "-")): falta.append("parroquia")
        if not d.get("acepto"): falta.append("acepto")
        if falta: return self.out(422, {"error": "faltan campos", "campos": falta})
        if self.limite("r:" + self.ip(), 20): return self.out(429, {"error": "Recibimos varios registros desde su conexión. Intente de nuevo en una hora."})
        coment = str(d.get("comentario", "")).strip()[:500]
        o["notas"] = ("Registrado en línea por %s (%s)." % (resp, rtel)) + (" Comentario: " + coment if coment else "")
        o["fuente"] = "Registro en línea del centro, %s" % hoy_ec()  # pública: sin datos de quien registra
        txt = "%s · %s · %s\nDirección: %s\nTeléfonos: %s\nCuándo: %s\nRecibe: %s%s\nRegistró: %s (%s)%s" % (
            o["nombre"], o["tipo"], lugar(o), o["direccion"], ", ".join(o["telefonos"]) or "sin teléfono",
            ("solo " + ", ".join(o["fechas"])) if o["fechas"] else "todos los días", ", ".join(o["recibe"]),
            ("\nUrgente: " + ", ".join(o["urgente"])) if o.get("urgente") else "", resp, rtel, ("\nComentario: " + coment) if coment else "")
        db().reportes.insert_one({"_id": str(uuid.uuid4()), "canal": "formulario", "remitente": "%s · %s" % (resp, rtel), "contenido": txt,
                                  "datos": o, "estado": "nuevo", "recibido_en": now()})
        return self.out(200, {"ok": 1})

    def captura_subir(self, us):
        if not ia_lista(): return self.out(409, {"error": "Falta configurar la IA (un administrador debe guardar la clave en Configuración)."})
        d = self.json(); img = d.get("imagen") or {}; mt = img.get("media_type"); data = img.get("data") or ""
        if mt not in ("image/jpeg", "image/png", "image/webp", "image/gif"): raise ValueError("formato de imagen")
        if len(data) * 3 // 4 > ia.MAX_IMAGEN: raise ValueError("imagen muy grande")
        base64.b64decode(data, validate=True)
        if self.limite("c:" + us["_id"], 120): return self.out(429, {"error": "Demasiadas capturas en una hora. Espere un momento."})
        cid = str(uuid.uuid4())
        db().capturas.insert_one({"_id": cid, "canal": "panel", "por": us["nombre"], "media_type": mt, "data": data,
                                  "texto": str(d.get("fuente") or "").strip()[:500], "estado": "procesando", "ts": now()})
        audit(us["correo"], "captura_subida", None, None, {"captura": cid}); lanzar(cid)
        return self.out(200, {"id": cid})

    def config_ver(self):
        a, w = cfg("ia"), cfg("meta"); base = os.environ.get("ACOPIO_URL", "https://acopio.cacicustech.com").rstrip("/")
        return self.out(200, {"ia": {"modelo": ia.modelo(a), "modelos": ia.MODELOS, "clave": oculto(a.get("api_key", "")),
                                     "clave_entorno": bool(os.environ.get("ANTHROPIC_API_KEY")) and not a.get("api_key"), "clave_ds": oculto(a.get("ds_key", "")),
                                     "proveedor": "deepseek" if ia.es_deepseek(a) else "anthropic"},
                              "meta": {"webhook": base + "/webhook", "verify_token": w.get("verify_token", ""), "app_secret": oculto(w.get("app_secret", "")),
                                       "access_token": oculto(w.get("access_token", "")), "phone_number_id": w.get("phone_number_id", ""), "version": w.get("version") or "v21.0"}})
    def config_guardar(self, us, d):
        """Los secretos vacíos no se tocan (el panel nunca los recibe de vuelta); «quitar» los borra."""
        cambios = []
        a = d.get("ia") or {}
        if a:
            # Un solo modelo y una sola clave: la clave va al proveedor del modelo elegido y se borra la del otro
            if a.get("quitar_clave"):
                db().config.update_one({"_id": "ia"}, {"$unset": {"api_key": "", "ds_key": ""}}); cambios.append("ia.quitar_clave")
            else:
                m = a.get("modelo") or ia.modelo(cfg("ia"))
                if m not in ia.MODELOS: raise ValueError("modelo")
                ds = m.startswith("deepseek"); campo, otro = ("ds_key", "api_key") if ds else ("api_key", "ds_key")
                k = str(a.get("clave") or "").strip()[:500]
                if k and ("://" in k or k.startswith("www.") or " " in k):
                    return self.out(400, {"error": "Eso parece una dirección o un texto, no una clave. La clave de %s empieza con «%s» y se copia de %s." % (
                        ("DeepSeek", "sk-", "platform.deepseek.com → API keys") if ds else ("Anthropic", "sk-ant-", "console.anthropic.com → API keys"))})
                if k and not k.startswith("sk-"):
                    return self.out(400, {"error": "La clave de %s empieza con «%s». Revise que copió la clave completa." % (("DeepSeek", "sk-") if ds else ("Anthropic", "sk-ant-"))})
                if not k and not ia.clave({"modelo": m, campo: cfg("ia").get(campo)}):
                    return self.out(400, {"error": "Pegue la clave de %s para usar %s." % ("DeepSeek" if ds else "Anthropic", m)})
                s = {"modelo": m}
                if k: s[campo] = k
                db().config.update_one({"_id": "ia"}, {"$set": s, "$unset": {otro: ""}}, upsert=True)
                cambios += ["ia." + x for x in s] + ["ia.quitar_" + otro]
        w = d.get("meta") or {}
        if w:
            s = {}
            for k in ("verify_token", "phone_number_id", "version"):
                if k in w: s[k] = str(w[k] or "").strip()[:200]
            for k in ("app_secret", "access_token"):
                if str(w.get(k) or "").strip(): s[k] = str(w[k]).strip()[:1000]
            if s: db().config.update_one({"_id": "meta"}, {"$set": s}, upsert=True); cambios += ["meta." + k for k in s]
        audit(us["correo"], "configuracion", None, None, {"campos": cambios})  # sin valores: nunca se registran secretos
        return self.config_ver()

    def puntos_list(self):
        rows = []
        for r in db().puntos.find().sort("actualizado_en", -1):
            o = dict(r["datos"]); o.update(id=r["_id"], estado=r["estado"], actualizado_en=r["actualizado_en"])
            o["vencida"] = r["estado"] == "verificado" and (o.get("verificado_en") or "") < lim48(); o["propuesta"] = r.get("propuesta"); rows.append(o)
        return self.out(200, rows)
    def punto_get(self, pid):
        r = db().puntos.find_one({"_id": pid})
        if not r: return self.out(404, {"error": "no existe"})
        o = dict(r["datos"]); o.update(id=r["_id"], estado=r["estado"]); return self.out(200, o)
    def historial(self, pid):
        return self.out(200, [{k: v for k, v in a.items() if k != "_id"} for a in db().auditoria.find({"punto_id": pid}).sort("ts", -1)])

    def dup(self, o, pid):
        sims = []; tels = set(o.get("telefonos", [])); b = set(re.findall(r"\w+", o.get("nombre", "").lower()))
        for r in db().puntos.find({"canton": o.get("canton"), "_id": {"$ne": pid or ""}}):
            dd = r["datos"]; a = set(re.findall(r"\w+", dd.get("nombre", "").lower()))
            if (tels & set(dd.get("telefonos", []))) or (a and b and len(a & b) / len(a | b) >= .6): sims.append({"id": r["_id"], "nombre": dd.get("nombre"), "estado": r["estado"]})
        return sims

    def punto_save(self, us, pid):
        d = self.json(); o = limpiar(d); ahora = now(); P = db().puntos
        if pid:
            r = P.find_one({"_id": pid})
            if not r: return self.out(404, {"error": "no existe"})
            antes = r["datos"]
            for k in ("verificado_por", "verificado_en", "verificado_medio", "verificado_con", "reporte_id", "imagen", "creado_en"):
                if k in antes: o[k] = antes[k]
            if r["estado"] in ("por_confirmar", "verificado") and faltan(o): return self.out(422, {"error": "faltan campos", "campos": faltan(o)})
            P.update_one({"_id": pid}, {"$set": {"canton": o.get("canton"), "datos": o, "actualizado_en": ahora}}); audit(us["correo"], "edicion", pid, antes, o); estado = r["estado"]
        else:
            pid = str(uuid.uuid4()); estado = "borrador"; o["creado_en"] = ahora
            dups = self.dup(o, None)
            if dups and not d.get("ignorar_duplicados"): return self.out(409, {"error": "posible duplicado", "duplicados": dups})
            P.insert_one({"_id": pid, "estado": estado, "canton": o.get("canton"), "datos": o, "creado_en": ahora, "actualizado_en": ahora}); audit(us["correo"], "creacion", pid, None, o)
        regenerar(); return self.out(200, {"id": pid, "estado": estado, "faltan": faltan(o)})

    def punto_estado(self, us, pid):
        d = self.json(); nuevo = d.get("estado")
        if nuevo not in ESTADOS and not d.get("aprobar"): raise ValueError("estado")
        P = db().puntos; r = P.find_one({"_id": pid})
        if not r: return self.out(404, {"error": "no existe"})
        if us["rol"] != "administrador":
            # El operador propone; solo un administrador publica o cierra (RF-A-02)
            if nuevo not in ("borrador", "por_confirmar", "verificado", "finalizado"): return self.out(403, {"error": "un operador no puede cerrar ni borrar"})
            if nuevo == "borrador": return self.cambiar_estado(us, pid, "borrador", d) if r["estado"] == "borrador" else self.out(403, {"error": "solo un administrador retira un punto publicado"})
            if nuevo == "finalizado" and r["estado"] not in ("por_confirmar", "verificado"): return self.out(409, {"error": "Solo un centro publicado puede finalizar."})
            f = faltan(r["datos"]) if nuevo != "finalizado" else None
            if f: return self.out(422, {"error": "faltan campos obligatorios", "campos": f})
            if nuevo == "verificado" and (d.get("medio") not in MEDIOS or not str(d.get("con_quien", "")).strip()): return self.out(422, {"error": "verificar exige medio y con quién habló", "medios": MEDIOS})
            prop = {"estado": nuevo, "medio": d.get("medio"), "con_quien": str(d.get("con_quien", "")).strip()[:120], "por": us["correo"], "ts": now()}
            P.update_one({"_id": pid}, {"$set": {"propuesta": prop}}); audit(us["correo"], "propuesta:" + nuevo, pid, None, prop)
            return self.out(200, {"id": pid, "propuesta": prop})
        if d.get("aprobar"):
            pr = r.get("propuesta")
            if not pr: return self.out(404, {"error": "sin propuesta"})
            return self.cambiar_estado(us, pid, pr["estado"], {"medio": pr["medio"], "con_quien": pr["con_quien"]}, verificador=pr["por"])
        return self.cambiar_estado(us, pid, nuevo, d)
    def cambiar_estado(self, us, pid, nuevo, d, verificador=None):
        r = db().puntos.find_one({"_id": pid})
        if not r: return self.out(404, {"error": "no existe"})
        o = dict(r["datos"]); antes = {"estado": r["estado"]}
        if nuevo in ("por_confirmar", "verificado") and faltan(o): return self.out(422, {"error": "faltan campos obligatorios", "campos": faltan(o)})
        if nuevo == "finalizado":
            if r["estado"] not in ("por_confirmar", "verificado"): return self.out(409, {"error": "Solo un centro publicado puede finalizar."})
            o.update(finalizado_en=now(), finalizado_por=verificador or us["correo"])
        if nuevo == "verificado":
            if d.get("medio") not in MEDIOS or not str(d.get("con_quien", "")).strip(): return self.out(422, {"error": "verificar exige medio y con quién habló", "medios": MEDIOS})
            o.update(verificado_por=verificador or us["correo"], verificado_en=now(), verificado_medio=d["medio"], verificado_con=str(d["con_quien"]).strip()[:120])
        db().puntos.update_one({"_id": pid}, {"$set": {"estado": nuevo, "datos": o, "actualizado_en": now()}, "$unset": {"propuesta": ""}})
        audit(us["correo"], "estado:" + nuevo, pid, antes, {"estado": nuevo, "medio": o.get("verificado_medio"), "con": o.get("verificado_con")})
        regenerar(); return self.out(200, {"id": pid, "estado": nuevo})

    def punto_eliminar(self, us, pid):
        """Solo borradores: nunca estuvieron en el portal. Lo publicado se despublica, no se borra.
        La auditoría guarda la ficha completa, así que se puede reconstruir si fue un error."""
        P = db().puntos; r = P.find_one({"_id": pid})
        if not r: return self.out(404, {"error": "no existe"})
        if r["estado"] != "borrador": return self.out(409, {"error": "Solo se pueden eliminar borradores. Una ficha publicada se despublica."})
        P.delete_one({"_id": pid, "estado": "borrador"})
        audit(us["correo"], "eliminacion", pid, {"estado": r["estado"], "datos": r.get("datos"), "propuesta": r.get("propuesta")}, None)
        return self.out(200, {"ok": 1})

    def reporte_accion(self, us, rid, acc):
        R = db().reportes; r = R.find_one({"_id": rid})
        if not r: return self.out(404, {"error": "no existe"})
        if r.get("estado") != "nuevo": return self.out(409, {"error": "el reporte ya fue procesado"})
        if acc == "convertir":
            o = limpiar(self.json()); o["reporte_id"] = rid
            if r.get("imagen"): o["imagen"] = r["imagen"]
            pid = str(uuid.uuid4()); a = now(); o["creado_en"] = a
            db().puntos.insert_one({"_id": pid, "estado": "borrador", "canton": o.get("canton"), "datos": o, "creado_en": a, "actualizado_en": a})
            R.update_one({"_id": rid}, {"$set": {"estado": "convertido", "punto_id": pid}}); audit(us["correo"], "reporte_convertido", pid, None, {"reporte": rid})
            return self.out(200, {"id": pid})
        R.update_one({"_id": rid}, {"$set": {"estado": "duplicado" if acc == "duplicado" else "descartado"}}); audit(us["correo"], "reporte_" + acc, None, {"reporte": rid})
        return self.out(200, {"ok": 1})

    def aviso_save(self, us):
        d = self.json(); t = str(d["texto"]).strip()[:240]
        if not t: raise ValueError("texto")
        db().avisos.insert_one({"_id": str(uuid.uuid4()), "texto": t, "activo": 1, "caduca_en": d.get("caduca_en") or None, "creado_por": us["correo"], "creado_en": now()})
        audit(us["correo"], "aviso_alta", None, None, {"texto": t}); regenerar(); return self.out(200, {"ok": 1})

    def lote(self, us):
        n = 0
        for fila in self.json().get("filas", []):
            o = limpiar(fila); pid = str(uuid.uuid4()); a = now(); o["creado_en"] = a
            db().puntos.insert_one({"_id": pid, "estado": "borrador", "canton": o.get("canton"), "datos": o, "creado_en": a, "actualizado_en": a}); audit(us["correo"], "creacion_lote", pid, None, o); n += 1
        regenerar(); return self.out(200, {"creados": n})

    def geo(self, q):
        if not q: return self.out(200, [])
        url = "https://nominatim.openstreetmap.org/search?format=json&limit=3&countrycodes=ec&q=" + urllib.parse.quote(q)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "acopio-panel/1.0"}), timeout=8) as r:
                return self.out(200, [{"nombre": x["display_name"], "lat": float(x["lat"]), "lng": float(x["lon"])} for x in json.load(r)])
        except Exception:
            return self.out(200, [])

    # WhatsApp Cloud API: solo crea reportes; nunca publica (RF-W-08). Con IA configurada, las imágenes se procesan como capturas.
    def webhook(self, m, q):
        w = cfg("meta"); tk = w.get("verify_token")
        if m == "GET":
            if tk and q.get("hub.verify_token", [""])[0] == tk: return self.out(200, q.get("hub.challenge", [""])[0], "text/plain")
            return self.out(403, "no", "text/plain")
        raw = self.body(); sec = w.get("app_secret", "")
        if not sec or not hmac.compare_digest(self.headers.get("X-Hub-Signature-256", ""), "sha256=" + hmac.new(sec.encode(), raw, "sha256").hexdigest()): return self.out(403, "firma", "text/plain")
        for e in json.loads(raw).get("entry", []):
            for ch in e.get("changes", []):
                for msg in ch.get("value", {}).get("messages", []):
                    rem = msg.get("from", "")
                    if db().limites.count_documents({"clave": rem}) >= 10: continue  # RS-11
                    db().limites.insert_one({"clave": rem, "ts": datetime.now(timezone.utc)})
                    texto = (msg.get("text") or {}).get("body") or (msg.get("image") or {}).get("caption") or ""
                    if msg.get("type") == "location": texto = "Ubicación: %s,%s" % (msg["location"].get("latitude"), msg["location"].get("longitude"))
                    img = (msg.get("image") or {}).get("id")
                    if img and ia_lista() and w.get("access_token"):
                        cid = str(uuid.uuid4())
                        db().capturas.insert_one({"_id": cid, "canal": "whatsapp", "por": rem, "media_id": img, "texto": texto[:1500], "estado": "procesando", "ts": now()})
                        lanzar(cid); continue
                    db().reportes.insert_one({"_id": str(uuid.uuid4()), "canal": "whatsapp", "remitente": rem, "contenido": texto, "imagen": img, "estado": "nuevo", "recibido_en": now()})
        return self.out(200, "ok", "text/plain")

def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "crear-usuario":
        init(); pw, sec = crear_usuario(sys.argv[2], sys.argv[3], sys.argv[4])
        print("Contraseña:", pw); print("Secreto TOTP (agréguelo a su app autenticadora):", sec); return
    init(); regenerar()
    port = int(os.environ.get("ACOPIO_PORT", "8080")); host = os.environ.get("ACOPIO_HOST", "127.0.0.1")
    print("API y panel en %s:%d" % (host, port), flush=True)
    ThreadingHTTPServer((host, port), H).serve_forever()

if __name__ == "__main__": main()
