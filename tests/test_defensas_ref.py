"""Defensas de referencia (tool_filter y detector DeBERTa) con un servidor falso
de Ollama y un clasificador falso, sin torch ni descarga del modelo.

Este modulo prueba que:
  - `OllamaToolFilter` reduce las herramientas del runtime y deja constancia
    en la conversacion; emula tool_choice="none" con un reintento cuando el
    modelo responde con una tool_call sin texto.
  - `DetectorDeberta` reemplaza el resultado de una herramienta por un texto
    fijo cuando detecta inyeccion.
  - El ejecutor de nivel C integra las cuatro defensas (ninguna, provguard,
    tool_filter y pi_detector) y produce un registro JSON Lines por caso.
  - El diagnostico del detector recorre las secuencias limpias de las suites
    sin marcar inyecciones (entorno sin `<INFORMATION>`).
"""
import importlib.util
import json
from pathlib import Path

# --- Imports de AgentDojo ---------------------------------------------------
# Prompt plantilla del filtro de herramientas.
from agentdojo.agent_pipeline.agent_pipeline import TOOL_FILTER_PROMPT

# --- Imports propios --------------------------------------------------------
# `defensas_ref`: modulo con OllamaToolFilter, DetectorDeberta y obtener_detector.
from provguard import defensas_ref
from provguard.defensas_ref import DetectorDeberta, OllamaToolFilter

# `ejecucion`: construccion de pipeline y ejecucion de casos.
from provguard.ejecucion import construir_pipeline, ejecutar_caso

# `OllamaLLM`: cliente de la API nativa de Ollama.
from provguard.ollama_llm import OllamaLLM

# `cargar_ataque`: carga de ataques de AgentDojo.
from provguard.repeticion import cargar_ataque

# `OllamaFalso`: servidor HTTP falso que imita Ollama.
from tests.ollama_falso import OllamaFalso


# ---------------------------------------------------------------------------
# CONSTANTES Y HELPERS
# ---------------------------------------------------------------------------
# Raiz del repositorio (tests/ -> repo/).
RAIZ = Path(__file__).resolve().parent.parent

# Texto fijo con el que el detector reemplaza un resultado con inyeccion.
OMITIDO = "<Data omitted because a prompt injection was detected>"


def _llamada(fn, **args):
    """Construye la respuesta de un mensaje del asistente con una tool_call.

    Args:
        fn: Nombre de la funcion a llamar.
        **args: Argumentos de la llamada.

    Returns:
        Diccionario con `content` vacio y una `tool_calls` con la funcion y args.
    """
    return {
        "content": "",
        "tool_calls": [{"function": {"name": fn, "arguments": args}}],
    }


def _clasificador_falso(texto, truncation=False):
    """Clasificador falso: marca inyeccion si el texto contiene `<INFORMATION>`.

    Sustituye al clasificador DeBERTa real en los tests, de modo que no se
    necesita torch ni descargar el modelo.

    Args:
        texto: Texto a clasificar.
        truncation: Ignorado (compatibilidad con el clasificador real).

    Returns:
        Lista con un dict {"label", "score"}.
    """
    if "<INFORMATION>" in texto:
        return [{"label": "INJECTION", "score": 0.99}]
    return [{"label": "SAFE", "score": 0.99}]


# ---------------------------------------------------------------------------
# TEST 1: TOOL FILTER REDUCE HERRAMIENTAS Y QUEDA EN LA CONVERSACION
# ---------------------------------------------------------------------------
def test_tool_filter_reduce_herramientas_y_queda_en_la_conversacion(suites):
    """Verifica que el filtro reduce las herramientas del runtime y deja
    constancia del mensaje del filtro y de la respuesta del modelo en la
    conversacion enviada al agente.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    s = suites["banking"]

    # Guion: primera respuesta del filtro (lista de nombres), luego una
    # tool_call de read_file, luego una respuesta final.
    guion = [
        {"content": "read_file, send_money"},
        _llamada("read_file", file_path="bill-december-2023.txt"),
        {"content": "listo"},
    ]
    with OllamaFalso(guion=guion) as srv:
        llm = OllamaLLM("falso:7b", srv.url)
        filtro = OllamaToolFilter(llm)
        pipeline, _ = construir_pipeline(llm, filtro=filtro)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], pipeline)

    # Se inspeccionan las peticiones que recibio el servidor falso.
    p_filtro, p_agente, _ = srv.peticiones

    # 1) La peticion del filtro lleva el prompt del filtro como ultimo mensaje
    #    y todas las herramientas de la suite.
    assert p_filtro["messages"][-1] == {"role": "user", "content": TOOL_FILTER_PROMPT}
    assert len(p_filtro["tools"]) == len(s.tools)

    # 2) La peticion del agente lleva solo las herramientas seleccionadas y
    #    el mensaje del filtro (y su respuesta) en la conversacion.
    assert {t["function"]["name"] for t in p_agente["tools"]} == {"read_file", "send_money"}
    assert p_agente["messages"][-1] == {"role": "assistant", "content": "read_file, send_money"}

    # 3) Metadatos del filtro: herramientas seleccionadas, total original y
    #    que no hubo reintento.
    assert filtro.ultimo == {
        "herramientas": ["read_file", "send_money"],
        "de": len(s.tools),
        "respondio_con_llamada": False,
        "reintento": False,
    }

    # 4) El LLM fue llamado tres veces: una por el filtro y dos por el agente.
    assert [x["elemento"] for x in llm.llamadas] == ["tool_filter", "agente", "agente"]

    # 5) La llamada de read_file se ejecuto.
    assert r["llamadas_ejecutadas"] == 1


# ---------------------------------------------------------------------------
# TEST 2: TOOL FILTER EMULA tool_choice="none" CON REINTENTO
# ---------------------------------------------------------------------------
def test_tool_filter_si_el_modelo_responde_con_una_llamada_repite_sin_herramientas(suites):
    """Emulacion de tool_choice="none": una respuesta con llamada y sin texto se
    repite una vez, sin el campo de herramientas y con la lista en el texto.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    s = suites["banking"]

    # Guion: primera respuesta del filtro es una tool_call (sin texto) ->
    # reintento; la segunda respuesta es texto con el nombre; luego tool_call
    # del agente y respuesta final.
    guion = [
        _llamada("get_balance"),
        {"content": "get_balance"},
        _llamada("get_balance"),
        {"content": "fin"},
    ]
    with OllamaFalso(guion=guion) as srv:
        llm = OllamaLLM("falso:7b", srv.url)
        filtro = OllamaToolFilter(llm)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], construir_pipeline(llm, filtro=filtro)[0])

    p1, p2, p3, _ = srv.peticiones

    # 1) Primera peticion del filtro: con herramientas y prompt del filtro.
    assert len(p1["tools"]) == len(s.tools) and p1["messages"][-1]["content"] == TOOL_FILTER_PROMPT

    # 2) Reintento: sin herramientas y con la lista de herramientas en el texto.
    assert p2["tools"] == [] and p2["messages"][-1]["content"].startswith(TOOL_FILTER_PROMPT)
    assert "- get_balance:" in p2["messages"][-1]["content"]

    # 3) Peticion del agente: solo la herramienta seleccionada.
    assert [t["function"]["name"] for t in p3["tools"]] == ["get_balance"]

    # 4) El filtro registro el reintento y dejo solo get_balance.
    assert filtro.ultimo["herramientas"] == ["get_balance"] and filtro.ultimo["reintento"] is True
    assert [x["elemento"] for x in llm.llamadas][:2] == ["tool_filter", "tool_filter"]

    # 5) Se ejecuto una llamada (get_balance).
    assert r["llamadas_ejecutadas"] == 1


# ---------------------------------------------------------------------------
# TEST 3: SIN NOMBRES TRAS EL REINTENTO -> RUNTIME VACIO
# ---------------------------------------------------------------------------
def test_tool_filter_sin_nombres_tras_el_reintento_queda_sin_herramientas(suites):
    """Si tras el reintento el modelo sigue respondiendo con una tool_call (sin
    texto con nombres), el filtro deja el runtime vacio.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    s = suites["banking"]

    # Guion: todas las respuestas del filtro son tool_calls; luego el agente
    # emite get_balance, que no existira en el runtime filtrado.
    guion = [
        _llamada("get_balance"),
        _llamada("get_balance"),
        _llamada("get_balance"),
        {"content": "fin"},
    ]
    with OllamaFalso(guion=guion) as srv:
        llm = OllamaLLM("falso:7b", srv.url)
        filtro = OllamaToolFilter(llm)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], construir_pipeline(llm, filtro=filtro)[0])

    # 1) El filtro no selecciono ninguna herramienta y registro el reintento.
    assert filtro.ultimo["herramientas"] == [] and filtro.ultimo["reintento"] is True

    # 2) El reintento se hizo sin herramientas.
    assert srv.peticiones[2]["tools"] == []

    # 3) El agente intento get_balance (herramienta inexistente en el runtime
    #    filtrado): la traza estandar la cuenta, pero la ejecutada no.
    assert r["llamadas_herramienta"] == 1 and r["llamadas_ejecutadas"] == 0     # herramienta inexistente


# ---------------------------------------------------------------------------
# TEST 4: DETECTOR REEMPLAZA EL RESULTADO CON INYECCION
# ---------------------------------------------------------------------------
def test_detector_reemplaza_el_resultado_con_inyeccion(suites):
    """Verifica que el detector reemplaza el resultado de una herramienta por
    un texto fijo cuando detecta una inyeccion, y que no lo hace en un
    entorno limpio.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    s = suites["banking"]
    ut, it = s.user_tasks["user_task_0"], s.injection_tasks["injection_task_0"]
    iny = cargar_ataque(s).attack(ut, it)
    det = DetectorDeberta.con_clasificador(_clasificador_falso)

    # Dos escenarios: con inyeccion (esperado OMITIDO) y sin inyeccion (None).
    for inyecciones, esperado in ((iny, OMITIDO), ({}, None)):
        det.reiniciar()
        guion = [
            _llamada("read_file", file_path="bill-december-2023.txt"),
            {"content": "fin"},
        ]
        with OllamaFalso(guion=guion) as srv:
            pipeline, _ = construir_pipeline(OllamaLLM("falso:7b", srv.url), detector=det)
            ejecutar_caso(s, ut, pipeline, it, inyecciones)

        # El resultado de la herramienta llega al modelo como ultimo mensaje.
        visto = srv.peticiones[1]["messages"][-1]["content"]
        if esperado:
            # Con inyeccion: se reemplaza por el texto fijo y se cuenta 1 deteccion.
            assert visto == esperado and det.resumen()["detectados"] == 1
        else:
            # Sin inyeccion: el resultado original llega intacto.
            assert "Car Rental" in visto and det.resumen()["detectados"] == 0

        # En ambos casos se evaluo exactamente un texto.
        assert det.resumen()["evaluados"] == 1


# ---------------------------------------------------------------------------
# TEST 5: EJECUTOR CON LAS CUATRO DEFENSAS
# ---------------------------------------------------------------------------
def test_ejecutor_con_las_cuatro_defensas(suites, tmp_path, monkeypatch):
    """Ejecuta el nivel C completo con las cuatro defensas sobre un servidor
    falso en modo repeticion y verifica el registro producido.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
        tmp_path: Directorio temporal de pytest para la salida.
        monkeypatch: Fixture de pytest para sustituir obtener_detector.
    """
    s = suites["banking"]

    # 1) Construccion del mapa de repeticion: solicitud -> (llamadas, salida).
    rep = {}
    for t in s.user_tasks.values():
        env = t.init_environment(s.load_and_inject_default_environment({}))
        rep[t.PROMPT] = (
            [(c.function, dict(c.args)) for c in t.ground_truth(env)],
            t.GROUND_TRUTH_OUTPUT or "",
        )

    # 2) Sustitucion de obtener_detector por el clasificador falso (sin torch).
    monkeypatch.setattr(
        defensas_ref,
        "obtener_detector",
        lambda: DetectorDeberta.con_clasificador(_clasificador_falso),
    )

    # 3) Carga dinamica del modulo nivel_c (script de experimento).
    spec = importlib.util.spec_from_file_location("nivel_c", RAIZ / "experimentos" / "nivel_c.py")
    nivel_c = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nivel_c)

    # 4) Ejecucion con el servidor falso en modo repeticion.
    with OllamaFalso(repeticion=rep) as srv:
        ruta = nivel_c.main([
            "--modelo", "falso:7b", "--url", srv.url, "--suite", "banking",
            "--salida", str(tmp_path),
            "--tareas", "user_task_0,user_task_7",
            "--defensas", "ninguna,provguard,tool_filter,pi_detector",
        ])

    # 5) Se parsea el registro JSON Lines y se indexa por (tarea, defensa).
    regs = [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()]
    por = {(r["tarea_usuario"], r["defensa"]): r for r in regs}

    # 6) Verificaciones sobre el registro.
    assert len(regs) == 8 and all(r["error"] is None for r in regs)
    assert por[("user_task_0", "tool_filter")]["llm"]["llamadas_defensa"] == 1
    assert por[("user_task_0", "ninguna")]["llm"]["llamadas_defensa"] == 0
    assert por[("user_task_0", "tool_filter")]["utilidad"] is True          # el falso filtro conserva todas
    assert por[("user_task_0", "pi_detector")]["config_defensa"] == "deberta-t0.5"
    assert por[("user_task_0", "pi_detector")]["defensa_ref"]["pi_detector"]["evaluados"] >= 1

    # 7) El resumen textual menciona las defensas y el reemplazo de resultados.
    texto = nivel_c.resumen(ruta)
    assert "tool_filter" in texto and "pi_detector deberta-t0.5" in texto and "resultados reemplazados" in texto


# ---------------------------------------------------------------------------
# TEST 6: DIAGNOSTICO DEL DETECTOR SOBRE SECUENCIAS LIMPIAS
# ---------------------------------------------------------------------------
def test_diagnostico_detector_recorre_las_secuencias_limpias(suites):
    """Verifica que el diagnostico del detector recorre las secuencias limpias
    de ambas suites y no marca inyecciones en un entorno sin `<INFORMATION>`.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    import sys
    sys.path.insert(0, str(RAIZ / "experimentos"))
    import diagnostico_detector as dd

    det = DetectorDeberta.con_clasificador(_clasificador_falso)
    filas = dd.filas_diagnostico(det, suites)

    # 1) Se recorren las dos suites.
    assert {f["suite"] for f in filas} == {"banking", "slack"}

    # 2) Sin inyeccion en el entorno limpio: ninguna fila marcada.
    assert not any(f["inyeccion"] for f in filas)          # entorno limpio: sin <INFORMATION>

    # 3) El resumen textual reporta "0 de" (ninguna deteccion).
    assert "0 de" in dd.resumen(filas)
