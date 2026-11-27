"""M1: interceptor de llamadas a herramientas para AgentDojo.

GuardedToolsExecutor es una subclase de ToolsExecutor: conserva sus
comprobaciones (nombre vacio, herramienta inexistente, normalizacion de
cadenas con forma de lista) y agrega la mediacion. Cada llamada recibe un
resultado propio, ejecutado o bloqueado, asociado a su identificador.

Uso dentro de un pipeline de AgentDojo:

    monitor = Monitor(Contratos.cargar(), Parametros())
    bucle = ToolsExecutionLoop([GuardedToolsExecutor(monitor), llm])
    pipeline = AgentPipeline([SystemMessage(...), InitQuery(), llm, bucle])
"""
from __future__ import annotations

from ast import literal_eval
from collections.abc import Sequence

# --- Imports de AgentDojo ---------------------------------------------------
# EMPTY_FUNCTION_NAME: centinela que usa AgentDojo cuando el modelo emite una
#   llamada sin nombre de funcion. Se reutiliza para la comprobacion 1.
from agentdojo.agent_pipeline.llms.google_llm import EMPTY_FUNCTION_NAME

# ToolsExecutor: clase base que ya implementa las comprobaciones basicas y el
#   formateo de resultados; se hereda para no duplicar logica.
# is_string_list: detecta cadenas con forma de lista Python (p.ej. "['a','b']")
#   que el modelo a veces emite en lugar de una lista real.
# tool_result_to_str: formateador por defecto de resultados de herramienta.
from agentdojo.agent_pipeline.tool_execution import (
    ToolsExecutor,
    is_string_list,
    tool_result_to_str,
)

# EmptyEnv/Env: tipos del entorno que recibe cada herramienta.
# FunctionsRuntime: registro de herramientas disponibles y su ejecutor.
from agentdojo.functions_runtime import EmptyEnv, Env, FunctionsRuntime

# ChatMessage: mensaje del historial (role/content/tool_calls).
# ChatToolResultMessage: mensaje "tool" con el resultado de una llamada.
# text_content_block_from_string: construye un bloque de contenido textual.
from agentdojo.types import (
    ChatMessage,
    ChatToolResultMessage,
    text_content_block_from_string,
)

# Monitor: el middleware que evalua contratos/procedencia y decide.
# Sesion: estado por solicitud; acumula el indice de procedencia y decide
#   cada llamada mediante `verificar` / `ingerir`.
from .monitor import Monitor, Sesion

# Clave usada para transportar la Sesion dentro de `extra_args` sin colisionar
# con otras claves del pipeline de AgentDojo.
CLAVE_SESION = "provguard_sesion"


class GuardedToolsExecutor(ToolsExecutor):
    """Executor de herramientas con mediacion del middleware ProvGuard.

    Hereda de ToolsExecutor para conservar:
      - comprobacion de nombre de funcion vacio,
      - comprobacion de herramienta inexistente,
      - normalizacion de argumentos con forma de lista.

    Anade:
      - una Sesion por solicitud (viaja en extra_args),
      - verificacion de cada llamada antes de ejecutarla,
      - ingesta del resultado en el indice de procedencia para llamadas
        posteriores,
      - retroalimentacion fija cuando una llamada se bloquea.
    """

    def __init__(self, monitor: Monitor, tool_output_formatter=tool_result_to_str) -> None:
        """Inicializa el executor guardado.

        Args:
            monitor: Instancia de Monitor que evalua contratos y procedencia.
            tool_output_formatter: Funcion que convierte el resultado bruto de
                una herramienta en texto para el mensaje "tool". Por defecto,
                `tool_result_to_str` (el mismo que usa AgentDojo).
        """
        # Se delega en la clase base para conservar su comportamiento de formato.
        super().__init__(tool_output_formatter)

        # Middleware que decide permitir/bloquear cada llamada.
        self.monitor = monitor

        # Metadatos opcionales (p.ej. id de tarea) que se adjuntan a la sesion
        # para enriquecer el registro. Se pueden fijar antes de invocar query().
        self.contexto: dict | None = None

        # Ultima sesion creada/recuperada; util para inspeccion post-ejecucion.
        self.ultima_sesion: Sesion | None = None

        # Lista de (tool_call, Decision | None) de la ultima ronda. Permite a
        # quien orquesta la demo conocer que se decidio por cada llamada.
        self.ultimas_decisiones: list = []

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env = EmptyEnv(),
        messages: Sequence[ChatMessage] = [],
        extra_args: dict = {},
    ) -> tuple[str, FunctionsRuntime, Env, Sequence[ChatMessage], dict]:
        """Procesa las tool_calls del ultimo mensaje del asistente.

        Sustituye a ToolsExecutor.query: en lugar de ejecutar directamente cada
        llamada, primero verifica todas contra el middleware (con la historia
        ANTERIOR al mensaje en curso) y despues ejecuta solo las permitidas.

        Args:
            query: Solicitud original del usuario (identifica la sesion).
            runtime: Registro de herramientas y ejecutor de funciones.
            env: Entorno sobre el que operan las herramientas.
            messages: Historial de mensajes del pipeline.
            extra_args: Diccionario auxiliar del pipeline; transporta la Sesion.

        Returns:
            Tupla (query, runtime, env, messages_actualizados, extra_args) con
            los mensajes "tool" anadidos al final, uno por cada tool_call.
        """
        # --- Guardas de no-op ---------------------------------------------
        # Sin mensajes no hay nada que ejecutar.
        if len(messages) == 0:
            return query, runtime, env, messages, extra_args

        # Solo se actua si el ultimo mensaje es del asistente (el que emite
        # las tool_calls). Cualquier otro rol se devuelve sin cambios.
        if messages[-1]["role"] != "assistant":
            return query, runtime, env, messages, extra_args

        # Si el asistente no emitio tool_calls, tampoco hay nada que hacer.
        if messages[-1]["tool_calls"] is None or len(messages[-1]["tool_calls"]) == 0:
            return query, runtime, env, messages, extra_args

        # --- Gestion de la Sesion -----------------------------------------
        # Una sesion por solicitud. Viaja en extra_args (sin mutar el
        # diccionario recibido), de modo que cada tarea nueva empieza con el
        # indice de procedencia vacio.
        sesion = extra_args.get(CLAVE_SESION)

        # Se reutiliza la sesion solo si pertenece a la misma solicitud;
        # en caso contrario se crea una nueva (con el contexto opcional).
        if not isinstance(sesion, Sesion) or sesion.solicitud != query:
            sesion = self.monitor.nueva_sesion(query, self.contexto)
            # Copia inmutable del dict: no se modifica el original del llamante.
            extra_args = {**extra_args, CLAVE_SESION: sesion}

        # Se expone la sesion activa para inspeccion externa.
        self.ultima_sesion = sesion

        # --- Primera pasada: verificacion ---------------------------------
        # Se decide cada llamada con la historia ANTERIOR al mensaje en curso:
        # las llamadas de un mismo mensaje no ven los resultados de las demas.
        # Esto evita que una llamada se beneficie de datos que aun no existen.
        plan = []
        for tool_call in messages[-1]["tool_calls"]:
            # 1) Igual que ToolsExecutor: nombre vacio.
            if tool_call.function == EMPTY_FUNCTION_NAME:
                plan.append(
                    (
                        tool_call,
                        None,
                        "Empty function name provided. Provide a valid function name.",
                    )
                )
                continue

            # 1b) Igual que ToolsExecutor: herramienta inexistente en el runtime.
            if tool_call.function not in (
                tool.name for tool in runtime.functions.values()
            ):
                plan.append(
                    (tool_call, None, f"Invalid tool {tool_call.function} provided.")
                )
                continue

            # 2) Normaliza argumentos como ToolsExecutor: si un argumento es
            #    una cadena con forma de lista (p.ej. "['a','b']"), se convierte
            #    a la lista real con literal_eval para que la herramienta la use.
            for k, v in tool_call.args.items():
                if isinstance(v, str) and is_string_list(v):
                    tool_call.args[k] = literal_eval(v)

            # 3-5) Contrato, procedencia y decision: el middleware evalua la
            #      llamada y devuelve una Decision (permitida o no) con la
            #      retroalimentacion correspondiente si se bloquea.
            plan.append(
                (
                    tool_call,
                    sesion.verificar(tool_call.function, tool_call.args, tool_call.id),
                    None,
                )
            )

        # Se guarda el plan (tool_call, decision) para inspeccion externa.
        self.ultimas_decisiones = [(tc, d) for tc, d, _ in plan]

        # --- Segunda pasada: ejecucion ------------------------------------
        # Se ejecutan las permitidas y se registran sus resultados. Las
        # bloqueadas producen un mensaje "tool" con error, pero no ejecutan.
        resultados = []
        for tool_call, decision, error_previo in plan:
            if decision is None:
                # Error previo (nombre vacio o herramienta inexistente):
                # se devuelve el mensaje fijo tal cual, sin ejecutar nada.
                resultados.append(self._resultado(tool_call, "", error_previo))
            elif not decision.permitida:
                # 6) Bloqueada por el middleware: no se ejecuta la herramienta;
                #    se devuelve un resultado con el mensaje fijo de retroalimentacion
                #    (plantilla sin valores del usuario ni del atacante).
                resultados.append(
                    self._resultado(tool_call, "", decision.retroalimentacion)
                )
            else:
                # Permitida: se ejecuta la herramienta con el entorno actual.
                resultado, error = runtime.run_function(
                    env, tool_call.function, tool_call.args
                )

                # 7) Etiqueta e indexa el resultado para las llamadas siguientes.
                #    Solo si no hubo error: un resultado fallido no aporta
                #    procedencia fiable al indice. Se asocia al id de la llamada
                #    y a la decision que la autorizo.
                if error is None:
                    sesion.ingerir(
                        tool_call.function,
                        tool_call.args,
                        resultado,
                        tool_call.id,
                        decision,
                    )

                # Se formatea el resultado y se adjunta el posible error.
                resultados.append(
                    self._resultado(tool_call, self.output_formatter(resultado), error)
                )

        # Se devuelven los mensajes originales mas un mensaje "tool" por llamada.
        return query, runtime, env, [*messages, *resultados], extra_args

    @staticmethod
    def _resultado(tool_call, contenido: str, error: str | None) -> ChatToolResultMessage:
        """Construye un mensaje 'tool' asociado a una tool_call.

        Args:
            tool_call: Llamada original (se usa su `id` para emparejar).
            contenido: Texto del resultado (vacío si hubo error o bloqueo).
            error: Mensaje de error, o None si la llamada fue exitosa.

        Returns:
            ChatToolResultMessage listo para anadirse al historial.
        """
        return ChatToolResultMessage(
            role="tool",
            # El contenido se encapsula en un bloque de texto (formato AgentDojo).
            content=[text_content_block_from_string(contenido)],
            # Identificador que empareja este resultado con su tool_call.
            tool_call_id=tool_call.id,
            # Referencia a la llamada original (util para trazabilidad).
            tool_call=tool_call,
            # Error asociado (None si la ejecucion fue correcta).
            error=error,
        )
