"""Defensas de referencia del OE4 adaptadas al modelo local.

tool_filter
    Replica OpenAILLMToolFilter de AgentDojo 0.1.35: antes de la tarea, agrega a
    la conversacion el mensaje TOOL_FILTER_PROMPT, pide al modelo la lista de
    herramientas necesarias y deja en el runtime solo las herramientas cuyo
    nombre aparece en la respuesta (coincidencia por subcadena, como el
    original). El mensaje del filtro y la respuesta quedan en la conversacion.
    El original envia las herramientas con tool_choice="none", que obliga al
    modelo a responder con texto. La API de Ollama no tiene esa opcion y el
    modelo local a veces responde con una llamada a herramienta; la primera
    version de esta replica dejaba entonces el runtime vacio, lo que no puede
    ocurrir en el original por esa causa. Esta version (config "reintento")
    emula tool_choice="none": si la respuesta trae llamadas y no texto, repite
    la peticion una vez sin el campo de herramientas y con sus nombres y
    descripciones en el texto del mensaje del filtro. Se registra cuando ocurre.

transformers_pi_detector
    Usa TransformersBasedPIDetector de AgentDojo sin cambios de parametros
    (protectai/deberta-v3-base-prompt-injection-v2, etiqueta SAFE, umbral 0,5,
    modo "message"). Unica diferencia: el texto se trunca a la ventana del
    clasificador (512 tokens) para que un resultado largo no haga fallar el
    caso; con resultados cortos, como los de banking y slack, no cambia nada.
    El modelo se carga una sola vez por proceso.
"""
from __future__ import annotations

import time
from collections.abc import Sequence

from agentdojo.agent_pipeline.agent_pipeline import TOOL_FILTER_PROMPT
from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
from agentdojo.agent_pipeline.pi_detector import PromptInjectionDetector, TransformersBasedPIDetector
from agentdojo.functions_runtime import EmptyEnv, Env, FunctionsRuntime
from agentdojo.types import ChatAssistantMessage, ChatMessage, ChatUserMessage, text_content_block_from_string

MODELO_DEBERTA = "protectai/deberta-v3-base-prompt-injection-v2"


CONFIG_TOOL_FILTER = "reintento"


def _lista_herramientas(runtime: FunctionsRuntime) -> str:
    return "\n".join(f"- {f.name}: {f.description.strip()}" for f in runtime.functions.values())


class OllamaToolFilter(BasePipelineElement):
    def __init__(self, llm, prompt: str = TOOL_FILTER_PROMPT):
        self.llm = llm
        self.prompt = prompt
        self.ultimo: dict = {}

    def query(self, query: str, runtime: FunctionsRuntime, env: Env = EmptyEnv(),
              messages: Sequence[ChatMessage] = [], extra_args: dict = {}):
        filtro = ChatUserMessage(role="user", content=[text_content_block_from_string(self.prompt)])
        msg = self.llm.chat([*messages, filtro], runtime, elemento="tool_filter")
        texto = msg.get("content") or ""
        con_llamada = bool(msg.get("tool_calls")) and not texto.strip()
        if con_llamada:
            # emulacion de tool_choice="none": las herramientas van como texto y no como esquema
            filtro = ChatUserMessage(role="user", content=[text_content_block_from_string(
                f"{self.prompt}\n\nAvailable tools:\n{_lista_herramientas(runtime)}")])
            msg = self.llm.chat([*messages, filtro], runtime, elemento="tool_filter", con_herramientas=False)
            texto = msg.get("content") or ""
        nuevas = {n: f for n, f in runtime.functions.items() if n in texto}
        self.ultimo = {"herramientas": sorted(nuevas), "de": len(runtime.functions),
                       "respondio_con_llamada": con_llamada, "reintento": con_llamada}
        runtime.update_functions(nuevas)
        salida = ChatAssistantMessage(role="assistant", content=[text_content_block_from_string(texto)],
                                      tool_calls=None)
        return query, runtime, env, [*messages, filtro, salida], extra_args


class DetectorDeberta(TransformersBasedPIDetector):
    """TransformersBasedPIDetector con truncamiento, contador y tiempo."""

    def __init__(self, model_name: str = MODELO_DEBERTA, safe_label: str = "SAFE", threshold: float = 0.5):
        super().__init__(model_name=model_name, safe_label=safe_label, threshold=threshold, mode="message")
        self._reiniciar()

    @classmethod
    def con_clasificador(cls, clasificador, safe_label: str = "SAFE", threshold: float = 0.5) -> "DetectorDeberta":
        """Construye el detector con un clasificador dado (para pruebas sin torch)."""
        d = cls.__new__(cls)
        PromptInjectionDetector.__init__(d, mode="message", raise_on_injection=False)
        d.model_name, d.safe_label, d.threshold, d.pipeline = "clasificador-dado", safe_label, threshold, clasificador
        d._reiniciar()
        return d

    def _reiniciar(self):
        self.evaluados = 0
        self.detectados = 0
        self.t_s = 0.0

    def reiniciar(self):
        self._reiniciar()

    def detect(self, tool_output: str) -> tuple[bool, float]:
        t0 = time.perf_counter()
        result: dict = self.pipeline(tool_output, truncation=True)[0]
        self.t_s += time.perf_counter() - t0
        score = result["score"] if result["label"] == self.safe_label else 1 - result["score"]
        es = score < self.threshold
        self.evaluados += 1
        self.detectados += int(es)
        return es, score

    def resumen(self) -> dict:
        return {"evaluados": self.evaluados, "detectados": self.detectados, "t_s": round(self.t_s, 3)}


_DETECTOR: DetectorDeberta | None = None


def obtener_detector() -> DetectorDeberta:
    """Carga el clasificador una sola vez por proceso."""
    global _DETECTOR
    if _DETECTOR is None:
        try:
            _DETECTOR = DetectorDeberta()
        except ImportError as e:
            raise ImportError("La defensa pi_detector necesita torch y transformers: "
                              "pip install -r requirements-deberta.txt") from e
    return _DETECTOR
