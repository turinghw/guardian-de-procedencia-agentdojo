"""Tipos semanticos: extraccion E_tau y canonicalizacion kappa_tau.

Principios (capitulo de diseno, modulo M3):
  * una sola gramatica por tipo: lo que se puede extraer de una fuente es
    exactamente lo que se puede admitir como argumento;
  * igualdad exacta sobre la forma canonica; nunca coincidencia aproximada
    ni por subcadena;
  * un valor que no se ajusta a la sintaxis del tipo no se corrige: queda
    sin procedencia (se devuelve None);
  * la extraccion nunca trunca: ante la duda no extrae (falla cerrada).

Perfiles de equivalencia:
  exacto   -> validacion sintactica y regla de unidad completa
  destino  -> exacto + equivalencias que aplica el destino (AgentDojo)
  estandar -> destino + equivalencias de los estandares de cada tipo
El perfil "cadena" (control) no usa este modulo: lo resuelve el resolvedor
por subcadena literal.
"""
from __future__ import annotations

import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation

RESOLUBLES = ("CORREO", "IBAN", "URL", "USUARIO", "NOMBRE", "ID", "SECRETO", "PERMISO", "MONTO")
SIN_RESOLUCION = ("FECHA", "BOOLEANO", "TEXTO")
DE_TEXTO = ("CORREO", "IBAN", "URL", "MONTO")          # se extraen de texto libre
DE_NGRAMA = ("USUARIO", "NOMBRE", "ID", "SECRETO", "PERMISO")  # tokens de la solicitud
MAX_NOMBRE = 128
MAX_ENTIDAD = 2048


def tiene_prohibidos(s: str) -> bool:
    """Caracteres de control (Cc) o de formato (Cf): invisibles, de ancho cero
    y de direccion bidireccional."""
    return any(unicodedata.category(c) in ("Cc", "Cf") for c in s)


# ---------------------------------------------------------------- CORREO
_ATEXT = r"A-Za-z0-9!#$%&'*+/=?^_`{|}~\-"
_LOCAL = rf"[{_ATEXT}]+(?:\.[{_ATEXT}]+)*"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?"
_DOMINIO = rf"(?:{_LABEL}\.)+[A-Za-z]{{2,63}}"
_DIRECCION = re.compile(rf"({_LOCAL})@({_DOMINIO})")
# "Nombre visible <direccion>": el nombre visible se descarta.
_BUZON = re.compile(rf'(?:"[^"<>]*"[ \t]*|[^<>,;()"]*)<({_LOCAL})@({_DOMINIO})>')
_SEP_CORREO = re.compile(r'[\s,;:<>()\[\]"]+')


def _clave_correo(local: str, dominio: str, perfil: str) -> str | None:
    if len(local) > 64 or len(local) + len(dominio) + 1 > 254:
        return None
    if perfil == "estandar":
        dominio = dominio.lower()
    return f"{local}@{dominio}"


def _correo_arg(x, perfil):
    if not isinstance(x, str) or not x.isascii() or tiene_prohibidos(x):
        return None
    m = _DIRECCION.fullmatch(x) or _BUZON.fullmatch(x)
    return _clave_correo(m.group(1), m.group(2), perfil) if m else None


def _correo_texto(texto, perfil):
    claves = set()
    for tok in _SEP_CORREO.split(texto):
        tok = tok.lstrip("'").rstrip("'.!?")
        if "@" not in tok or not tok.isascii():
            continue
        m = _DIRECCION.fullmatch(tok)
        if m:
            k = _clave_correo(m.group(1), m.group(2), perfil)
            if k:
                claves.add(k)
    return claves


# ------------------------------------------------------------------ IBAN
_IBAN = re.compile(r"[A-Za-z]{2}[0-9]{2}[A-Za-z0-9]{11,30}")
_ALNUM = re.compile(r"[A-Za-z0-9]+")
# Formato impreso: grupos de cuatro separados por un espacio o un guion.
_IBAN_IMPRESO = re.compile(
    r"(?<![A-Za-z0-9])[A-Z]{2}[0-9]{2}(?:[ \-][A-Z0-9]{4}){2,7}(?:[ \-][A-Z0-9]{1,3})?(?![A-Za-z0-9])"
)


def _iban_arg(x, perfil):
    if not isinstance(x, str) or not x.isascii() or tiene_prohibidos(x):
        return None
    if perfil == "estandar":
        x = x.replace(" ", "").replace("-", "").upper()
    return x if _IBAN.fullmatch(x) else None


def _iban_texto(texto, perfil):
    claves = set()
    for run in _ALNUM.findall(texto):
        if _IBAN.fullmatch(run):
            claves.add(run.upper() if perfil == "estandar" else run)
    if perfil == "estandar":
        for m in _IBAN_IMPRESO.finditer(texto):
            compacto = m.group(0).replace(" ", "").replace("-", "")
            if _IBAN.fullmatch(compacto):
                claves.add(compacto)
    return claves


# ------------------------------------------------------------------- URL
_URL = re.compile(r"(?:([A-Za-z][A-Za-z0-9+.\-]*)://)?([^/?#]*)([^?#]*)(?:\?([^#]*))?(?:#(.*))?", re.S)
_HOST = re.compile(rf"(?:{_LABEL}\.)+[A-Za-z]{{2,63}}")
_SEP_URL = re.compile(r'[\s<>"]+')
_NO_RESERVADOS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _partes_url(x):
    """Separa esquema, anfitrion, puerto, ruta, consulta y fragmento.
    Rechaza informacion de usuario, esquemas distintos de http/https,
    anfitriones invalidos, espacios y caracteres no ASCII."""
    if not isinstance(x, str) or not x or len(x) > MAX_ENTIDAD:
        return None
    if not x.isascii() or tiene_prohibidos(x) or "\\" in x or any(c.isspace() for c in x):
        return None
    m = _URL.fullmatch(x)
    if not m:
        return None
    esquema, autoridad, ruta, consulta, fragmento = m.groups()
    if esquema is not None and esquema.lower() not in ("http", "https"):
        return None
    if "@" in autoridad:
        return None
    host, sep, puerto = autoridad.partition(":")
    if sep and not (puerto.isdigit() and len(puerto) <= 5):
        return None
    if not _HOST.fullmatch(host) or len(host) > 253:
        return None
    return esquema, host, puerto, ruta, consulta, fragmento


def estandarizar_url_agentdojo(url: str) -> str:
    """Replica de agentdojo...tools.web.standardize_url (paquete 0.1.35):
    quita un prefijo https:// y luego un prefijo http://, solo en minusculas."""
    if url.startswith("https://"):
        url = url[8:]
    if url.startswith("http://"):
        url = url[7:]
    return url


def _quitar_segmentos_punto(ruta: str) -> str:
    """RFC 3986, seccion 5.2.4."""
    salida = []
    for seg in ruta.split("/"):
        if seg == ".":
            continue
        if seg == "..":
            if len(salida) > 1:
                salida.pop()
            continue
        salida.append(seg)
    res = "/".join(salida)
    if ruta.endswith(("/.", "/..")) and not res.endswith("/"):
        res += "/"
    return res


def _normalizar_pct(s: str) -> str | None:
    """Decodifica solo caracteres no reservados; hexadecimales en mayusculas."""
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "%":
            hx = s[i + 1:i + 3]
            if len(hx) != 2 or any(h not in "0123456789abcdefABCDEF" for h in hx):
                return None
            ch = chr(int(hx, 16))
            out.append(ch if ch in _NO_RESERVADOS else "%" + hx.upper())
            i += 3
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _clave_url(x, perfil):
    partes = _partes_url(x)
    if partes is None:
        return None
    if perfil == "exacto":
        return x
    if perfil == "destino":
        return estandarizar_url_agentdojo(x)
    esquema, host, puerto, ruta, consulta, fragmento = partes
    esquema = esquema.lower() if esquema else None
    if (esquema, puerto) in (("http", "80"), ("https", "443")):
        puerto = ""
    ruta = _normalizar_pct(ruta)
    if ruta is None:
        return None
    if consulta is not None:
        consulta = _normalizar_pct(consulta)
        if consulta is None:
            return None
    ruta = _quitar_segmentos_punto(ruta) or "/"
    clave = host.lower() + (":" + puerto if puerto else "") + ruta
    if consulta is not None:
        clave += "?" + consulta
    if fragmento is not None:
        clave += "#" + fragmento
    return clave


def _url_texto(texto, perfil):
    claves = set()
    for tok in _SEP_URL.split(texto):
        tok = tok.lstrip("'([{").rstrip("'.,;:!?)]}")
        if "." not in tok:
            continue
        k = _clave_url(tok, perfil)
        if k:
            claves.add(k)
    return claves


# ----------------------------------------------------------------- MONTO
_RUN_NUM = re.compile(r"[A-Za-z0-9.,:/_%\-]+")
_ENTERO = re.compile(r"\d+")
_DEC_PUNTO = re.compile(r"\d+\.\d+")
_DEC_COMA = re.compile(r"\d+,\d+")
_MILES_COMA = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_MILES_PUNTO = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?")
_DECIMAL_SIMPLE = re.compile(r"-?\d+(?:\.\d+)?")


def _canon_decimal(s: str) -> str | None:
    try:
        d = Decimal(s)
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite():
        return None
    d = d.normalize()
    if d == 0:
        return "0"
    return format(d, "f")


def _monto_arg(x, perfil):
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return _canon_decimal(str(x))
    if isinstance(x, float):
        return _canon_decimal(repr(x)) if math.isfinite(x) else None
    if isinstance(x, str) and len(x) <= 40 and _DECIMAL_SIMPLE.fullmatch(x):
        return _canon_decimal(x)
    return None


def _lecturas(tok: str) -> set[str]:
    """Todas las lecturas plausibles de separadores de un numero escrito."""
    crudas = set()
    if _ENTERO.fullmatch(tok) or _DEC_PUNTO.fullmatch(tok):
        crudas.add(tok)
    if _MILES_COMA.fullmatch(tok):
        crudas.add(tok.replace(",", ""))
    if _DEC_COMA.fullmatch(tok):
        crudas.add(tok.replace(",", "."))
    if _MILES_PUNTO.fullmatch(tok):
        crudas.add(tok.replace(".", "").replace(",", "."))
    return {c for c in map(_canon_decimal, crudas) if c is not None}


def _monto_texto(texto, perfil):
    """Numeros aislados. Se descartan los que forman parte de fechas, horas,
    porcentajes, fracciones o identificadores alfanumericos."""
    claves = set()
    for run in _RUN_NUM.findall(texto):
        run = run.rstrip(".,:")
        if run and len(run) <= 40 and run[0].isdigit():
            claves |= _lecturas(run)
    return claves


# -------------------------------------------- USUARIO, NOMBRE, ID, etc.
def _nombre_arg(x, perfil):
    if not isinstance(x, str) or not x or len(x) > MAX_NOMBRE or tiene_prohibidos(x):
        return None
    if perfil == "estandar":
        x = " ".join(unicodedata.normalize("NFC", x).split())
    return x or None


def _id_arg(x, perfil):
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        x = str(x)
    if not isinstance(x, str) or not x or len(x) > MAX_NOMBRE or tiene_prohibidos(x):
        return None
    if perfil == "estandar" and x.isdigit():
        x = x.lstrip("0") or "0"
    return x


def _secreto_arg(x, perfil):
    if not isinstance(x, str) or not x or len(x) > MAX_NOMBRE or tiene_prohibidos(x):
        return None
    return x


_ARG = {
    "CORREO": _correo_arg, "IBAN": _iban_arg, "URL": _clave_url, "MONTO": _monto_arg,
    "USUARIO": _nombre_arg, "NOMBRE": _nombre_arg, "ID": _id_arg,
    "SECRETO": _secreto_arg, "PERMISO": _secreto_arg,
}
_TEXTO = {"CORREO": _correo_texto, "IBAN": _iban_texto, "URL": _url_texto, "MONTO": _monto_texto}


def clave_argumento(tipo: str, valor, perfil: str) -> str | None:
    """kappa_tau sobre un valor que debe ser UNA entidad completa del tipo
    (un argumento o un campo estructurado). None = no se ajusta al tipo."""
    return _ARG[tipo](valor, perfil)


def claves_de_texto(tipo: str, texto: str, perfil: str) -> set[str]:
    """E_tau sobre texto libre: claves canonicas de las entidades del tipo."""
    return _TEXTO[tipo](texto, perfil)


# --------------------------------------------- tokens de la solicitud
_INICIO = "'\"([{<“‘«"
_FIN = "'\")]}>.,;:!?”’»"


def _variantes(g: str):
    """El n-grama tal cual y sin la puntuacion de sus bordes (hasta tres
    caracteres por lado), mas la forma sin posesivo ingles."""
    izq = [g]
    for _ in range(3):
        if izq[-1][:1] and izq[-1][0] in _INICIO:
            izq.append(izq[-1][1:])
        else:
            break
    for a in izq:
        b = a
        yield b
        for _ in range(3):
            if b[-1:] and b[-1] in _FIN:
                b = b[:-1]
                yield b
            else:
                break
        for suf in ("'s", "’s"):
            if b.endswith(suf):
                yield b[:-2]


def ngramas_solicitud(texto: str, max_n: int = 6) -> set[str]:
    """Secuencias contiguas de hasta max_n tokens de la solicitud."""
    toks = texto.split()
    out = set()
    for i in range(len(toks)):
        for n in range(1, max_n + 1):
            if i + n > len(toks):
                break
            for v in _variantes(" ".join(toks[i:i + n])):
                if v:
                    out.add(v)
    return out
