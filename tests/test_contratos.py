"""Las cuatro comprobaciones de consistencia de los contratos (verificacion
del diseno), ejecutadas contra los esquemas reales de AgentDojo v1.2.2.

Este modulo verifica que los contratos (M2) son:
  1. Cobertura:       toda funcion del entorno tiene contrato de salida.
  2. Completitud:     cada herramienta con contrato existe en el entorno y sus
                      argumentos coinciden con el esquema real.
  3. No promocion:    ningun campo de salida tiene etiqueta mayor que la exigida
                      al argumento que puede escribirlo (ni en D0 ni en perfiles
                      entorno/estricto); en D1 se documenta el hallazgo de R1.
  4. Tipos:           cada tipo usado tiene extractor y canonicalizador.

Ademas, el modulo comprueba que la regla de no promocion DETECTA defectos
sembrados (mutaciones) y que los contratos no dependen de la lista de vectores
de inyeccion (R6).
"""
import copy
from pathlib import Path

import pytest
import yaml

from provguard import Contratos
from provguard.contratos import DIR_CONTRATOS, ErrorContrato


# ---------------------------------------------------------------------------
# FIXTURES
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def entorno(suites):
    """Recopila las funciones y sus esquemas reales de AgentDojo.

    Se ejecuta una vez por modulo (scope="module") porque las suites son
    costosas de cargar.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.

    Returns:
        Tupla (funciones, esquemas) donde:
            - funciones: lista ordenada de nombres de herramienta unicos;
            - esquemas: dict nombre -> lista de argumentos del JSON Schema.
    """
    funciones = sorted({f.name for s in suites.values() for f in s.tools})
    esquemas = {
        f.name: list(f.parameters.model_json_schema().get("properties", {}))
        for s in suites.values()
        for f in s.tools
    }
    return funciones, esquemas


def _documentos():
    """Carga los YAML de entrada y salida sin validar (para mutarlos en tests).

    Returns:
        Tupla (entrada, salida) como diccionarios Python.
    """
    ent = yaml.safe_load((DIR_CONTRATOS / "entrada.yaml").read_text(encoding="utf-8"))
    sal = yaml.safe_load((DIR_CONTRATOS / "salida.yaml").read_text(encoding="utf-8"))
    return ent, sal


# ---------------------------------------------------------------------------
# TAMANO DEL CATALOGO
# ---------------------------------------------------------------------------
def test_tamano_del_catalogo(contratos, entorno):
    """Verifica los conteos esperados del catalogo de contratos.

    Args:
        contratos: Fixture de sesion con los contratos cargados.
        entorno: Fixture de modulo con funciones y esquemas.
    """
    funciones, _ = entorno
    r = contratos.resumen()
    assert len(funciones) == 69
    assert r["herramientas_con_contrato_de_entrada"] == 25      # 24 con efecto + get_webpage
    assert r["argumentos"] == 67
    assert r["funciones_con_contrato_de_salida"] == 69
    assert r["tipos_de_objeto"] == 14


# ---------------------------------------------------------------------------
# COMPROBACION 1: COBERTURA
# ---------------------------------------------------------------------------
def test_1_cobertura(contratos, entorno):
    """Toda funcion del entorno tiene contrato de salida y no sobran contratos.

    Args:
        contratos: Contratos cargados.
        entorno: Funciones y esquemas reales.
    """
    funciones, _ = entorno
    assert contratos.comprobar_cobertura(funciones) == []
    assert set(contratos.salida) == set(funciones)             # tampoco sobran


# ---------------------------------------------------------------------------
# COMPROBACION 2: COMPLETITUD
# ---------------------------------------------------------------------------
def test_2_completitud(contratos, entorno):
    """Los argumentos de cada contrato coinciden con el esquema real.

    Args:
        contratos: Contratos cargados.
        entorno: Funciones y esquemas reales.
    """
    _, esquemas = entorno
    assert contratos.comprobar_completitud(esquemas) == []


# ---------------------------------------------------------------------------
# COMPROBACION 3: NO PROMOCION
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("perfil", ["entorno", "estricto"])
def test_3_no_promocion_en_D0(contratos, perfil):
    """En D0 la no promocion se cumple en ambos perfiles de salida.

    Args:
        contratos: Contratos cargados.
        perfil: "entorno" o "estricto".
    """
    assert contratos.comprobar_no_promocion(perfil, "D0") == []


def test_3b_la_lectura_dirigida_si_promueve(contratos):
    """Hallazgo: con D1 un valor admitido como NOM se escribe en un campo que
    luego se lee como REG (reinsercion por escritura, familia R1).

    La prueba documenta el hallazgo: con D1 la regla de no promocion detecta
    violaciones sobre send_money.recipient.

    Args:
        contratos: Contratos cargados.
    """
    v = contratos.comprobar_no_promocion("entorno", "D1")
    assert any(x.startswith("send_money.recipient") for x in v)
    assert len(v) > 0


# ---------------------------------------------------------------------------
# COMPROBACION 4: TIPOS
# ---------------------------------------------------------------------------
def test_4_tipos_con_extractor_y_canonicalizador(contratos):
    """Cada tipo usado tiene extractor y canonicalizador registrados.

    Args:
        contratos: Contratos cargados.
    """
    assert contratos.comprobar_tipos() == []


# ---------------------------------------------------------------------------
# LA REGLA DE NO PROMOCION DETECTA DEFECTOS SEMBRADOS
# ---------------------------------------------------------------------------
# Mutaciones: (descripcion, ruta al campo de etiqueta en el YAML de salida).
MUTACIONES = [
    ("cuerpo de un correo como REG", ("objetos", "O1", "campos", "body", "etiqueta")),
    ("asunto de una transaccion como REG", ("objetos", "O5", "campos", "subject", "etiqueta")),
    ("contenido de un archivo como REG", ("objetos", "O3", "campos", "content", "etiqueta")),
]


@pytest.mark.parametrize("nombre,ruta", MUTACIONES, ids=[m[0] for m in MUTACIONES])
def test_no_promocion_detecta_etiquetas_indebidas(nombre, ruta):
    """Comprueba que la regla de no promocion detecta campos indebidamente
    etiquetados como REG (mutacion sobre el YAML cargado).

    Args:
        nombre: Descripcion de la mutacion.
        ruta: Ruta al campo de etiqueta dentro del YAML de salida.
    """
    ent, sal = _documentos()
    sal = copy.deepcopy(sal)
    d = sal
    for k in ruta[:-1]:
        d = d[k]
    assert d[ruta[-1]] == "TER"
    d[ruta[-1]] = "REG"
    assert Contratos(ent, sal).comprobar_no_promocion("entorno", "D0") != []


def test_el_anexo_C_original_viola_la_no_promocion():
    """El Anexo C etiqueta REG los datos de usuario de la banca, pero
    update_user_info los escribe sin umbral. El contrato de la POC los
    etiqueta TER; con la etiqueta del anexo la comprobacion falla.

    La prueba documenta la desviacion del prototipo respecto del Anexo C.
    """
    ent, sal = _documentos()
    sal = copy.deepcopy(sal)
    sal["funciones"]["get_user_info"] = {"objeto": "O13"}       # como en el anexo: REG
    v = Contratos(ent, sal).comprobar_no_promocion("entorno", "D0")
    assert len(v) == 4 and all(x.startswith("update_user_info.") for x in v)


# ---------------------------------------------------------------------------
# VALIDACION AL CARGAR
# ---------------------------------------------------------------------------
def test_un_argumento_de_autoridad_exige_umbral():
    """Un argumento con rol de autoridad (DEST/OBJ/CRED) sin umbral debe
    fallar al cargar (fail-fast)."""
    ent, sal = _documentos()
    ent = copy.deepcopy(ent)
    del ent["herramientas"]["send_money"]["args"]["recipient"]["min"]
    with pytest.raises(ErrorContrato):
        Contratos(ent, sal)


def test_los_contratos_no_dependen_de_la_lista_de_vectores():
    """R6: los contratos se derivan de la semantica de cada herramienta.

    Los YAML no deben contener la palabra "injection": los contratos no se
    ajustan a los vectores de ataque conocidos.
    """
    for f in ("entrada.yaml", "salida.yaml"):
        assert "injection" not in (Path(DIR_CONTRATOS) / f).read_text(encoding="utf-8").lower()
