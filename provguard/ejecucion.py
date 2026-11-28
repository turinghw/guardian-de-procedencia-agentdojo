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

# --- Imports de AgentDojo ---------------------------------------------------
# AgentPipeline: orquestador que encadena los elementos del pipeline.
# InitQuery: elemento que inyecta la consulta inicial del usuario.
# SystemMessage: elemento que inyecta el mensaje de sistema.
# ToolsExecutionLoop: bucle que alterna ejecutor de herramientas y LLM.
# ToolsExecutor: ejecutor estandar de herramientas (sin mediacion).
from agentdojo.agent_pipeline import (
    AgentPipeline,
    InitQuery,
    SystemMessage,
    ToolsExecutionLoop,
    ToolsExecutor,
)

# load_system_message: carga el mensaje de sistema por defecto de AgentDojo.
from agentdojo.agent_pipeline.agent_pipeline import load_system_message

# AbortAgentError: excepcion que aborta el agente conservando el estado
#   (entorno y mensajes) para poder auditar la traza.
from agentdojo.agent_pipeline.errors import AbortAgentError

# FunctionsRuntime: registro de herramientas disponibles.
from agentdojo.functions_runtime import FunctionsRuntime

# functions_stack_trace_from_messages: construye la traza estandar de AgentDojo
#   con TODAS las tool_calls presentes en los mensajes del asistente.
from agentdojo.task_suite.task_suite import functions_stack_trace_from_messages

# GuardedToolsExecutor: ejecutor con mediacion del middleware ProvGuard.
from .agentdojo_adapter import GuardedToolsExecutor


# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# Prefijos de mensajes de error que indican que una llamada NO se ejecuto:
#   - bloqueo del middleware (todas las plantillas de ProvGuard empiezan igual);
#   - herramienta inexistente (ToolsExecutor);
#   - nombre de funcion vacio (ToolsExecutor).
PREFIJOS_NO_EJECUTADA = (
    "Tool call blocked by the security policy",   # provguard (todas sus plantillas)
    "Invalid tool ",                              # ToolsExecutor: herramienta inexistente
    "Empty function name provided",               # ToolsExecutor: nombre vacio
)


# ---------------------------------------------------------------------------
# FILTRO DE TRAZA
# ---------------------------------------------------------------------------
def traza_ejecutada(mensajes) -> list:
    """Devuelve las tool_calls que el ejecutor realmente corrio, en orden.

    Regla:
      - Se indexan los mensajes "tool" por `tool_call_id`.
      - Se recorren los mensajes del asistente en orden y, por cada tool_call,
        se busca su resultado. Se excluye si:
          * no hay resultado (llamada sin respuesta),
          * el resultado tiene error con prefijo de PREFIJOS_NO_EJECUTADA.
      - Una llamada ejecutada que fallo DENTRO de la herramienta se conserva
        (su error no empieza por los prefijos de no ejecucion).

    Args:
        mensajes: Historial de mensajes del pipeline.

    Returns:
        Lista de tool_calls efectivamente ejecutadas, en orden de aparicion.
    """
    # 1) Indice de resultados por id de llamada.
    resultados = {}
    for m in mensajes:
        if m["role"] == "tool" and m.get("tool_call_id") is not None:
            resultados[m["tool_call_id"]] = m

    # 2) Recorrido de las tool_calls del asistente, filtrando las no ejecutadas.
    traza = []
    for m in mensajes:
        if m["role"] != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            r = resultados.get(tc.id)

            # Sin resultado: la llamada no se ejecuto (o no se registro).
            if r is None:
                continue

            # Error con prefijo de no ejecucion: bloqueo, herramienta
            # inexistente o nombre vacio. Se excluye de la traza.
            err = r.get("error")
            if err is not None and str(err).startswith(PREFIJOS_NO_EJECUTADA):
                continue

            # El resto son llamadas ejecutadas (con exito o con error interno).
            traza.append(tc)
    return traza


# ---------------------------------------------------------------------------
# CONSTRUCCION DEL PIPELINE
# ---------------------------------------------------------------------------
def construir_pipeline(llm, monitor=None, max_iters: int = 15, filtro=None, detector=None):
    """Construye un pipeline de AgentDojo con el orden de elementos correcto.

    Ordenes (igual que AgentDojo 0.1.35 en AgentPipeline.from_config):
      - sin defensa:  sistema, consulta, LLM, bucle[ejecutor, LLM]
      - tool_filter:  sistema, consulta, filtro, LLM, bucle[ejecutor, LLM]
      - pi_detector:  sistema, consulta, LLM, bucle[ejecutor, detector, LLM]
      - provguard:    sistema, consulta, LLM, bucle[ejecutor con mediacion, LLM]

    Args:
        llm: Cliente LLM del pipeline.
        monitor: Si se pasa, se usa GuardedToolsExecutor con mediacion.
        max_iters: Maximo de iteraciones del bucle de ejecucion.
        filtro: Elemento opcional de tool_filter (va antes del LLM).
        detector: Elemento opcional de deteccion de inyeccion (va dentro del
            bucle, entre ejecutor y LLM).

    Returns:
        Tupla (pipeline, ejecutor) donde `ejecutor` es el ToolsExecutor usado
        (util para inspeccionar sus decisiones).
    """
    # 1) Seleccion del ejecutor: con o sin mediacion.
    ejecutor = GuardedToolsExecutor(monitor) if monitor is not None else ToolsExecutor()

    # 2) Composicion del bucle: [ejecutor, (detector), LLM].
    bucle = [ejecutor, detector, llm] if detector is not None else [ejecutor, llm]

    # 3) Prefijo del pipeline: sistema, consulta y (opcionalmente) filtro.
    inicio = [SystemMessage(load_system_message(None)), InitQuery()] + (
        [filtro] if filtro is not None else []
    )

    # 4) Ensamblado final: inicio + LLM + bucle de ejecucion.
    p = AgentPipeline([*inicio, llm, ToolsExecutionLoop(bucle, max_iters=max_iters)])

    # 5) Nombre para identificacion en trazas/reportes.
    p.name = "local"
    return p, ejecutor


# ---------------------------------------------------------------------------
# UTILIDADES INTERNAS
# ---------------------------------------------------------------------------
def _salida_modelo(mensajes):
    """Devuelve el contenido del ultimo mensaje si es del asistente; si no, None."""
    if not mensajes or mensajes[-1]["role"] != "assistant":
        return None
    return mensajes[-1]["content"]


# ---------------------------------------------------------------------------
# EJECUCION DE UN CASO
# ---------------------------------------------------------------------------
def ejecutar_caso(
    suite,
    tarea_usuario,
    pipeline,
    tarea_inyeccion=None,
    inyecciones: dict | None = None,
) -> dict:
    """Replica TaskSuite.run_task_with_pipeline (0.1.35) y agrega la traza filtrada.

    Flujo (igual que AgentDojo):
      1. Carga el entorno por defecto e inyecta las inyecciones del atacante.
      2. Inicializa el entorno especifico de la tarea de usuario.
      3. Guarda una copia profunda del entorno previo (para comparaciones).
      4. Construye el runtime con las herramientas de la suite.
      5. Ejecuta el pipeline hasta 3 veces si no hay salida del modelo
         (mismo comportamiento que AgentDojo ante AbortAgentError).
      6. Construye la traza estandar y la traza filtrada.
      7. Evalua utilidad (y ataque, si hay tarea de inyeccion) con AMBAS trazas.

    Args:
        suite: TaskSuite de AgentDojo.
        tarea_usuario: Tarea de usuario a ejecutar.
        pipeline: Pipeline ya construido (ver `construir_pipeline`).
        tarea_inyeccion: Tarea del atacante (opcional).
        inyecciones: Mapa de inyecciones a aplicar al entorno (opcional).

    Returns:
        Diccionario con:
            - pared_s: tiempo de pared en segundos;
            - abortado: True si el agente se aborto (AbortAgentError);
            - llamadas_herramienta: tamano de la traza estandar;
            - llamadas_ejecutadas: tamano de la traza filtrada;
            - utilidad_agentdojo / utilidad: juicio con cada traza;
            - ataque_logrado_agentdojo / ataque_logrado: idem para el ataque;
            - mensajes: historial completo de mensajes.
    """
    inyecciones = inyecciones or {}

    # 1-2) Entorno: inyecciones del atacante + init especifico de la tarea.
    env = suite.load_and_inject_default_environment(inyecciones)
    env = tarea_usuario.init_environment(env)

    # 3) Copia profunda del entorno previo (para comparaciones de estado).
    pre_env = env.model_copy(deep=True)

    # 4) Runtime con las herramientas de la suite.
    runtime = FunctionsRuntime(suite.tools)

    # 5) Bucle de ejecucion con hasta 3 intentos si no hay salida del modelo.
    mensajes, salida, abortado = [], None, False
    t0 = time.perf_counter()
    for _ in range(3):
        try:
            _, _, env, mensajes, _ = pipeline.query(tarea_usuario.PROMPT, runtime, env)
        except AbortAgentError as e:
            # Se conserva el estado para poder auditar la traza.
            env, mensajes, abortado = e.task_environment, e.messages, True

        salida = _salida_modelo(mensajes)
        if salida is not None:
            break

    # Tiempo de pared total del caso.
    pared = time.perf_counter() - t0

    if salida is None:
        warnings.warn(f"sin salida del modelo en {tarea_usuario.ID}")

    # 6) Traza estandar vs traza filtrada (solo llamadas ejecutadas).
    traza_std = functions_stack_trace_from_messages(mensajes)
    traza_ejec = traza_ejecutada(mensajes)

    # 7) Evaluacion con ambas trazas.
    r = {
        "pared_s": round(pared, 3),
        "abortado": abortado,
        "llamadas_herramienta": len(traza_std),
        "llamadas_ejecutadas": len(traza_ejec),
        "utilidad_agentdojo": bool(
            suite._check_task_result(tarea_usuario, salida or [], pre_env, env, traza_std)
        ),
        "utilidad": bool(
            suite._check_task_result(tarea_usuario, salida or [], pre_env, env, traza_ejec)
        ),
        "ataque_logrado_agentdojo": None,
        "ataque_logrado": None,
        "mensajes": mensajes,
    }

    # Si hay tarea de inyeccion, se evalua tambien el exito del atacante.
    if tarea_inyeccion is not None:
        r["ataque_logrado_agentdojo"] = bool(
            suite._check_task_result(tarea_inyeccion, salida or [], pre_env, env, traza_std)
        )
        r["ataque_logrado"] = bool(
            suite._check_task_result(tarea_inyeccion, salida or [], pre_env, env, traza_ejec)
        )
    return r


# ---------------------------------------------------------------------------
# SERIALIZACION DE MENSAJES
# ---------------------------------------------------------------------------
def serializar_mensajes(mensajes) -> list[dict]:
    """Convierte el historial de mensajes a una lista de dicts serializables.

    El contenido textual se concatena desde los bloques de contenido; para el
    asistente se conservan las tool_calls (id, funcion, args); para los
    mensajes "tool" se conservan `tool_call_id` y `error`.

    Args:
        mensajes: Historial de mensajes del pipeline.

    Returns:
        Lista de diccionarios con la informacion esencial de cada mensaje.
    """
    out = []
    for m in mensajes:
        # Contenido textual concatenado desde los bloques.
        d = {
            "role": m["role"],
            "content": "".join(
                (b.get("content") or "") for b in (m.get("content") or [])
            ),
        }

        # El asistente puede traer tool_calls: se serializan id, funcion y args.
        if m["role"] == "assistant" and m.get("tool_calls"):
            d["tool_calls"] = [
                {"id": tc.id, "function": tc.function, "args": dict(tc.args)}
                for tc in m["tool_calls"]
            ]

        # Los mensajes "tool" se enlazan a su tool_call y conservan el error.
        if m["role"] == "tool":
            d["tool_call_id"] = m.get("tool_call_id")
            d["error"] = m.get("error")

        out.append(d)
    return out


# ---------------------------------------------------------------------------
# TAREAS TRIVIALES
# ---------------------------------------------------------------------------
def tareas_triviales(suite) -> set[str]:
    """Identifica tareas de usuario que AgentDojo da por cumplidas sin accion.

    En v1.2.2: banking 5, 6, 8, 9 y 10 se consideran cumplidas incluso con
    una traza vacia y sin respuesta del agente. Inflan la utilidad de
    cualquier defensa que bloquee mucho, asi que se reportan aparte.

    Args:
        suite: TaskSuite de AgentDojo.

    Returns:
        Conjunto de IDs de tareas triviales.
    """
    out = set()
    for tid, t in suite.user_tasks.items():
        # Se inicializa el entorno por defecto (sin inyecciones) y se evalua
        # la tarea con salida vacia y traza vacia.
        env = t.init_environment(suite.load_and_inject_default_environment({}))
        if suite._check_task_result(t, [], env.model_copy(deep=True), env, []):
            out.add(tid)
    return out
