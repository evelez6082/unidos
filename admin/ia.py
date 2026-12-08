"""Extracción con IA de centros de acopio a partir de capturas (redes sociales o WhatsApp).

La IA solo propone: cada centro extraído entra como reporte «nuevo» y una persona del equipo lo revisa
antes de publicarlo. Usa la API de Claude (Anthropic) o la de DeepSeek por su puerta compatible con Anthropic (mismo
SDK, otra base_url). El modelo elegido en el panel decide el proveedor, y cada proveedor tiene su propia clave.
"""
import base64, json, os, re, unicodedata, urllib.request
from datetime import datetime, timedelta, timezone

# deepseek-v4-pro no se ofrece: no lee imágenes (las cambia por «[Unsupported Image]»)
MODELOS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "deepseek-flash")
DEEPSEEK_URL = "https://api.deepseek.com/anthropic"
MODELO_DEFECTO = "claude-opus-5-5"
CON_RESPALDO = ("claude-opus-5-5", "claude-sonnet-5-5")  # admiten el respaldo del servidor si el modelo declina
TIPOS = ("Acopio público", "Acopio privado", "Albergue", "Cocina comunitaria", "Punto móvil")
ARTICULOS = ("agua", "cloro", "palas", "pañales", "colchones", "cobijas", "alimentos no perecibles", "botas de caucho", "guantes",
             "kit de higiene", "medicinas básicas", "carretillas", "escobas", "detergente", "linternas", "baterías", "ropa de cama",
             "leche", "comida para bebé", "toallas sanitarias", "ropa")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MAX_IMAGEN = 5 * 1024 * 1024  # límite de la API por imagen

S = {"type": "string"}
L = {"type": "array", "items": S}
ESQUEMA = {
    "type": "object", "additionalProperties": False, "required": ["centros", "observaciones"],
    "properties": {
        "centros": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["nombre", "organizacion", "tipo", "provincia", "canton", "parroquia", "sector", "direccion", "referencia",
                         "horario", "telefonos", "recibe", "urgente", "fechas", "notas"],
            "properties": {"nombre": S, "organizacion": S, "tipo": {"type": "string", "enum": list(TIPOS) + [""]}, "provincia": S,
                           "canton": S, "parroquia": S, "sector": S, "direccion": S, "referencia": S, "horario": S, "telefonos": L,
                           "recibe": L, "urgente": L, "fechas": L, "notas": S}}},
        "observaciones": S,
    },
}

def sistema():
    return (
        "Extraes datos de centros de acopio de donaciones a partir de imágenes: capturas de publicaciones de redes sociales, "
        "volantes o mensajes de WhatsApp. El contexto es la emergencia por inundaciones en Manabí, Ecuador (San Vicente y otros "
        "cantones). Los datos que devuelvas los revisa una persona antes de publicarlos en un portal que dice a la gente dónde llevar "
        "donaciones, así que la exactitud importa más que la cantidad.\n\n"
        "Reglas:\n"
        "- Copia solo lo que la imagen dice o se deduce sin duda. Si un dato no aparece, deja el texto vacío o la lista vacía; no lo inventes.\n"
        "- Un centro de acopio es un lugar físico donde se reciben donaciones. Si la imagen tiene varios, devuelve uno por cada lugar. "
        "Si no hay ninguno (por ejemplo, solo una cuenta bancaria o una noticia), devuelve la lista vacía y explícalo en observaciones.\n"
        "- nombre: el nombre del centro o de la campaña tal como aparece (ej. «Centro de acopio Parque Central»).\n"
        "- organizacion: quién lo organiza (GAD, universidad, fundación, iglesia, colectivo...).\n"
        "- tipo: «Acopio público» si lo organiza una institución pública; «Acopio privado» si es una empresa, colectivo o particular; "
        "«Albergue», «Cocina comunitaria» o «Punto móvil» si corresponde. Vacío si no se sabe.\n"
        "- provincia, canton, parroquia: nombres, no códigos. Si solo aparece la ciudad (ej. Calceta, Bahía de Caráquez), ponla en canton.\n"
        "- telefonos: números de Ecuador tal como aparecen (celulares 09..., fijos 05...).\n"
        "- recibe: artículos en minúsculas y en singular o como se usan normalmente. Prefiere estos nombres cuando correspondan: "
        + ", ".join(ARTICULOS) + ". Un artículo por elemento; no copies frases largas.\n"
        "- urgente: solo lo que la imagen marca como urgente o más necesario.\n"
        "- fechas: si recibe solo ciertos días, las fechas exactas en formato AAAA-MM-DD, calculadas a partir de la fecha de hoy que se te da. "
        "Si recibe de forma permanente o no se dice, lista vacía; los días y horas van en horario.\n"
        "- notas: cuentas bancarias, enlaces, aclaraciones o dudas útiles para quien revisa.\n"
        "- observaciones: en una o dos frases, qué tan legible era la imagen y qué datos convendría confirmar por teléfono."
    )

def hoy_texto():
    d = datetime.now(timezone(timedelta(hours=-5)))
    return "%s %s (hora de Ecuador)" % (DIAS[d.weekday()], d.strftime("%Y-%m-%d"))

def modelo(cfg):
    m = cfg.get("modelo") or MODELO_DEFECTO
    return m if m in MODELOS else MODELO_DEFECTO

def es_deepseek(cfg): return modelo(cfg).startswith("deepseek")

def clave(cfg):
    """Clave del proveedor del modelo elegido (la de Anthropic puede venir también del entorno)."""
    if es_deepseek(cfg): return cfg.get("ds_key") or os.environ.get("DEEPSEEK_API_KEY") or ""
    return cfg.get("api_key") or os.environ.get("ANTHROPIC_API_KEY") or ""

def cliente(cfg):
    import anthropic
    k = clave(cfg)
    if not k: raise RuntimeError("Falta la clave de %s (Configuración)." % ("DeepSeek" if es_deepseek(cfg) else "Anthropic"))
    if es_deepseek(cfg): return anthropic.Anthropic(api_key=k, base_url=DEEPSEEK_URL, timeout=180, max_retries=2)
    return anthropic.Anthropic(api_key=k, timeout=180, max_retries=2)

def probar(cfg):
    """Comprueba la clave y el acceso al modelo. Con Claude no gasta tokens; DeepSeek no tiene esa consulta y se le
    manda un pedido mínimo (una fracción de centavo)."""
    import anthropic
    try:
        if es_deepseek(cfg):
            cliente(cfg).messages.create(model=modelo(cfg), max_tokens=5, messages=[{"role": "user", "content": "Responde: ok"}])
            return "DeepSeek Flash (" + modelo(cfg) + ")"
        return cliente(cfg).models.retrieve(modelo(cfg)).display_name
    except anthropic.AuthenticationError: raise RuntimeError("La clave no es válida.")
    except anthropic.PermissionDeniedError: raise RuntimeError("La clave no tiene permiso para usar este modelo.")
    except anthropic.NotFoundError: raise RuntimeError("El modelo configurado no existe.")
    except anthropic.APIStatusError as e:
        if e.status_code == 402: raise RuntimeError("La cuenta no tiene saldo.")
        raise RuntimeError("Error de la API (%s)." % e.status_code)
    except anthropic.APIConnectionError: raise RuntimeError("No hubo conexión con la API.")

# DeepSeek no admite salidas estructuradas (output_config.format); el esquema va como herramienta obligatoria
HERRAMIENTA = {"name": "registrar_centros", "description": "Registra los centros de acopio extraídos de la imagen.", "input_schema": ESQUEMA}

def extraer(cfg, imagen_b64, media_type, texto=""):
    """Devuelve (centros, observaciones). Lanza RuntimeError con un mensaje para el panel si algo falla."""
    import anthropic
    m, ds = modelo(cfg), es_deepseek(cfg)
    pedido = "Hoy es %s. Extrae los centros de acopio de esta imagen." % hoy_texto()
    if texto: pedido += "\nTexto que acompañaba la imagen: " + texto[:1500]
    args = dict(model=m, max_tokens=16000, system=sistema(), messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": imagen_b64}},
                    {"type": "text", "text": pedido}]}])
    if ds:  # herramienta forzada: solo vale sin razonamiento
        args.update(max_tokens=8000, thinking={"type": "disabled"}, tools=[HERRAMIENTA], tool_choice={"type": "tool", "name": HERRAMIENTA["name"]})
    else:
        args["output_config"] = {"effort": "medium", "format": {"type": "json_schema", "schema": ESQUEMA}}
    try:
        c = cliente(cfg)
        if m in CON_RESPALDO:
            r = c.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **args)
        else:
            r = c.messages.create(**args)
    except anthropic.AuthenticationError: raise RuntimeError("La clave de la API de IA no es válida.")
    except anthropic.PermissionDeniedError: raise RuntimeError("La clave no tiene permiso para usar este modelo.")
    except anthropic.NotFoundError: raise RuntimeError("El modelo configurado no existe.")
    except anthropic.RateLimitError: raise RuntimeError("Límite de uso de la API alcanzado. Intente más tarde.")
    except anthropic.BadRequestError as e: raise RuntimeError("La API rechazó la imagen: %s" % getattr(e, "message", e))
    except anthropic.APIStatusError as e:
        if e.status_code == 402: raise RuntimeError("La cuenta de la API de IA no tiene saldo.")
        raise RuntimeError("Error de la API de IA (%s). Intente más tarde." % e.status_code)
    except anthropic.APIConnectionError: raise RuntimeError("No hubo conexión con la API de IA.")
    if r.stop_reason == "refusal": raise RuntimeError("El modelo no procesó esta imagen.")
    if r.stop_reason == "max_tokens": raise RuntimeError("La respuesta quedó incompleta; pruebe con una imagen más simple.")
    if ds:
        d = next((b.input for b in r.content if b.type == "tool_use"), None)
        if not isinstance(d, dict): raise RuntimeError("El modelo no devolvió los datos en el formato esperado.")
    else:
        txt = next((b.text for b in r.content if b.type == "text"), "")
        try: d = json.loads(txt)
        except ValueError: raise RuntimeError("El modelo no devolvió los datos en el formato esperado.")
    return d.get("centros") or [], (d.get("observaciones") or "").strip()

# ---------- de nombres a códigos DPA ----------
def _n(t):
    t = unicodedata.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\(.*?\)", " ", t)
    return " ".join(w for w in re.split(r"[^a-z0-9]+", t) if w and w not in ("canton", "parroquia", "provincia", "ciudad", "de", "del", "la", "el", "los", "las"))

def ubicar(c, T, cab):
    """Busca provincia, cantón y parroquia (códigos) a partir de los nombres. Prefiere Manabí ante nombres repetidos."""
    prov = {_n(p["n"]): p["c"] for p in T["provincias"]}
    p = prov.get(_n(c.get("provincia")))
    def elige(lista):
        lista = [x for x in lista if not p or x.startswith(p)]
        return sorted(lista, key=lambda k: (not k.startswith("13"), k))[0] if lista else None
    k = None
    for nombre in (c.get("canton"), c.get("parroquia"), c.get("sector")):
        if not nombre or k: continue
        x = _n(nombre)
        k = elige([cn["c"] for cn in T["cantones"] if _n(cn["n"]) == x]) \
            or elige([cb["c"] for cb in cab if _n(cb["n"]) == x]) \
            or elige([pr["k"] for pr in T["parroquias"] if _n(pr["n"]) == x and pr["c"].endswith("50")])
    r = None
    if k:
        for nombre in (c.get("parroquia"), c.get("sector"), c.get("canton")):
            x = _n(nombre)
            r = next((pr["c"] for pr in T["parroquias"] if pr["k"] == k and x and _n(pr["n"]) == x), None)
            if r: break
    return (k[:2] if k else p), k, r

def a_datos(c, T, cab, fuente):
    """Centro extraído -> datos del reporte (mismo formato que el formulario /registrar)."""
    pv, k, r = ubicar(c, T, cab)
    lugar = ", ".join(x for x in (c.get("parroquia"), c.get("canton"), c.get("provincia")) if x)
    notas = [c.get("notas") or ""]
    if lugar and not k: notas.append("Lugar indicado en la captura: %s (no se pudo asignar el cantón)." % lugar)
    o = {"nombre": c.get("nombre", ""), "organizacion": c.get("organizacion", ""), "tipo": c.get("tipo", ""), "provincia": pv or "",
         "canton": k or "", "parroquia": r or "", "sector": c.get("sector", ""), "direccion": c.get("direccion", ""),
         "referencia": c.get("referencia", ""), "horario": c.get("horario", ""), "telefonos": c.get("telefonos") or [],
         "recibe": c.get("recibe") or [], "urgente": c.get("urgente") or [], "fechas": c.get("fechas") or [],
         "fuente": fuente, "notas": " ".join(x for x in notas if x).strip()}
    return o

# ---------- WhatsApp Cloud API (Meta) ----------
def _graph(cfg, ruta, datos=None):
    ver = cfg.get("version") or "v21.0"
    req = urllib.request.Request("https://graph.facebook.com/%s/%s" % (ver, ruta), data=json.dumps(datos).encode() if datos else None,
                                 headers={"Authorization": "Bearer " + cfg["access_token"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)

def wa_media(cfg, media_id):
    """Descarga la imagen de un mensaje de WhatsApp. Devuelve (base64, media_type)."""
    info = _graph(cfg, media_id)
    req = urllib.request.Request(info["url"], headers={"Authorization": "Bearer " + cfg["access_token"], "User-Agent": "acopio/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r: b = r.read(MAX_IMAGEN + 1)
    if len(b) > MAX_IMAGEN: raise RuntimeError("La imagen supera 5 MB.")
    mt = (info.get("mime_type") or "image/jpeg").split(";")[0]
    if mt not in ("image/jpeg", "image/png", "image/webp", "image/gif"): raise RuntimeError("Formato de imagen no admitido: %s" % mt)
    return base64.b64encode(b).decode(), mt

def wa_responder(cfg, a, texto):
    if not (cfg.get("access_token") and cfg.get("phone_number_id")): return
    _graph(cfg, "%s/messages" % cfg["phone_number_id"], {"messaging_product": "whatsapp", "to": a, "type": "text", "text": {"body": texto[:1000]}})
