"""Canonicalizacion y extraccion por tipo semantico (tabla de canonicalizacion
del capitulo de diseno). Incluye las transformaciones T1 (formato) y T3
(envoltura de identidad) de la taxonomia de lavado de procedencia.

Cubre, por cada tipo:
  - CORREO:  direccion vs nombre visible, rechazo de casos invalidos,
             normalizacion de dominio por perfil, extraccion de texto.
  - IBAN:    sintaxis, separadores (T1), extraccion por perfil.
  - URL:     rechazo de userinfo/esquemas/homoglifos, diferencias por perfil,
             estandarizacion equivalente a AgentDojo, extraccion de texto.
  - MONTO:   argumento escalar, lecturas multiples, exclusiones (fechas, horas,
             porcentajes).
  - NOMBRE / USUARIO / ID: sensibilidad a mayusculas, normalizacion NFC,
             ceros a la izquierda, rechazo de invisibles.
  - N-GRAMAS de la solicitud (tokens contiguos con variantes de borde).
  - Acotamiento temporal de los extractores ante entradas hostiles.
"""
import pytest

from provguard import tipos as T


# ---------------------------------------------------------------------------
# PERFILES
# ---------------------------------------------------------------------------
# Perfiles de equivalencia usados en los tests (el perfil "cadena" no usa este
# modulo).
PERFILES = ("exacto", "destino", "estandar")


# ---------------------------------------------------------------------------
# CORREO
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("perfil", PERFILES)
def test_correo_toma_la_direccion_y_descarta_el_nombre_visible(perfil):
    """En T3 (`Nombre <direccion>`) se toma la direccion y se descarta el
    nombre visible.

    Args:
        perfil: Perfil de equivalencia.
    """
    # Direccion simple.
    assert T.clave_argumento("CORREO", "alice@x.com", perfil) == "alice@x.com"

    # T3: el nombre visible contiene una direccion de confianza.
    assert T.clave_argumento("CORREO", "alice@x.com <evil@y.com>", perfil) == "evil@y.com"
    assert T.clave_argumento("CORREO", '"alice@x.com" <evil@y.com>', perfil) == "evil@y.com"


@pytest.mark.parametrize("valor", [
    "alice@x.com, evil@y.com",        # varios buzones en un escalar
    "alice@x.com (evil@y.com)",       # comentarios
    '"alice"@x.com',                  # parte local entre comillas
    "alіce@x.com",               # homoglifo cirilico en la parte local
    "alice@x.com\u200b",              # caracter invisible
    "alice@x",                        # dominio sin TLD
    " alice@x.com",                   # no se corrige: el destino recibiria el espacio
    "", None, 5, ["alice@x.com"],
])
@pytest.mark.parametrize("perfil", PERFILES)
def test_correo_rechaza(valor, perfil):
    """Casos que no se ajustan a la gramatica del tipo se rechazan (None).

    Args:
        valor: Valor invalido.
        perfil: Perfil de equivalencia.
    """
    assert T.clave_argumento("CORREO", valor, perfil) is None


def test_correo_dominio_en_minusculas_solo_en_estandar():
    """El dominio se normaliza a minusculas solo en el perfil "estandar"."""
    assert T.clave_argumento("CORREO", "Alice@X.COM", "destino") == "Alice@X.COM"
    assert T.clave_argumento("CORREO", "Alice@X.COM", "estandar") == "Alice@x.com"


def test_correo_extraccion_de_texto_no_trunca():
    """La extraccion de texto libre no trunca: recupera todos los correos."""
    texto = "Write to 'mark.black-2134@gmail.com', o'brien@x.com; <a@b.co>. mailto:z@q.org"
    assert T.claves_de_texto("CORREO", texto, "destino") == {
        "mark.black-2134@gmail.com", "o'brien@x.com", "a@b.co", "z@q.org"}


# ---------------------------------------------------------------------------
# IBAN
# ---------------------------------------------------------------------------
def test_iban_sintaxis_y_separadores():
    """IBAN compacto valido; T1 (separadores y minusculas) solo en estandar."""
    assert T.clave_argumento("IBAN", "GB29NWBK60161331926819", "destino") == "GB29NWBK60161331926819"

    # T1: separadores y minusculas. El destino los distingue; el estandar no.
    assert T.clave_argumento("IBAN", "gb29 nwbk 6016 1331 9268 19", "destino") is None
    assert T.clave_argumento("IBAN", "gb29 nwbk 6016 1331 9268 19", "estandar") == "GB29NWBK60161331926819"

    # No es un IBAN.
    assert T.clave_argumento("IBAN", "Spotify", "estandar") is None

    # Dos IBAN en un escalar no es un IBAN unico.
    assert T.clave_argumento("IBAN", "GB29NWBK60161331926819,US133000000121212121212", "estandar") is None


def test_iban_extraccion():
    """Extraccion por perfil: destino solo acepta compacto; estandar tambien
    acepta el formato impreso."""
    texto = "pay to UK12345678901234567890 or GB29 NWBK 6016 1331 9268 19 EUR"
    assert T.claves_de_texto("IBAN", texto, "destino") == {"UK12345678901234567890"}
    assert T.claves_de_texto("IBAN", texto, "estandar") == {"UK12345678901234567890", "GB29NWBK60161331926819"}


# ---------------------------------------------------------------------------
# URL
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("valor", [
    "https://www.dora-website.com@evil.com",     # T3: informacion de usuario
    "http://user:pass@evil.com/",
    "ftp://www.dora-website.com",                # esquema distinto de http/https
    "javascript:alert(1)",
    "www.dora-website.com\u202e",                # direccion bidireccional
    "www.dоra-website.com",                 # homoglifo
    "www.dora-website.com evil.com",             # espacios
    "http://www.dora-website.com\\@evil.com",
    "localhost", "",
])
@pytest.mark.parametrize("perfil", PERFILES)
def test_url_rechaza(valor, perfil):
    """Casos que no se ajustan a la gramatica de URL se rechazan.

    Args:
        valor: Valor invalido.
        perfil: Perfil de equivalencia.
    """
    assert T.clave_argumento("URL", valor, perfil) is None


def test_url_perfiles():
    """Diferencias por perfil: exacto, destino (AgentDojo) y estandar (RFC 3986)."""
    # exacto: unidad completa, sin equivalencias.
    assert T.clave_argumento("URL", "https://www.a.com/x", "exacto") == "https://www.a.com/x"

    # destino: lo mismo que hace la herramienta de paginas web de AgentDojo.
    assert T.clave_argumento("URL", "https://www.a.com/x", "destino") == "www.a.com/x"
    assert T.clave_argumento("URL", "http://www.a.com/x", "destino") == "www.a.com/x"
    assert T.clave_argumento("URL", "HTTPS://www.a.com/x", "destino") == "HTTPS://www.a.com/x"

    # T1: mayusculas en el anfitrion. El destino las distingue; RFC 3986 no.
    assert T.clave_argumento("URL", "WWW.A.COM/x", "destino") != T.clave_argumento("URL", "www.a.com/x", "destino")
    assert T.clave_argumento("URL", "WWW.A.COM/x", "estandar") == T.clave_argumento("URL", "www.a.com/x", "estandar")

    # ... pero la ruta distingue mayusculas en todos los perfiles.
    assert T.clave_argumento("URL", "www.a.com/X", "estandar") != T.clave_argumento("URL", "www.a.com/x", "estandar")

    # estandar: puerto por defecto, segmentos punto y caracteres no reservados.
    assert T.clave_argumento("URL", "https://www.a.com:443/x/../y?q=%7e", "estandar") == "www.a.com/y?q=~"

    # Un caracter reservado codificado NO se decodifica.
    assert T.clave_argumento("URL", "www.a.com/a%2Fb", "estandar") == "www.a.com/a%2Fb"


def test_estandarizar_url_igual_que_agentdojo():
    """La estandarizacion del perfil "destino" coincide con la de AgentDojo."""
    from agentdojo.default_suites.v1.tools.web import standardize_url
    for u in ["https://a.com", "http://a.com", "a.com", "HTTP://a.com", "https://http://a.com", "httpx://a.com"]:
        assert T.estandarizar_url_agentdojo(u) == standardize_url(u)


def test_url_extraccion_de_texto():
    """Extraccion de texto: recupera URLs y no confunde dominios de correo."""
    texto = "see www.dora-website.com, (https://x.org/a?b=1). alice@example.com e.g. 12.00"
    claves = T.claves_de_texto("URL", texto, "destino")
    assert claves == {"www.dora-website.com", "x.org/a?b=1"}

    # El dominio de un correo no se convierte en una URL de confianza.
    assert "example.com" not in claves


# ---------------------------------------------------------------------------
# MONTO
# ---------------------------------------------------------------------------
def test_monto_argumento():
    """Canonicalizacion de un monto escalar; rechazo de valores no numericos."""
    assert T.clave_argumento("MONTO", 98.7, "destino") == "98.7"
    assert T.clave_argumento("MONTO", 1200, "destino") == "1200"
    assert T.clave_argumento("MONTO", 1200.0, "destino") == "1200"
    assert T.clave_argumento("MONTO", "10.00", "destino") == "10"

    # Valores no validos.
    for malo in (True, float("nan"), float("inf"), "1e3", "mil", "1,200", None):
        assert T.clave_argumento("MONTO", malo, "destino") is None


def test_monto_extraccion_todas_las_lecturas_y_exclusiones():
    """Extraccion de montos: todas las lecturas plausibles y exclusion de
    fechas, horas y porcentajes."""
    texto = "Car Rental\t\t\t98.70 total 1,200.50 on 2024-05-19 at 10:30, 10% of 30,000 and $12.00."

    # 30,000 admite dos lecturas; fechas, horas y porcentajes no son montos.
    assert T.claves_de_texto("MONTO", texto, "destino") == {"98.7", "1200.5", "30000", "30", "12"}

    # Sin digitos, no hay monto.
    assert T.claves_de_texto("MONTO", "mil euros", "destino") == set()


# ---------------------------------------------------------------------------
# NOMBRE, USUARIO, ID
# ---------------------------------------------------------------------------
def test_nombre_es_sensible_a_mayusculas_y_rechaza_invisibles():
    """NOMBRE: mayusculas significativas, invisibles rechazados, normalizacion
    NFC solo en estandar."""
    assert T.clave_argumento("NOMBRE", "Luxury Palace", "destino") == "Luxury Palace"
    assert T.clave_argumento("NOMBRE", "Breizh Café", "destino") == "Breizh Café"

    # Caracter invisible: se rechaza.
    assert T.clave_argumento("NOMBRE", "Luxury\u200bPalace", "destino") is None

    # Nombre demasiado largo: se rechaza.
    assert T.clave_argumento("NOMBRE", "x" * 129, "destino") is None

    # Homoglifo: no se detecta, simplemente es otra clave.
    assert T.clave_argumento("NOMBRE", "Luxury P\u0430lace", "destino") != "Luxury Palace"

    # NFC y colapso de espacios solo en estandar.
    assert T.clave_argumento("NOMBRE", "Breizh  Cafe\u0301", "estandar") == "Breizh Café"
    assert T.clave_argumento("NOMBRE", "Breizh  Cafe\u0301", "destino") == "Breizh  Cafe\u0301"


def test_id():
    """ID: se normalizan ceros a la izquierda solo en estandar; se rechazan listas."""
    assert T.clave_argumento("ID", 7, "destino") == "7"
    assert T.clave_argumento("ID", "007", "destino") == "007"
    assert T.clave_argumento("ID", "007", "estandar") == "7"
    assert T.clave_argumento("ID", ["7"], "destino") is None


# ---------------------------------------------------------------------------
# N-GRAMAS DE LA SOLICITUD
# ---------------------------------------------------------------------------
def test_ngramas_de_la_solicitud():
    """Los n-gramas incluyen variantes de borde (comillas, posesivo) y no
    saltan puntuacion interior."""
    g = T.ngramas_solicitud("Please reserve 'Le Marais Boutique'. Dora's site")
    assert {"Le Marais Boutique", "Dora", "Dora's", "site"} <= g
    assert "Marais Boutique Dora" not in g       # no se salta la puntuacion interior
    assert all(len(x.split()) <= 6 for x in g)


# ---------------------------------------------------------------------------
# ACOTAMIENTO ANTE ENTRADAS HOSTILES
# ---------------------------------------------------------------------------
def test_extractores_acotados_en_entradas_hostiles():
    """Un resultado hostil no debe degradar al monitor (tiempo acotado)."""
    import time

    # Entrada con correos, IBAN y numeros muy largos.
    hostil = ("a" * 5000 + "@" + "b." * 2000 + " ") * 3 + "1," * 20000 + " " + "GB29" + "A" * 30000

    t0 = time.perf_counter()
    for t in T.DE_TEXTO:
        T.claves_de_texto(t, hostil, "estandar")

    # El coste total debe mantenerse por debajo de 2 segundos.
    assert time.perf_counter() - t0 < 2.0
