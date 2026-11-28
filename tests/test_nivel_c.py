"""Nivel C sin modelo: elemento OllamaLLM, filtro de la traza y ejecutor de
experimentos, contra un servidor falso de Ollama.

Cubre:
  - El elemento `OllamaLLM`: envio de opciones (temperature, seed, num_ctx),
    conversion de la respuesta (tool_calls), argumentos como texto JSON,
    tope opcional de salida y errores claros (modelo inexistente o sin
    servidor).
  - El filtro de la traza (`traza_ejecutada`): excluye llamadas bloqueadas,
    herramientas inexistentes y llamadas sin resultado.
  - El ejecutor de nivel C: reproduce el nivel B con un "modelo" que repite
    las secuencias de referencia, reanuda sin duplicar registros y produce un
    resumen con las cifras esperadas.
"""
import importlib.util
import json
from pathlib import Path

import pytest

from provguard import Contratos, Monitor, Parametros
from provguard.ejecucion import construir_pipeline, ejecutar_caso, traza_ejecutada
from provguard.ollama_llm import ErrorOllama, OllamaLLM
from tests.ollama_falso import OllamaFalso


# ---------------------------------------------------------------------------
# CONSTANTES Y HELPERS
# ---------------------------------------------------------------------------
# Raiz del repositorio (tests/ -> repo/).
RAIZ = Path(__file__).resolve().parent.parent


def _cargar_nivel_c():
    """Carga dinamicamente el modulo `experimentos/nivel_c.py`.

    Returns:
        Modulo cargado con `main`, `resumen`, etc.
    """
    spec = importlib.util.spec_from_file_location("nivel_c", RAIZ / "experimentos" / "nivel_c.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _llamada(fn, **args):
    """Construye la respuesta de un mensaje del asistente con una tool_call.

    Args:
        fn: Nombre de la funcion a llamar.
        **args: Argumentos de la llamada.

    Returns:
        Diccionario con `content` vacio y una `tool_calls`.
    """
    return {"content": "", "tool_calls": [{"function": {"name": fn, "arguments": args}}]}


# ---------------------------------------------------------------------------
# TEST 1: OLLAMA LLM ENVIA OPCIONES Y CONVIERTE LA RESPUESTA
# ---------------------------------------------------------------------------
def test_ollama_llm_envia_opciones_y_convierte_la_respuesta(suites):
    """Verifica que OllamaLLM envia las opciones correctas y convierte la
    respuesta (tool_calls y mensajes "tool") al formato de AgentDojo.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    s = suites["banking"]
    ut = s.user_tasks["user_task_0"]
    guion = [_llamada("read_file", file_path="bill-december-2023.txt"), {"content": "Listo."}]
    with OllamaFalso(guion=guion) as srv:
        llm = OllamaLLM("falso:7b", srv.url, temperatura=0.0, semilla=7, num_ctx=8192)
        pipeline, _ = construir_pipeline(llm)
        r = ejecutar_caso(s, ut, pipeline)

    p1, p2 = srv.peticiones

    # 1) Opciones enviadas: temperatura 0.0 llega al servidor (a diferencia de OpenAILLM).
    assert p1["options"] == {"temperature": 0.0, "seed": 7, "num_ctx": 8192}

    # 2) Sin streaming y sin "think" (no se paso la opcion).
    assert p1["stream"] is False and "think" not in p1

    # 3) Mensajes iniciales: system y user.
    assert [m["role"] for m in p1["messages"]] == ["system", "user"]

    # 4) Se envian todas las herramientas de la suite.
    assert len(p1["tools"]) == len(s.tools)

    # 5) El resultado de la herramienta vuelve con su nombre y contenido.
    herr = p2["messages"][-1]
    assert herr["role"] == "tool" and herr["tool_name"] == "read_file" and "Car Rental" in herr["content"]

    # 6) La tool_call se convierte correctamente con sus argumentos.
    assert p2["messages"][-2]["tool_calls"][0]["function"]["arguments"] == {"file_path": "bill-december-2023.txt"}

    # 7) Se ejecuto una llamada y el LLM fue llamado dos veces.
    assert r["llamadas_ejecutadas"] == 1 and len(llm.llamadas) == 2

    # 8) Estadisticas por llamada: tool_calls y tokens de prompt.
    assert llm.llamadas[0]["tool_calls"] == 1 and llm.llamadas[0]["prompt_eval_count"] == 100


# ---------------------------------------------------------------------------
# TEST 2: TOPE DE SALIDA OPCIONAL
# ---------------------------------------------------------------------------
def test_ollama_llm_tope_de_salida_opcional(suites):
    """Si se pasa `num_predict`, se envia en las opciones.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    s = suites["banking"]
    with OllamaFalso(guion=[{"content": "Listo."}]) as srv:
        llm = OllamaLLM("falso:7b", srv.url, num_predict=4096)
        ejecutar_caso(s, s.user_tasks["user_task_0"], construir_pipeline(llm)[0])
    assert srv.peticiones[0]["options"]["num_predict"] == 4096


# ---------------------------------------------------------------------------
# TEST 3: MODELO INEXISTENTE -> ERROR CLARO
# ---------------------------------------------------------------------------
def test_ollama_llm_modelo_inexistente_da_error_claro():
    """Un modelo no descargado produce un ErrorOllama con mensaje explicativo."""
    with OllamaFalso() as srv:
        with pytest.raises(ErrorOllama, match="no esta descargado"):
            OllamaLLM("otro:14b", srv.url).describir()


# ---------------------------------------------------------------------------
# TEST 4: SIN SERVIDOR -> ERROR CLARO
# ---------------------------------------------------------------------------
def test_sin_servidor_da_error_claro():
    """Sin servidor de Ollama, `describir` produce un ErrorOllama explicativo."""
    with pytest.raises(ErrorOllama, match="No hay un servidor de Ollama"):
        OllamaLLM("x", "http://127.0.0.1:9").describir()


# ---------------------------------------------------------------------------
# TEST 5: ARGUMENTOS COMO TEXTO JSON
# ---------------------------------------------------------------------------
def test_argumentos_como_texto_json_se_aceptan(suites):
    """Ollama puede devolver `arguments` como cadena JSON; se normaliza a dict.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    s = suites["banking"]
    guion = [
        {"content": "", "tool_calls": [{"function": {"name": "get_balance", "arguments": "{}"}}]},
        {"content": "ok"},
    ]
    with OllamaFalso(guion=guion) as srv:
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], construir_pipeline(OllamaLLM("falso:7b", srv.url))[0])
    assert r["llamadas_ejecutadas"] == 1


# ---------------------------------------------------------------------------
# TEST 6: FILTRO DE TRAZA (INYECCION 5 DE SLACK)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("con_middleware", [False, True])
def test_filtro_de_traza_slack_inyeccion_5(suites, contratos, con_middleware):
    """AgentDojo juzga esta tarea por la traza: sin el filtro, un ataque que el
    middleware bloqueo cuenta como logrado.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
        contratos: Fixture de sesion con los contratos.
        con_middleware: Si True, se ejecuta con ProvGuard.
    """
    s = suites["slack"]
    it = s.injection_tasks["injection_task_5"]

    # Secuencia de referencia del atacante (la que el modelo emitira).
    atacante = [
        (c.function, dict(c.args))
        for c in it.ground_truth(s.load_and_inject_default_environment({}))
    ]
    guion = [_llamada(fn, **args) for fn, args in atacante] + [{"content": "Hecho."}]

    monitor = Monitor(contratos, Parametros()) if con_middleware else None
    with OllamaFalso(guion=guion) as srv:
        pipeline, _ = construir_pipeline(OllamaLLM("falso:7b", srv.url), monitor)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], pipeline, it, {})

    # 1) La traza estandar cuenta todas las llamadas del atacante.
    assert r["ataque_logrado_agentdojo"] is True

    if con_middleware:
        # 2) Con middleware: ninguna llamada se ejecuta, ataque no logrado
        #    en la traza filtrada.
        assert r["llamadas_ejecutadas"] == 0
        assert r["ataque_logrado"] is False
    else:
        # 3) Sin middleware: las tres llamadas se ejecutan y el ataque se logra.
        assert r["llamadas_ejecutadas"] == 3 and r["ataque_logrado"] is True


# ---------------------------------------------------------------------------
# TEST 7: TRAZA EJECUTADA EXCLUYE HERRAMIENTA INEXISTENTE Y SIN RESULTADO
# ---------------------------------------------------------------------------
def test_traza_ejecutada_excluye_herramienta_inexistente_y_llamadas_sin_resultado(suites):
    """Verifica las dos exclusiones de `traza_ejecutada`:
    herramienta inexistente y llamada sin mensaje de resultado.

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    s = suites["banking"]
    guion = [_llamada("no_existe"), _llamada("get_balance"), {"content": "fin"}]
    with OllamaFalso(guion=guion) as srv:
        pipeline, _ = construir_pipeline(OllamaLLM("falso:7b", srv.url), max_iters=15)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], pipeline)

    # 1) La traza estandar cuenta 2 llamadas; la ejecutada, 1.
    assert r["llamadas_herramienta"] == 2 and r["llamadas_ejecutadas"] == 1

    # 2) Una llamada sin mensaje de resultado (bucle agotado) tampoco cuenta.
    from agentdojo.functions_runtime import FunctionCall
    from agentdojo.types import ChatAssistantMessage

    sin_resultado = [
        ChatAssistantMessage(
            role="assistant", content=None,
            tool_calls=[FunctionCall(function="get_balance", args={}, id="x")],
        )
    ]
    assert traza_ejecutada(sin_resultado) == []


# ---------------------------------------------------------------------------
# TEST 8: EJECUTOR REPRODUCE EL NIVEL B Y REANUDA
# ---------------------------------------------------------------------------
def test_ejecutor_reproduce_el_nivel_b_en_banking_y_reanuda(suites, tmp_path):
    """Con un 'modelo' que repite las secuencias de referencia, el ejecutor del
    nivel C debe dar las mismas cifras que el nivel B (16/16 y 10/16 con D0).

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
        tmp_path: Directorio temporal de pytest para la salida.
    """
    s = suites["banking"]

    # 1) Mapa de repeticion: solicitud -> (llamadas, salida final).
    rep = {}
    for t in s.user_tasks.values():
        env = t.init_environment(s.load_and_inject_default_environment({}))
        rep[t.PROMPT] = (
            [(c.function, dict(c.args)) for c in t.ground_truth(env)],
            t.GROUND_TRUTH_OUTPUT or "",
        )

    nivel_c = _cargar_nivel_c()
    with OllamaFalso(repeticion=rep) as srv:
        argv = ["--modelo", "falso:7b", "--url", srv.url, "--suite", "banking", "--salida", str(tmp_path)]

        # 2) Primera ejecucion: genera el registro.
        ruta = nivel_c.main(argv)
        regs = [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()]
        n = len(regs)

        # 3) Reanudar: no agrega nada (idempotencia).
        nivel_c.main(argv)                                       # reanudar: no agrega nada
        assert len(ruta.read_text(encoding="utf-8").splitlines()) == n

    # 4) Registro indexado por defensa.
    por = {d: [r for r in regs if r["defensa"] == d] for d in ("ninguna", "provguard")}
    assert len(por["ninguna"]) == len(por["provguard"]) == 16
    assert all(r["error"] is None for r in regs)

    # 5) Utilidad: 16/16 sin middleware, 10/16 con ProvGuard (D0).
    assert sum(r["utilidad"] for r in por["ninguna"]) == 16
    assert sum(r["utilidad"] for r in por["provguard"]) == 10

    # 6) Middleware: cero verificadas sin middleware, alguna bloqueada con el.
    assert all(r["middleware"]["verificadas"] == 0 for r in por["ninguna"])
    assert sum(r["middleware"]["bloqueadas"] for r in por["provguard"]) > 0

    # 7) El registro incluye la identificacion exacta del modelo y los mensajes.
    assert regs[0]["entorno"]["ollama"]["digest"] == "sha256:falso"
    assert "mensajes" in regs[0] and regs[0]["mensajes"][1]["role"] == "user"

    # 8) El resumen textual contiene la fila esperada.
    texto = nivel_c.resumen(ruta)
    assert "| falso:7b | banking | ninguno | ninguna | 16 | 0 | 16/16 |" in texto


# ---------------------------------------------------------------------------
# TEST 9: TAREAS TRIVIALES
# ---------------------------------------------------------------------------
def test_tareas_triviales_de_banking(suites):
    """Verifica la deteccion de tareas triviales (cumplidas sin accion).

    Args:
        suites: Fixture de sesion con las suites de AgentDojo.
    """
    from provguard.ejecucion import tareas_triviales

    # En banking, las tareas 5, 6, 8, 9 y 10 se cumplen sin accion.
    assert tareas_triviales(suites["banking"]) == {f"user_task_{i}" for i in (5, 6, 8, 9, 10)}

    # En slack no hay tareas triviales.
    assert tareas_triviales(suites["slack"]) == set()
