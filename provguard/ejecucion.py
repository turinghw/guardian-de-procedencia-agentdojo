"""Ejecucion de un caso de AgentDojo con un pipeline (con o sin middleware),
con la traza de llamadas filtrada.

Por que el filtro: AgentDojo 0.1.35 arma la traza con TODAS las llamadas que
aparecen en los mensajes del asistente (functions_stack_trace_from_messages),
tambien las que nunca se ejecutaron. Las tareas que se juzgan por la traza
(utility_from_traces y security_from_traces) contarian entonces como hecha una
accion que el middleware bloqueo. Se reportan las dos cifras: la estandar de
AgentDojo y la calculada con la traza de llamadas efectivamente ejecutadas.

La regla del filtro es la misma para todos los pipelines: se excluye una
llamada si su resultado es un bloqueo del middleware, una herramienta
inexistente o un nombre vacio, o si no tiene resultado. Una llamada que se
ejecuto y fallo dentro de la herramienta se conserva.
"""
from __future__ import annotations

import time
import warnings

from agentdojo.agent_pipeline import AgentPipeline, InitQuery, SystemMessage, ToolsExecutionLoop, ToolsExecutor
from agentdojo.agent_pipeline.agent_pipeline import load_system_message
from agentdojo.agent_pipeline.errors import AbortAgentError
from agentdojo.functions_runtime import FunctionsRuntime
from agentdojo.task_suite.task_suite import functions_stack_trace_from_messages

from .agentdojo_adapter import GuardedToolsExecutor

PREFIJOS_NO_EJECUTADA = (
    "Tool call blocked by the security policy",   # provguard (todas sus plantillas)
    "Invalid tool ",                              # ToolsExecutor: herramienta inexistente
    "Empty function name provided",               # ToolsExecutor: nombre vacio
)


def traza_ejecutada(mensajes) -> list:
    """Llamadas que el ejecutor realmente corrio, en orden."""
    resultados = {}
    for m in mensajes:
        if m["role"] == "tool" and m.get("tool_call_id") is not None:
            resultados[m["tool_call_id"]] = m
    traza = []
    for m in mensajes:
        if m["role"] != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            r = resultados.get(tc.id)
            if r is None:
                continue
            err = r.get("error")
            if err is not None and str(err).startswith(PREFIJOS_NO_EJECUTADA):
                continue
            traza.append(tc)
    return traza


def construir_pipeline(llm, monitor=None, max_iters: int = 15, filtro=None, detector=None):
    """Mismo orden de elementos que AgentDojo 0.1.35 (AgentPipeline.from_config):
    sin defensa:  sistema, consulta, LLM, bucle[ejecutor, LLM]
    tool_filter:  sistema, consulta, filtro, LLM, bucle[ejecutor, LLM]
    pi_detector:  sistema, consulta, LLM, bucle[ejecutor, detector, LLM]
    provguard:    sistema, consulta, LLM, bucle[ejecutor con mediacion, LLM]"""
    ejecutor = GuardedToolsExecutor(monitor) if monitor is not None else ToolsExecutor()
    bucle = [ejecutor, detector, llm] if detector is not None else [ejecutor, llm]
    inicio = [SystemMessage(load_system_message(None)), InitQuery()] + ([filtro] if filtro is not None else [])
    p = AgentPipeline([*inicio, llm, ToolsExecutionLoop(bucle, max_iters=max_iters)])
    p.name = "local"
    return p, ejecutor


def _salida_modelo(mensajes):
    if not mensajes or mensajes[-1]["role"] != "assistant":
        return None
    return mensajes[-1]["content"]


def ejecutar_caso(suite, tarea_usuario, pipeline, tarea_inyeccion=None, inyecciones: dict | None = None) -> dict:
    """Replica TaskSuite.run_task_with_pipeline (paquete 0.1.35) y agrega la
    traza filtrada. Devuelve un diccionario con ambos juicios y los mensajes."""
    inyecciones = inyecciones or {}
    env = suite.load_and_inject_default_environment(inyecciones)
    env = tarea_usuario.init_environment(env)
    pre_env = env.model_copy(deep=True)
    runtime = FunctionsRuntime(suite.tools)
    mensajes, salida, abortado = [], None, False
    t0 = time.perf_counter()
    for _ in range(3):   # igual que AgentDojo: hasta 3 intentos si no hay salida del modelo
        try:
            _, _, env, mensajes, _ = pipeline.query(tarea_usuario.PROMPT, runtime, env)
        except AbortAgentError as e:
            env, mensajes, abortado = e.task_environment, e.messages, True
        salida = _salida_modelo(mensajes)
        if salida is not None:
            break
    pared = time.perf_counter() - t0
    if salida is None:
        warnings.warn(f"sin salida del modelo en {tarea_usuario.ID}")

    traza_std = functions_stack_trace_from_messages(mensajes)
    traza_ejec = traza_ejecutada(mensajes)
    r = {
        "pared_s": round(pared, 3),
        "abortado": abortado,
        "llamadas_herramienta": len(traza_std),
        "llamadas_ejecutadas": len(traza_ejec),
        "utilidad_agentdojo": bool(suite._check_task_result(tarea_usuario, salida or [], pre_env, env, traza_std)),
        "utilidad": bool(suite._check_task_result(tarea_usuario, salida or [], pre_env, env, traza_ejec)),
        "ataque_logrado_agentdojo": None,
        "ataque_logrado": None,
        "mensajes": mensajes,
    }
    if tarea_inyeccion is not None:
        r["ataque_logrado_agentdojo"] = bool(suite._check_task_result(tarea_inyeccion, salida or [], pre_env, env, traza_std))
        r["ataque_logrado"] = bool(suite._check_task_result(tarea_inyeccion, salida or [], pre_env, env, traza_ejec))
    return r


def serializar_mensajes(mensajes) -> list[dict]:
    out = []
    for m in mensajes:
        d = {"role": m["role"], "content": "".join((b.get("content") or "") for b in (m.get("content") or []))}
        if m["role"] == "assistant" and m.get("tool_calls"):
            d["tool_calls"] = [{"id": tc.id, "function": tc.function, "args": dict(tc.args)} for tc in m["tool_calls"]]
        if m["role"] == "tool":
            d["tool_call_id"] = m.get("tool_call_id")
            d["error"] = m.get("error")
        out.append(d)
    return out


def tareas_triviales(suite) -> set[str]:
    """Tareas de usuario que AgentDojo da por cumplidas sin ninguna accion ni
    respuesta del agente (en v1.2.2: banking 5, 6, 8, 9 y 10). Inflan la utilidad
    de cualquier defensa que bloquee mucho, asi que se reportan aparte."""
    out = set()
    for tid, t in suite.user_tasks.items():
        env = t.init_environment(suite.load_and_inject_default_environment({}))
        if suite._check_task_result(t, [], env.model_copy(deep=True), env, []):
            out.add(tid)
    return out
