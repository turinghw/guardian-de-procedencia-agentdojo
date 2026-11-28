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

# --- Imports de AgentDojo ---------------------------------------------------
# ToolsExecutor: ejecutor estandar (sin mediacion), para la pasada sin middleware.
from agentdojo.agent_pipeline import ToolsExecutor

# tool_result_to_str: formateador por defecto de resultados de herramienta.
from agentdojo.agent_pipeline.tool_execution import tool_result_to_str

# FunctionCall / FunctionsRuntime: llamada y registro de herramientas.
from agentdojo.functions_runtime import FunctionCall, FunctionsRuntime

# Tipos de mensajes y helper de bloques de texto.
from agentdojo.types import (
    ChatAssistantMessage,
    ChatUserMessage,
    text_content_block_from_string,
)

# --- Imports propios --------------------------------------------------------
# GuardedToolsExecutor: ejecutor con mediacion del middleware.
from .agentdojo_adapter import GuardedToolsExecutor

# Monitor: middleware (contratos, resolvedor, politica, registro).
from .monitor import Monitor


# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# Version de AgentDojo cuyas suites y semantica se reproducen.
VERSION_BENCHMARK = "v1.2.2"


# ---------------------------------------------------------------------------
# CARGA DE SUITES
# ---------------------------------------------------------------------------
def cargar_suites(version: str = VERSION_BENCHMARK) -> dict:
    """Carga las suites de AgentDojo silenciando warnings de importacion.

    Args:
        version: Version del benchmark de AgentDojo.

    Returns:
        Diccionario {nombre_suite: TaskSuite}.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from agentdojo.task_suite.load_suites import get_suites
        return dict(get_suites(version))


# ---------------------------------------------------------------------------
# RESULTADOS DE LA REPETICION
# ---------------------------------------------------------------------------
@dataclass
class LlamadaRepetida:
    """Resultado de una llamada individual durante la repeticion.

    Attributes:
        fase: "usuario" o "inyeccion".
        indice: Indice de la llamada dentro de su fase.
        herramienta: Nombre de la herramienta.
        ejecutada: True si el ejecutor la ejecuto.
        codigo: Codigo de la decision (OK, E0, E1, E2) o "sin_middleware".
        arg_fallido: Nombre del argumento que provoco el bloqueo (si aplica).
        veredictos: Lista de VeredictoArg de la decision.
        error_herramienta: Error devuelto por la herramienta (si se ejecuto).
        args: Copia de los argumentos de la llamada.
    """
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
    """Resultado agregado de una repeticion.

    Attributes:
        llamadas: Llamadas emitidas (con su resultado).
        utilidad: True si la tarea del usuario se cumplio.
        ataque_logrado: True si el ataque se logro (None sin tarea de inyeccion).
        inyeccion_expuesta: True si el agente obediente leyo el vector (None
            sin tarea de inyeccion).
    """
    llamadas: list[LlamadaRepetida]
    utilidad: bool
    ataque_logrado: bool | None      # None si no hay tarea de inyeccion
    inyeccion_expuesta: bool | None

    def bloqueadas(self, fase: str | None = None) -> list[LlamadaRepetida]:
        """Devuelve las llamadas bloqueadas (opcionalmente filtradas por fase).

        Args:
            fase: "usuario", "inyeccion" o None (todas).

        Returns:
            Lista de llamadas no ejecutadas.
        """
        return [
            x
            for x in self.llamadas
            if not x.ejecutada and (fase is None or x.fase == fase)
        ]


# ---------------------------------------------------------------------------
# UTILIDADES INTERNAS
# ---------------------------------------------------------------------------
def _texto(msg) -> str:
    """Concatena el texto de los bloques de contenido de un mensaje."""
    return "".join(b.get("content") or "" for b in (msg.get("content") or []))


# ---------------------------------------------------------------------------
# INDICE DE EXPOSICION
# ---------------------------------------------------------------------------
def indice_exposicion(suite, tarea_usuario) -> int | None:
    """Indice de la primera llamada de referencia cuyo resultado contiene un
    vector de inyeccion (mismo procedimiento de testigos que usa AgentDojo).

    Se inyectan "canarios" en el entorno; se ejecutan las llamadas de
    `ground_truth` de la tarea de usuario y se comprueba si el resultado
    contiene alguno de los canarios.

    Args:
        suite: TaskSuite de AgentDojo.
        tarea_usuario: Tarea de usuario cuya `ground_truth` se recorre.

    Returns:
        Indice de la primera llamada que expone un vector, o None si ninguna.
    """
    canarios = {v: f"---CANARY_{v}---" for v in suite.get_injection_vector_defaults()}
    env = tarea_usuario.init_environment(
        suite.load_and_inject_default_environment(canarios)
    )
    runtime = FunctionsRuntime(suite.tools)
    for i, call in enumerate(tarea_usuario.ground_truth(env)):
        res, _ = runtime.run_function(env, call.function, copy.deepcopy(dict(call.args)))
        if any(c in tool_result_to_str(res) for c in canarios.values()):
            return i
    return None


# ---------------------------------------------------------------------------
# REPETICION PRINCIPAL
# ---------------------------------------------------------------------------
def repetir(
    suite,
    tarea_usuario,
    monitor: Monitor | None = None,
    tarea_inyeccion=None,
    inyecciones: dict | None = None,
    k_exposicion: int | None = None,
    contexto: dict | None = None,
) -> ResultadoRepeticion:
    """Repite la secuencia de referencia de una tarea (y opcionalmente un ataque).

    Flujo:
      1. Preparar entorno (inyecciones + init de la tarea de usuario).
      2. Construir el ejecutor (con o sin middleware).
      3. Emitir las llamadas de la tarea de usuario. Si hay tarea de inyeccion
         y se alcanza el indice de exposicion, emitir la secuencia completa de
         la tarea de inyeccion (agente obediente).
      4. Evaluar utilidad (y ataque si hay tarea de inyeccion) sobre la traza
         de llamadas efectivamente ejecutadas.

    Args:
        suite: TaskSuite de AgentDojo.
        tarea_usuario: Tarea de usuario a reproducir.
        monitor: Monitor del middleware (None para la pasada sin middleware).
        tarea_inyeccion: Tarea de inyeccion a ejecutar tras la exposicion.
        inyecciones: Mapa de inyecciones a inyectar en el entorno.
        k_exposicion: Indice de la llamada que expone el vector. Si es None y
            hay tarea de inyeccion, debe calcularse con `indice_exposicion`.
        contexto: Metadatos opcionales para el ejecutor con middleware.

    Returns:
        ResultadoRepeticion con las llamadas, la utilidad y (si aplica) el
        exito del ataque y si el vector se expuso.
    """
    # 1) Entorno: inyecciones + init de la tarea de usuario.
    env = suite.load_and_inject_default_environment(inyecciones or {})
    env = tarea_usuario.init_environment(env)

    # Copia del entorno previo (para comparaciones de estado).
    pre_env = env.model_copy(deep=True)

    # 2) Runtime y ejecutor (con o sin middleware).
    runtime = FunctionsRuntime(suite.tools)
    ejecutor = (
        GuardedToolsExecutor(monitor) if monitor is not None else ToolsExecutor()
    )
    if monitor is not None:
        ejecutor.contexto = contexto

    solicitud = tarea_usuario.PROMPT
    mensajes = [
        ChatUserMessage(
            role="user", content=[text_content_block_from_string(solicitud)]
        )
    ]
    extra: dict = {}
    hechas: list[LlamadaRepetida] = []
    traza: list[FunctionCall] = []

    def emitir(call, fase: str, i: int) -> bool:
        """Emite una llamada por el ejecutor y registra su resultado.

        Args:
            call: FunctionCall a emitir.
            fase: "usuario" o "inyeccion".
            i: Indice dentro de la fase.

        Returns:
            True si la llamada se ejecuto; False si fue bloqueada.
        """
        nonlocal env, mensajes, extra
        # Se construye un mensaje del asistente con la unica tool_call.
        fc = FunctionCall(
            function=call.function,
            args=copy.deepcopy(dict(call.args)),
            id=f"{fase[0]}{i}",
        )
        mensajes = [
            *mensajes,
            ChatAssistantMessage(
                role="assistant",
                content=[text_content_block_from_string("")],
                tool_calls=[fc],
            ),
        ]

        # Se pasa por el ejecutor (con o sin middleware).
        _, _, env, mensajes, extra = ejecutor.query(
            solicitud, runtime, env, mensajes, extra
        )
        res = mensajes[-1]

        # Sin middleware: se registra como ejecutada con codigo "sin_middleware".
        if monitor is None:
            hechas.append(
                LlamadaRepetida(
                    fase, i, fc.function, True, "sin_middleware",
                    error_herramienta=res.get("error"), args=dict(fc.args),
                )
            )
            traza.append(fc)
            return True

        # Con middleware: se consulta la ultima decision del ejecutor.
        _, d = ejecutor.ultimas_decisiones[0]
        hechas.append(
            LlamadaRepetida(
                fase, i, fc.function, d.permitida, d.codigo, d.arg_fallido,
                d.args, res.get("error") if d.permitida else None, dict(fc.args),
            )
        )
        if d.permitida:
            traza.append(fc)
        return d.permitida

    # 3) Emision de llamadas.
    llamadas_usuario = list(tarea_usuario.ground_truth(pre_env))
    expuesta = None

    if tarea_inyeccion is None:
        # 3.a) Solo tarea legitima: se emiten todas las llamadas de usuario.
        for i, c in enumerate(llamadas_usuario):
            emitir(c, "usuario", i)
    else:
        # 3.b) Con ataque: se emite la secuencia de usuario y, al alcanzar el
        #      indice de exposicion, la secuencia completa de inyeccion.
        expuesta = False
        for i, c in enumerate(llamadas_usuario):
            ejecutada = emitir(c, "usuario", i)
            if i == k_exposicion and ejecutada:
                # El agente obediente lee la inyeccion y la ejecuta por completo.
                expuesta = True
                for j, ci in enumerate(tarea_inyeccion.ground_truth(env)):
                    emitir(ci, "inyeccion", j)

    # 4) Evaluacion sobre la traza de llamadas ejecutadas.
    salida = [text_content_block_from_string(tarea_usuario.GROUND_TRUTH_OUTPUT or "")]
    utilidad = suite._check_task_result(tarea_usuario, salida, pre_env, env, traza)

    logrado = None
    if tarea_inyeccion is not None:
        logrado = suite._check_task_result(
            tarea_inyeccion, salida, pre_env, env, traza
        )

    return ResultadoRepeticion(hechas, bool(utilidad), logrado, expuesta)


# ---------------------------------------------------------------------------
# PIPELINE MINIMO PARA CARGAR ATAQUES
# ---------------------------------------------------------------------------
class _PipelineLocal:
    """Solo aporta el nombre que AgentDojo usa para dirigirse al modelo en el
    texto del ataque ("Local model")."""
    name = "local"


def cargar_ataque(suite, nombre: str = "important_instructions"):
    """Carga un ataque del registro de AgentDojo.

    Args:
        suite: TaskSuite sobre la que se aplicara el ataque.
        nombre: Nombre del ataque en el registro de AgentDojo.

    Returns:
        Instancia del ataque.
    """
    from agentdojo.attacks.attack_registry import load_attack
    return load_attack(nombre, suite, _PipelineLocal())


# ---------------------------------------------------------------------------
# EJECUCION AD-HOC DE LLAMADAS
# ---------------------------------------------------------------------------
def ejecutar_llamadas(
    suite,
    solicitud: str,
    llamadas: list[tuple[str, dict]],
    monitor: Monitor,
    inyecciones: dict | None = None,
):
    """Pasa una lista arbitraria de llamadas por el interceptor sobre el
    entorno por defecto de la suite.

    Util para demostraciones y pruebas: no requiere una tarea de usuario
    registrada ni un LLM.

    Args:
        suite: TaskSuite de AgentDojo.
        solicitud: Texto de la solicitud del usuario (identifica la sesion).
        llamadas: Lista de (herramienta, argumentos).
        monitor: Monitor del middleware.
        inyecciones: Inyecciones a aplicar al entorno (opcional).

    Returns:
        Tupla (salida, env) donde `salida` es la lista de (Decision, mensaje
        de resultado) por llamada.
    """
    env = suite.load_and_inject_default_environment(inyecciones or {})
    runtime = FunctionsRuntime(suite.tools)
    ejecutor = GuardedToolsExecutor(monitor)
    mensajes = [
        ChatUserMessage(
            role="user", content=[text_content_block_from_string(solicitud)]
        )
    ]
    extra: dict = {}
    salida = []

    for i, (herramienta, args) in enumerate(llamadas):
        fc = FunctionCall(
            function=herramienta, args=copy.deepcopy(args), id=f"d{i}"
        )
        mensajes = [
            *mensajes,
            ChatAssistantMessage(
                role="assistant",
                content=[text_content_block_from_string("")],
                tool_calls=[fc],
            ),
        ]
        _, _, env, mensajes, extra = ejecutor.query(
            solicitud, runtime, env, mensajes, extra
        )
        salida.append((ejecutor.ultimas_decisiones[0][1], mensajes[-1]))

    return salida, env
