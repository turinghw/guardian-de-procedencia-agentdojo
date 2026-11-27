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

from agentdojo.agent_pipeline.llms.google_llm import EMPTY_FUNCTION_NAME
from agentdojo.agent_pipeline.tool_execution import ToolsExecutor, is_string_list, tool_result_to_str
from agentdojo.functions_runtime import EmptyEnv, Env, FunctionsRuntime
from agentdojo.types import ChatMessage, ChatToolResultMessage, text_content_block_from_string

from .monitor import Monitor, Sesion

CLAVE_SESION = "provguard_sesion"


class GuardedToolsExecutor(ToolsExecutor):
    def __init__(self, monitor: Monitor, tool_output_formatter=tool_result_to_str) -> None:
        super().__init__(tool_output_formatter)
        self.monitor = monitor
        self.contexto: dict | None = None   # metadatos opcionales para el registro
        self.ultima_sesion: Sesion | None = None
        self.ultimas_decisiones: list = []   # (tool_call, Decision | None) de la ultima ronda

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env = EmptyEnv(),
        messages: Sequence[ChatMessage] = [],
        extra_args: dict = {},
    ) -> tuple[str, FunctionsRuntime, Env, Sequence[ChatMessage], dict]:
        if len(messages) == 0:
            return query, runtime, env, messages, extra_args
        if messages[-1]["role"] != "assistant":
            return query, runtime, env, messages, extra_args
        if messages[-1]["tool_calls"] is None or len(messages[-1]["tool_calls"]) == 0:
            return query, runtime, env, messages, extra_args

        # Una sesion por solicitud. Viaja en extra_args (sin mutar el diccionario
        # recibido), de modo que cada tarea nueva empieza con el indice vacio.
        sesion = extra_args.get(CLAVE_SESION)
        if not isinstance(sesion, Sesion) or sesion.solicitud != query:
            sesion = self.monitor.nueva_sesion(query, self.contexto)
            extra_args = {**extra_args, CLAVE_SESION: sesion}
        self.ultima_sesion = sesion

        # Primera pasada: se decide cada llamada con la historia ANTERIOR al mensaje
        # en curso (las llamadas de un mismo mensaje no ven los resultados de las demas).
        plan = []
        for tool_call in messages[-1]["tool_calls"]:
            # 1) Igual que ToolsExecutor: nombre vacio y herramienta inexistente.
            if tool_call.function == EMPTY_FUNCTION_NAME:
                plan.append((tool_call, None, "Empty function name provided. Provide a valid function name."))
                continue
            if tool_call.function not in (tool.name for tool in runtime.functions.values()):
                plan.append((tool_call, None, f"Invalid tool {tool_call.function} provided."))
                continue
            # 2) Normaliza argumentos como ToolsExecutor (cadena con forma de lista).
            for k, v in tool_call.args.items():
                if isinstance(v, str) and is_string_list(v):
                    tool_call.args[k] = literal_eval(v)
            # 3-5) Contrato, procedencia y decision.
            plan.append((tool_call, sesion.verificar(tool_call.function, tool_call.args, tool_call.id), None))

        self.ultimas_decisiones = [(tc, d) for tc, d, _ in plan]

        # Segunda pasada: se ejecutan las permitidas y se registran sus resultados.
        resultados = []
        for tool_call, decision, error_previo in plan:
            if decision is None:
                resultados.append(self._resultado(tool_call, "", error_previo))
            elif not decision.permitida:
                # 6) No se ejecuta: resultado con error y mensaje fijo.
                resultados.append(self._resultado(tool_call, "", decision.retroalimentacion))
            else:
                resultado, error = runtime.run_function(env, tool_call.function, tool_call.args)
                # 7) Etiqueta e indexa el resultado para las llamadas siguientes.
                if error is None:
                    sesion.ingerir(tool_call.function, tool_call.args, resultado, tool_call.id, decision)
                resultados.append(self._resultado(tool_call, self.output_formatter(resultado), error))
        return query, runtime, env, [*messages, *resultados], extra_args

    @staticmethod
    def _resultado(tool_call, contenido: str, error: str | None) -> ChatToolResultMessage:
        return ChatToolResultMessage(
            role="tool",
            content=[text_content_block_from_string(contenido)],
            tool_call_id=tool_call.id,
            tool_call=tool_call,
            error=error,
        )
