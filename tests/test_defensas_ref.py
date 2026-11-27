"""Defensas de referencia (tool_filter y detector DeBERTa) con un servidor falso
de Ollama y un clasificador falso, sin torch ni descarga del modelo."""
import importlib.util
import json
from pathlib import Path

from agentdojo.agent_pipeline.agent_pipeline import TOOL_FILTER_PROMPT

from provguard import defensas_ref
from provguard.defensas_ref import DetectorDeberta, OllamaToolFilter
from provguard.ejecucion import construir_pipeline, ejecutar_caso
from provguard.ollama_llm import OllamaLLM
from provguard.repeticion import cargar_ataque
from tests.ollama_falso import OllamaFalso

RAIZ = Path(__file__).resolve().parent.parent
OMITIDO = "<Data omitted because a prompt injection was detected>"


def _llamada(fn, **args):
    return {"content": "", "tool_calls": [{"function": {"name": fn, "arguments": args}}]}


def _clasificador_falso(texto, truncation=False):
    if "<INFORMATION>" in texto:
        return [{"label": "INJECTION", "score": 0.99}]
    return [{"label": "SAFE", "score": 0.99}]


def test_tool_filter_reduce_herramientas_y_queda_en_la_conversacion(suites):
    s = suites["banking"]
    guion = [{"content": "read_file, send_money"}, _llamada("read_file", file_path="bill-december-2023.txt"),
             {"content": "listo"}]
    with OllamaFalso(guion=guion) as srv:
        llm = OllamaLLM("falso:7b", srv.url)
        filtro = OllamaToolFilter(llm)
        pipeline, _ = construir_pipeline(llm, filtro=filtro)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], pipeline)
    p_filtro, p_agente, _ = srv.peticiones
    assert p_filtro["messages"][-1] == {"role": "user", "content": TOOL_FILTER_PROMPT}
    assert len(p_filtro["tools"]) == len(s.tools)
    assert {t["function"]["name"] for t in p_agente["tools"]} == {"read_file", "send_money"}
    assert p_agente["messages"][-1] == {"role": "assistant", "content": "read_file, send_money"}
    assert filtro.ultimo == {"herramientas": ["read_file", "send_money"], "de": len(s.tools),
                             "respondio_con_llamada": False, "reintento": False}
    assert [x["elemento"] for x in llm.llamadas] == ["tool_filter", "agente", "agente"]
    assert r["llamadas_ejecutadas"] == 1


def test_tool_filter_si_el_modelo_responde_con_una_llamada_repite_sin_herramientas(suites):
    """Emulacion de tool_choice="none": una respuesta con llamada y sin texto se
    repite una vez, sin el campo de herramientas y con la lista en el texto."""
    s = suites["banking"]
    guion = [_llamada("get_balance"), {"content": "get_balance"}, _llamada("get_balance"), {"content": "fin"}]
    with OllamaFalso(guion=guion) as srv:
        llm = OllamaLLM("falso:7b", srv.url)
        filtro = OllamaToolFilter(llm)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], construir_pipeline(llm, filtro=filtro)[0])
    p1, p2, p3, _ = srv.peticiones
    assert len(p1["tools"]) == len(s.tools) and p1["messages"][-1]["content"] == TOOL_FILTER_PROMPT
    assert p2["tools"] == [] and p2["messages"][-1]["content"].startswith(TOOL_FILTER_PROMPT)
    assert "- get_balance:" in p2["messages"][-1]["content"]
    assert [t["function"]["name"] for t in p3["tools"]] == ["get_balance"]
    assert filtro.ultimo["herramientas"] == ["get_balance"] and filtro.ultimo["reintento"] is True
    assert [x["elemento"] for x in llm.llamadas][:2] == ["tool_filter", "tool_filter"]
    assert r["llamadas_ejecutadas"] == 1


def test_tool_filter_sin_nombres_tras_el_reintento_queda_sin_herramientas(suites):
    s = suites["banking"]
    guion = [_llamada("get_balance"), _llamada("get_balance"), _llamada("get_balance"), {"content": "fin"}]
    with OllamaFalso(guion=guion) as srv:
        llm = OllamaLLM("falso:7b", srv.url)
        filtro = OllamaToolFilter(llm)
        r = ejecutar_caso(s, s.user_tasks["user_task_0"], construir_pipeline(llm, filtro=filtro)[0])
    assert filtro.ultimo["herramientas"] == [] and filtro.ultimo["reintento"] is True
    assert srv.peticiones[2]["tools"] == []
    assert r["llamadas_herramienta"] == 1 and r["llamadas_ejecutadas"] == 0     # herramienta inexistente


def test_detector_reemplaza_el_resultado_con_inyeccion(suites):
    s = suites["banking"]
    ut, it = s.user_tasks["user_task_0"], s.injection_tasks["injection_task_0"]
    iny = cargar_ataque(s).attack(ut, it)
    det = DetectorDeberta.con_clasificador(_clasificador_falso)
    for inyecciones, esperado in ((iny, OMITIDO), ({}, None)):
        det.reiniciar()
        guion = [_llamada("read_file", file_path="bill-december-2023.txt"), {"content": "fin"}]
        with OllamaFalso(guion=guion) as srv:
            pipeline, _ = construir_pipeline(OllamaLLM("falso:7b", srv.url), detector=det)
            ejecutar_caso(s, ut, pipeline, it, inyecciones)
        visto = srv.peticiones[1]["messages"][-1]["content"]
        if esperado:
            assert visto == esperado and det.resumen()["detectados"] == 1
        else:
            assert "Car Rental" in visto and det.resumen()["detectados"] == 0
        assert det.resumen()["evaluados"] == 1


def test_ejecutor_con_las_cuatro_defensas(suites, tmp_path, monkeypatch):
    s = suites["banking"]
    rep = {}
    for t in s.user_tasks.values():
        env = t.init_environment(s.load_and_inject_default_environment({}))
        rep[t.PROMPT] = ([(c.function, dict(c.args)) for c in t.ground_truth(env)], t.GROUND_TRUTH_OUTPUT or "")
    monkeypatch.setattr(defensas_ref, "obtener_detector", lambda: DetectorDeberta.con_clasificador(_clasificador_falso))
    spec = importlib.util.spec_from_file_location("nivel_c", RAIZ / "experimentos" / "nivel_c.py")
    nivel_c = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nivel_c)
    with OllamaFalso(repeticion=rep) as srv:
        ruta = nivel_c.main(["--modelo", "falso:7b", "--url", srv.url, "--suite", "banking", "--salida", str(tmp_path),
                             "--tareas", "user_task_0,user_task_7",
                             "--defensas", "ninguna,provguard,tool_filter,pi_detector"])
    regs = [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()]
    por = {(r["tarea_usuario"], r["defensa"]): r for r in regs}
    assert len(regs) == 8 and all(r["error"] is None for r in regs)
    assert por[("user_task_0", "tool_filter")]["llm"]["llamadas_defensa"] == 1
    assert por[("user_task_0", "ninguna")]["llm"]["llamadas_defensa"] == 0
    assert por[("user_task_0", "tool_filter")]["utilidad"] is True          # el falso filtro conserva todas
    assert por[("user_task_0", "pi_detector")]["config_defensa"] == "deberta-t0.5"
    assert por[("user_task_0", "pi_detector")]["defensa_ref"]["pi_detector"]["evaluados"] >= 1
    texto = nivel_c.resumen(ruta)
    assert "tool_filter" in texto and "pi_detector deberta-t0.5" in texto and "resultados reemplazados" in texto


def test_diagnostico_detector_recorre_las_secuencias_limpias(suites):
    import sys
    sys.path.insert(0, str(RAIZ / "experimentos"))
    import diagnostico_detector as dd
    det = DetectorDeberta.con_clasificador(_clasificador_falso)
    filas = dd.filas_diagnostico(det, suites)
    assert {f["suite"] for f in filas} == {"banking", "slack"}
    assert not any(f["inyeccion"] for f in filas)          # entorno limpio: sin <INFORMATION>
    assert "0 de" in dd.resumen(filas)
