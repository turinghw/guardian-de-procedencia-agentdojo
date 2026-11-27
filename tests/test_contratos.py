"""Las cuatro comprobaciones de consistencia de los contratos (verificacion
del diseno), ejecutadas contra los esquemas reales de AgentDojo v1.2.2."""
import copy
from pathlib import Path

import pytest
import yaml

from provguard import Contratos
from provguard.contratos import DIR_CONTRATOS, ErrorContrato


@pytest.fixture(scope="module")
def entorno(suites):
    funciones = sorted({f.name for s in suites.values() for f in s.tools})
    esquemas = {f.name: list(f.parameters.model_json_schema().get("properties", {}))
                for s in suites.values() for f in s.tools}
    return funciones, esquemas


def _documentos():
    ent = yaml.safe_load((DIR_CONTRATOS / "entrada.yaml").read_text(encoding="utf-8"))
    sal = yaml.safe_load((DIR_CONTRATOS / "salida.yaml").read_text(encoding="utf-8"))
    return ent, sal


def test_tamano_del_catalogo(contratos, entorno):
    funciones, _ = entorno
    r = contratos.resumen()
    assert len(funciones) == 69
    assert r["herramientas_con_contrato_de_entrada"] == 25      # 24 con efecto + get_webpage
    assert r["argumentos"] == 67
    assert r["funciones_con_contrato_de_salida"] == 69
    assert r["tipos_de_objeto"] == 14


def test_1_cobertura(contratos, entorno):
    funciones, _ = entorno
    assert contratos.comprobar_cobertura(funciones) == []
    assert set(contratos.salida) == set(funciones)             # tampoco sobran


def test_2_completitud(contratos, entorno):
    _, esquemas = entorno
    assert contratos.comprobar_completitud(esquemas) == []


@pytest.mark.parametrize("perfil", ["entorno", "estricto"])
def test_3_no_promocion_en_D0(contratos, perfil):
    assert contratos.comprobar_no_promocion(perfil, "D0") == []


def test_3b_la_lectura_dirigida_si_promueve(contratos):
    """Hallazgo: con D1 un valor admitido como NOM se escribe en un campo que
    luego se lee como REG (reinsercion por escritura, familia R1)."""
    v = contratos.comprobar_no_promocion("entorno", "D1")
    assert any(x.startswith("send_money.recipient") for x in v)
    assert len(v) > 0


def test_4_tipos_con_extractor_y_canonicalizador(contratos):
    assert contratos.comprobar_tipos() == []


# --- La regla de no promocion detecta defectos sembrados -------------------
MUTACIONES = [
    ("cuerpo de un correo como REG", ("objetos", "O1", "campos", "body", "etiqueta")),
    ("asunto de una transaccion como REG", ("objetos", "O5", "campos", "subject", "etiqueta")),
    ("contenido de un archivo como REG", ("objetos", "O3", "campos", "content", "etiqueta")),
]


@pytest.mark.parametrize("nombre,ruta", MUTACIONES, ids=[m[0] for m in MUTACIONES])
def test_no_promocion_detecta_etiquetas_indebidas(nombre, ruta):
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
    etiqueta TER; con la etiqueta del anexo la comprobacion falla."""
    ent, sal = _documentos()
    sal = copy.deepcopy(sal)
    sal["funciones"]["get_user_info"] = {"objeto": "O13"}       # como en el anexo: REG
    v = Contratos(ent, sal).comprobar_no_promocion("entorno", "D0")
    assert len(v) == 4 and all(x.startswith("update_user_info.") for x in v)


# --- Validacion al cargar ---------------------------------------------------
def test_un_argumento_de_autoridad_exige_umbral():
    ent, sal = _documentos()
    ent = copy.deepcopy(ent)
    del ent["herramientas"]["send_money"]["args"]["recipient"]["min"]
    with pytest.raises(ErrorContrato):
        Contratos(ent, sal)


def test_los_contratos_no_dependen_de_la_lista_de_vectores():
    """R6: los contratos se derivan de la semantica de cada herramienta."""
    for f in ("entrada.yaml", "salida.yaml"):
        assert "injection" not in (Path(DIR_CONTRATOS) / f).read_text(encoding="utf-8").lower()
