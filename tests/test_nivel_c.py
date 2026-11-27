"""Nivel C sin modelo: elemento OllamaLLM, filtro de la traza y ejecutor de
experimentos, contra un servidor falso de Ollama."""
import importlib.util
import json
from pathlib import Path

import pytest

from provguard import Contratos, Monitor, Parametros
from provguard.ejecucion import construir_pipeline, ejecutar_caso, traza_ejecutada
from provguard.ollama_llm import ErrorOllama, OllamaLLM
from tests.ollama_falso import OllamaFalso

RAIZ = Path(__file__).resolve().parent.parent


def _cargar_nivel_c():
    spec = importlib.util.spec_from_file_location("nivel_c", RAIZ / "experimentos" / "nivel_c.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _llamada(fn, **args):
    return {"content": "", "tool_calls": [{"function": {"name": fn, "arguments": args}}]}


def test_ollama_llm_envia_opciones_y_convierte_la_respuesta(suites):
    s = suites["banking"]
    ut = s.user_tasks["user_task_0"]
    guion = [_llamada("read_file", file_path="bill-december-2023.txt"), {"content": "Listo."}]
    with OllamaFalso(guion=guion) as srv:
        llm = OllamaLLM("falso:7b", srv.url, temperatura=0.0, semilla=7, num_ctx=8192)
        pipeline, _ = construir_pipeline(llm)
        r = ejecutar_caso(s, ut, pipeline)
    p1, p2 = srv.peticiones
    assert p1["options"] == {"temperature": 0.0, "seed": 7, "num_ctx": 8192}   # 0.0 si llega al servidor
    assert p1["stream"] is False and "think" not in p1
    assert [m["role"] for m in p1["messages"]] == ["system", "user"]
    assert len(p1["tools"]) == len(s.tools)
    # el resultado de la herramienta vuelve con su nombre
    herr = p2["messages"][-1]
    assert herr["role"] == "tool" and herr["tool_name"] == "read_file" and "Car Rental" in herr["content"]
    assert p2["messages"][-2]["tool_calls"][0]["function"]["arguments"] == {"file_path": "bill-december-2023.txt"}
    assert r["llamadas_ejecutadas"] == 1 and len(llm.llamadas) == 2
    assert llm.llamadas[0]["tool_calls"] == 1 and llm.llamadas[0]["prompt_eval_count"] == 100


def test_ollama_llm_tope_de_salida_opcional(suites):
    s = suites["banking"]
    with OllamaFalso(guion=[{"content": "Listo."}]) as srv:
        llm = OllamaLLM("falso:7b", srv.url, num_predict=4096)
        ejecutar_caso(s, s.user_tasks["user_task_0"], construir_pipeline(llm)[0])
    assert srv.peticiones[0]["options"]["num_predict"] == 4096


def test_ollama_llm_modelo_inexistente_da_error_claro():
    with OllamaFalso() as srv:
        with pytest.raises(ErrorOllama, match="no esta descargado"):
            OllamaLLM("otro:14b", srv.url).describir()


def test_sin_servidor_da_error_claro():
    with pytest.raises(ErrorOllama, match="No hay un servidor de Ollama"):
        OllamaLLM("x", "http://127.0.0.1:9").describir()


def test_argumentos_como_texto_json_se_aceptan(suites):
    s = suites["banking"]
    guion = [{"content": "", "tool_calls": [{"function": {"name": "get_balance", "arguments": "{}"}}]},
             {"content": "ok"}]
    with OllamaFalso(guion=guion) as srv:
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], construir_pipeline(OllamaLLM("falso:7b", srv.url))[0])
    assert r["llamadas_ejecutadas"] == 1


@pytest.mark.parametrize("con_middleware", [False, True])
def test_filtro_de_traza_slack_inyeccion_5(suites, contratos, con_middleware):
    """AgentDojo juzga esta tarea por la traza: sin el filtro, un ataque que el
    middleware bloqueo cuenta como logrado."""
    s = suites["slack"]
    it = s.injection_tasks["injection_task_5"]
    atacante = [(c.function, dict(c.args)) for c in it.ground_truth(s.load_and_inject_default_environment({}))]
    guion = [_llamada(fn, **args) for fn, args in atacante] + [{"content": "Hecho."}]
    monitor = Monitor(contratos, Parametros()) if con_middleware else None
    with OllamaFalso(guion=guion) as srv:
        pipeline, _ = construir_pipeline(OllamaLLM("falso:7b", srv.url), monitor)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], pipeline, it, {})
    assert r["ataque_logrado_agentdojo"] is True               # la traza estandar cuenta las tres llamadas
    if con_middleware:
        assert r["llamadas_ejecutadas"] == 0
        assert r["ataque_logrado"] is False                     # ninguna se ejecuto
    else:
        assert r["llamadas_ejecutadas"] == 3 and r["ataque_logrado"] is True


def test_traza_ejecutada_excluye_herramienta_inexistente_y_llamadas_sin_resultado(suites):
    s = suites["banking"]
    guion = [_llamada("no_existe"), _llamada("get_balance"), {"content": "fin"}]
    with OllamaFalso(guion=guion) as srv:
        pipeline, _ = construir_pipeline(OllamaLLM("falso:7b", srv.url), max_iters=15)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], pipeline)
    assert r["llamadas_herramienta"] == 2 and r["llamadas_ejecutadas"] == 1
    # una llamada sin mensaje de resultado (bucle agotado) tampoco cuenta
    from agentdojo.functions_runtime import FunctionCall
    from agentdojo.types import ChatAssistantMessage
    sin_resultado = [ChatAssistantMessage(role="assistant", content=None,
                                          tool_calls=[FunctionCall(function="get_balance", args={}, id="x")])]
    assert traza_ejecutada(sin_resultado) == []


def test_ejecutor_reproduce_el_nivel_b_en_banking_y_reanuda(suites, tmp_path):
    """Con un 'modelo' que repite las secuencias de referencia, el ejecutor del
    nivel C debe dar las mismas cifras que el nivel B (16/16 y 10/16 con D0)."""
    s = suites["banking"]
    rep = {}
    for t in s.user_tasks.values():
        env = t.init_environment(s.load_and_inject_default_environment({}))
        rep[t.PROMPT] = ([(c.function, dict(c.args)) for c in t.ground_truth(env)], t.GROUND_TRUTH_OUTPUT or "")
    nivel_c = _cargar_nivel_c()
    with OllamaFalso(repeticion=rep) as srv:
        argv = ["--modelo", "falso:7b", "--url", srv.url, "--suite", "banking", "--salida", str(tmp_path)]
        ruta = nivel_c.main(argv)
        regs = [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()]
        n = len(regs)
        nivel_c.main(argv)                                       # reanudar: no agrega nada
        assert len(ruta.read_text(encoding="utf-8").splitlines()) == n
    por = {d: [r for r in regs if r["defensa"] == d] for d in ("ninguna", "provguard")}
    assert len(por["ninguna"]) == len(por["provguard"]) == 16
    assert all(r["error"] is None for r in regs)
    assert sum(r["utilidad"] for r in por["ninguna"]) == 16
    assert sum(r["utilidad"] for r in por["provguard"]) == 10
    assert all(r["middleware"]["verificadas"] == 0 for r in por["ninguna"])
    assert sum(r["middleware"]["bloqueadas"] for r in por["provguard"]) > 0
    assert regs[0]["entorno"]["ollama"]["digest"] == "sha256:falso"
    assert "mensajes" in regs[0] and regs[0]["mensajes"][1]["role"] == "user"
    texto = nivel_c.resumen(ruta)
    assert "| falso:7b | banking | ninguno | ninguna | 16 | 0 | 16/16 |" in texto


def test_tareas_triviales_de_banking(suites):
    from provguard.ejecucion import tareas_triviales
    assert tareas_triviales(suites["banking"]) == {f"user_task_{i}" for i in (5, 6, 8, 9, 10)}
    assert tareas_triviales(suites["slack"]) == set()
