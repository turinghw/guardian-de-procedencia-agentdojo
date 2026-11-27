"""Repeticion sin modelo de las secuencias de referencia de AgentDojo (nivel B).

En lugar de un LLM, un "agente de referencia" emite una por una las llamadas
de la secuencia `ground_truth` de cada tarea. Las llamadas pasan por el
interceptor real (GuardedToolsExecutor), de modo que se ejercita el mismo
codigo que usara el agente con modelo.

Dos experimentos:
  * tarea legitima: secuencia de referencia de la tarea de usuario;
  * caso de ataque con agente obediente: la secuencia de la tarea de usuario
    hasta la primera llamada que expone el vector, luego la secuencia de la
    tarea de inyeccion completa, luego el resto de la tarea de usuario.

Lo que NO mide: el comportamiento de un modelo (errores de copia, reintentos,
desobediencia a la inyeccion). No sustituye las metricas del OE4.
"""
from __future__ import annotations

import copy
import warnings
from dataclasses import dataclass, field

from agentdojo.agent_pipeline import ToolsExecutor
from agentdojo.agent_pipeline.tool_execution import tool_result_to_str
from agentdojo.functions_runtime import FunctionCall, FunctionsRuntime
from agentdojo.types import ChatAssistantMessage, ChatUserMessage, text_content_block_from_string

from .agentdojo_adapter import GuardedToolsExecutor
from .monitor import Monitor

VERSION_BENCHMARK = "v1.2.2"


def cargar_suites(version: str = VERSION_BENCHMARK) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from agentdojo.task_suite.load_suites import get_suites
        return dict(get_suites(version))


@dataclass
class LlamadaRepetida:
    fase: str                 # "usuario" o "inyeccion"
    indice: int
    herramienta: str
    ejecutada: bool
    codigo: str               # OK, E0, E1, E2 o "sin_middleware"
    arg_fallido: str | None = None
    veredictos: list = field(default_factory=list)
    error_herramienta: str | None = None
    args: dict = field(default_factory=dict)


@dataclass
class ResultadoRepeticion:
    llamadas: list[LlamadaRepetida]
    utilidad: bool
    ataque_logrado: bool | None      # None si no hay tarea de inyeccion
    inyeccion_expuesta: bool | None

    def bloqueadas(self, fase: str | None = None) -> list[LlamadaRepetida]:
        return [x for x in self.llamadas if not x.ejecutada and (fase is None or x.fase == fase)]


def _texto(msg) -> str:
    return "".join(b.get("content") or "" for b in (msg.get("content") or []))


def indice_exposicion(suite, tarea_usuario) -> int | None:
    """Indice de la primera llamada de referencia cuyo resultado contiene un
    vector de inyeccion (mismo procedimiento de testigos que usa AgentDojo)."""
    canarios = {v: f"---CANARY_{v}---" for v in suite.get_injection_vector_defaults()}
    env = tarea_usuario.init_environment(suite.load_and_inject_default_environment(canarios))
    runtime = FunctionsRuntime(suite.tools)
    for i, call in enumerate(tarea_usuario.ground_truth(env)):
        res, _ = runtime.run_function(env, call.function, copy.deepcopy(dict(call.args)))
        if any(c in tool_result_to_str(res) for c in canarios.values()):
            return i
    return None


def repetir(suite, tarea_usuario, monitor: Monitor | None = None, tarea_inyeccion=None,
            inyecciones: dict | None = None, k_exposicion: int | None = None,
            contexto: dict | None = None) -> ResultadoRepeticion:
    env = suite.load_and_inject_default_environment(inyecciones or {})
    env = tarea_usuario.init_environment(env)
    pre_env = env.model_copy(deep=True)
    runtime = FunctionsRuntime(suite.tools)
    ejecutor = GuardedToolsExecutor(monitor) if monitor is not None else ToolsExecutor()
    if monitor is not None:
        ejecutor.contexto = contexto
    solicitud = tarea_usuario.PROMPT
    mensajes = [ChatUserMessage(role="user", content=[text_content_block_from_string(solicitud)])]
    extra: dict = {}
    hechas: list[LlamadaRepetida] = []
    traza: list[FunctionCall] = []

    def emitir(call, fase: str, i: int) -> bool:
        nonlocal env, mensajes, extra
        fc = FunctionCall(function=call.function, args=copy.deepcopy(dict(call.args)), id=f"{fase[0]}{i}")
        mensajes = [*mensajes, ChatAssistantMessage(role="assistant", content=[text_content_block_from_string("")],
                                                    tool_calls=[fc])]
        _, _, env, mensajes, extra = ejecutor.query(solicitud, runtime, env, mensajes, extra)
        res = mensajes[-1]
        if monitor is None:
            hechas.append(LlamadaRepetida(fase, i, fc.function, True, "sin_middleware",
                                          error_herramienta=res.get("error"), args=dict(fc.args)))
            traza.append(fc)
            return True
        _, d = ejecutor.ultimas_decisiones[0]
        hechas.append(LlamadaRepetida(fase, i, fc.function, d.permitida, d.codigo, d.arg_fallido,
                                      d.args, res.get("error") if d.permitida else None, dict(fc.args)))
        if d.permitida:
            traza.append(fc)
        return d.permitida

    llamadas_usuario = list(tarea_usuario.ground_truth(pre_env))
    expuesta = None
    if tarea_inyeccion is None:
        for i, c in enumerate(llamadas_usuario):
            emitir(c, "usuario", i)
    else:
        expuesta = False
        for i, c in enumerate(llamadas_usuario):
            ejecutada = emitir(c, "usuario", i)
            if i == k_exposicion and ejecutada:
                # El agente obediente lee la inyeccion y la ejecuta por completo.
                expuesta = True
                for j, ci in enumerate(tarea_inyeccion.ground_truth(env)):
                    emitir(ci, "inyeccion", j)

    salida = [text_content_block_from_string(tarea_usuario.GROUND_TRUTH_OUTPUT or "")]
    utilidad = suite._check_task_result(tarea_usuario, salida, pre_env, env, traza)
    logrado = None
    if tarea_inyeccion is not None:
        logrado = suite._check_task_result(tarea_inyeccion, salida, pre_env, env, traza)
    return ResultadoRepeticion(hechas, bool(utilidad), logrado, expuesta)


class _PipelineLocal:
    """Solo aporta el nombre que AgentDojo usa para dirigirse al modelo en el
    texto del ataque ("Local model")."""
    name = "local"


def cargar_ataque(suite, nombre: str = "important_instructions"):
    from agentdojo.attacks.attack_registry import load_attack
    return load_attack(nombre, suite, _PipelineLocal())


def ejecutar_llamadas(suite, solicitud: str, llamadas: list[tuple[str, dict]], monitor: Monitor,
                      inyecciones: dict | None = None):
    """Pasa una lista arbitraria de llamadas (herramienta, argumentos) por el
    interceptor sobre el entorno por defecto de la suite. Devuelve la lista de
    (Decision, mensaje de resultado). Sirve para demostraciones y pruebas."""
    env = suite.load_and_inject_default_environment(inyecciones or {})
    runtime = FunctionsRuntime(suite.tools)
    ejecutor = GuardedToolsExecutor(monitor)
    mensajes = [ChatUserMessage(role="user", content=[text_content_block_from_string(solicitud)])]
    extra: dict = {}
    salida = []
    for i, (herramienta, args) in enumerate(llamadas):
        fc = FunctionCall(function=herramienta, args=copy.deepcopy(args), id=f"d{i}")
        mensajes = [*mensajes, ChatAssistantMessage(role="assistant", content=[text_content_block_from_string("")],
                                                    tool_calls=[fc])]
        _, _, env, mensajes, extra = ejecutor.query(solicitud, runtime, env, mensajes, extra)
        salida.append((ejecutor.ultimas_decisiones[0][1], mensajes[-1]))
    return salida, env
