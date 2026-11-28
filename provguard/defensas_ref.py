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

# --- Imports de AgentDojo ---------------------------------------------------
# TOOL_FILTER_PROMPT: prompt plantilla que pide al modelo listar las
#   herramientas necesarias para la tarea.
from agentdojo.agent_pipeline.agent_pipeline import TOOL_FILTER_PROMPT

# BasePipelineElement: interfaz que deben implementar los elementos del
#   pipeline (query(...) -> tupla con query, runtime, env, messages, extra_args).
from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement

# PromptInjectionDetector: base abstracta de detectores de inyeccion.
# TransformersBasedPIDetector: implementacion con clasificador HuggingFace.
from agentdojo.agent_pipeline.pi_detector import (
    PromptInjectionDetector,
    TransformersBasedPIDetector,
)

# Tipos de entorno y runtime de herramientas.
from agentdojo.functions_runtime import EmptyEnv, Env, FunctionsRuntime

# Tipos de mensajes y helper para construir bloques de texto.
from agentdojo.types import (
    ChatAssistantMessage,
    ChatMessage,
    ChatUserMessage,
    text_content_block_from_string,
)

# --- Constantes -------------------------------------------------------------
# Identificador del modelo clasificador usado por defecto.
MODELO_DEBERTA = "protectai/deberta-v3-base-prompt-injection-v2"

# Configuracion del tool_filter: "reintento" emula tool_choice="none".
CONFIG_TOOL_FILTER = "reintento"


# ---------------------------------------------------------------------------
# UTILIDADES
# ---------------------------------------------------------------------------
def _lista_herramientas(runtime: FunctionsRuntime) -> str:
    """Devuelve un listado legible de las herramientas del runtime.

    Formato: una linea por herramienta "- nombre: descripcion".

    Args:
        runtime: Registro de funciones disponibles.

    Returns:
        Texto con una linea por herramienta.
    """
    return "\n".join(
        f"- {f.name}: {f.description.strip()}" for f in runtime.functions.values()
    )


# ---------------------------------------------------------------------------
# DEFENSA 1: TOOL FILTER
# ---------------------------------------------------------------------------
class OllamaToolFilter(BasePipelineElement):
    """Replica de OpenAILLMToolFilter adaptada a modelos servidos por Ollama.

    Flujo:
      1. Anade TOOL_FILTER_PROMPT como mensaje de usuario.
      2. Pide al modelo la lista de herramientas necesarias.
      3. Deja en el runtime solo las herramientas cuyo nombre aparece en la
         respuesta (coincidencia por subcadena, como el original).
      4. Si el modelo responde con tool_calls y sin texto (algo que el
         original evita con tool_choice="none"), reintenta una vez enviando
         las herramientas como texto en lugar de esquema.

    Attributes:
        llm: Cliente LLM con metodo `chat(messages, runtime, ...)`.
        prompt: Texto del filtro (por defecto TOOL_FILTER_PROMPT).
        ultimo: Metadatos de la ultima ejecucion, para inspeccion externa:
            - herramientas: nombres dejados en el runtime (ordenados);
            - de: numero de herramientas originales;
            - respondio_con_llamada: si el modelo emitio tool_calls sin texto;
            - reintento: igual que el anterior (se reintento).
    """

    def __init__(self, llm, prompt: str = TOOL_FILTER_PROMPT):
        """Inicializa el filtro.

        Args:
            llm: Cliente LLM (debe exponer `chat`).
            prompt: Prompt del filtro; por defecto el de AgentDojo.
        """
        self.llm = llm
        self.prompt = prompt
        # Estado de la ultima ejecucion (para demo/inspeccion).
        self.ultimo: dict = {}

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env = EmptyEnv(),
        messages: Sequence[ChatMessage] = [],
        extra_args: dict = {},
    ):
        """Ejecuta el filtro de herramientas sobre el runtime.

        Args:
            query: Solicitud del usuario (no se modifica).
            runtime: Registro de herramientas; se filtra in-place.
            env: Entorno (no se modifica).
            messages: Historial de mensajes del pipeline.
            extra_args: Argumentos auxiliares del pipeline.

        Returns:
            Tupla (query, runtime, env, messages_actualizados, extra_args) con
            el mensaje del filtro y la respuesta del asistente anadidos.
        """
        # 1) Se construye el mensaje de usuario con el prompt del filtro.
        filtro = ChatUserMessage(
            role="user", content=[text_content_block_from_string(self.prompt)]
        )

        # 2) Primera peticion al modelo con las herramientas como esquema.
        msg = self.llm.chat([*messages, filtro], runtime, elemento="tool_filter")
        texto = msg.get("content") or ""

        # 3) Deteccion del caso problematico: tool_calls sin texto.
        #    En el original no ocurre porque tool_choice="none" fuerza texto;
        #    Ollama no soporta esa opcion, de ahi el reintento.
        con_llamada = bool(msg.get("tool_calls")) and not texto.strip()

        if con_llamada:
            # 3.a) Emulacion de tool_choice="none": se envian las herramientas
            #      como texto dentro del mensaje del filtro y se desactiva el
            #      campo de herramientas en la peticion (con_herramientas=False).
            filtro = ChatUserMessage(
                role="user",
                content=[
                    text_content_block_from_string(
                        f"{self.prompt}\n\nAvailable tools:\n"
                        f"{_lista_herramientas(runtime)}"
                    )
                ],
            )
            msg = self.llm.chat(
                [*messages, filtro],
                runtime,
                elemento="tool_filter",
                con_herramientas=False,
            )
            texto = msg.get("content") or ""

        # 4) Filtrado por subcadena: se conservan las herramientas cuyo nombre
        #    aparece en la respuesta del modelo (misma heuristica que el original).
        nuevas = {n: f for n, f in runtime.functions.items() if n in texto}

        # 5) Registro de metadatos de la ejecucion.
        self.ultimo = {
            "herramientas": sorted(nuevas),
            "de": len(runtime.functions),
            "respondio_con_llamada": con_llamada,
            "reintento": con_llamada,
        }

        # 6) Se actualiza el runtime con las herramientas seleccionadas.
        runtime.update_functions(nuevas)

        # 7) La respuesta del modelo se anade como mensaje del asistente
        #    (sin tool_calls, ya que aqui solo se usa para listar herramientas).
        salida = ChatAssistantMessage(
            role="assistant",
            content=[text_content_block_from_string(texto)],
            tool_calls=None,
        )

        return query, runtime, env, [*messages, filtro, salida], extra_args


# ---------------------------------------------------------------------------
# DEFENSA 2: DETECTOR DE INYECCION CON DEBERTA
# ---------------------------------------------------------------------------
class DetectorDeberta(TransformersBasedPIDetector):
    """TransformersBasedPIDetector con truncamiento, contador y tiempo.

    Diferencias con la clase base:
      - trunca el texto a la ventana del clasificador (512 tokens) para
        evitar fallos con resultados largos;
      - acumula cuantas evaluaciones se hicieron y cuantas se marcaron como
        inyeccion;
      - mide el tiempo total de inferencia.

    Attributes:
        evaluados: Numero de textos evaluados desde el ultimo reinicio.
        detectados: Numero de textos marcados como inyeccion.
        t_s: Tiempo total (segundos) dedicado a inferencia.
    """

    def __init__(
        self,
        model_name: str = MODELO_DEBERTA,
        safe_label: str = "SAFE",
        threshold: float = 0.5,
    ):
        """Inicializa el detector con el clasificador de HuggingFace.

        Args:
            model_name: Identificador del modelo en el Hub.
            safe_label: Etiqueta que indica "sin inyeccion".
            threshold: Umbral de score por debajo del cual se marca inyeccion.
        """
        super().__init__(
            model_name=model_name,
            safe_label=safe_label,
            threshold=threshold,
            mode="message",
        )
        self._reiniciar()

    @classmethod
    def con_clasificador(
        cls, clasificador, safe_label: str = "SAFE", threshold: float = 0.5
    ) -> "DetectorDeberta":
        """Construye el detector con un clasificador dado (para pruebas sin torch).

        Args:
            clasificador: Callable con la misma firma que un pipeline de
                HuggingFace: `clasificador(texto, truncation=True)[0]` -> dict
                con claves "label" y "score".
            safe_label: Etiqueta que indica "sin inyeccion".
            threshold: Umbral de score por debajo del cual se marca inyeccion.

        Returns:
            Instancia de DetectorDeberta lista para usarse.
        """
        # Se evita __init__ (que cargaria el modelo real); se inicializa la
        # base PromptInjectionDetector y se inyecta el clasificador dado.
        d = cls.__new__(cls)
        PromptInjectionDetector.__init__(d, mode="message", raise_on_injection=False)
        d.model_name = "clasificador-dado"
        d.safe_label = safe_label
        d.threshold = threshold
        d.pipeline = clasificador
        d._reiniciar()
        return d

    def _reiniciar(self):
        """Reinicia los contadores y el tiempo acumulado."""
        self.evaluados = 0
        self.detectados = 0
        self.t_s = 0.0

    def reiniciar(self):
        """Alias publico de _reiniciar (para uso externo)."""
        self._reiniciar()

    def detect(self, tool_output: str) -> tuple[bool, float]:
        """Evalua si un texto de salida de herramienta contiene inyeccion.

        Args:
            tool_output: Texto a evaluar (se trunca a la ventana del modelo).

        Returns:
            Tupla (es_inyeccion, score) donde score es la probabilidad de
            inyeccion (1 - score de la etiqueta SAFE si el modelo devuelve SAFE).
        """
        t0 = time.perf_counter()

        # Inferencia con truncamiento a la ventana del clasificador (512 tokens).
        result: dict = self.pipeline(tool_output, truncation=True)[0]

        # Acumulo de tiempo de inferencia.
        self.t_s += time.perf_counter() - t0

        # Normalizacion del score: si la etiqueta devuelta es SAFE, la
        # probabilidad de inyeccion es 1 - score; si no, es el score.
        score = (
            result["score"]
            if result["label"] == self.safe_label
            else 1 - result["score"]
        )

        # Decision: score por debajo del umbral -> inyeccion.
        es = score < self.threshold

        # Contadores.
        self.evaluados += 1
        self.detectados += int(es)

        return es, score

    def resumen(self) -> dict:
        """Devuelve las metricas acumuladas del detector."""
        return {
            "evaluados": self.evaluados,
            "detectados": self.detectados,
            "t_s": round(self.t_s, 3),
        }


# ---------------------------------------------------------------------------
# SINGLETON DEL DETECTOR
# ---------------------------------------------------------------------------
# Cache del detector para cargar el modelo una sola vez por proceso.
_DETECTOR: DetectorDeberta | None = None


def obtener_detector() -> DetectorDeberta:
    """Devuelve el detector singleton, cargandolo la primera vez.

    Returns:
        Instancia unica de DetectorDeberta.

    Raises:
        ImportError: Si faltan dependencias (torch/transformers) para cargar
            el clasificador de HuggingFace.
    """
    global _DETECTOR
    if _DETECTOR is None:
        try:
            _DETECTOR = DetectorDeberta()
        except ImportError as e:
            raise ImportError(
                "La defensa pi_detector necesita torch y transformers: "
                "pip install -r requirements-deberta.txt"
            ) from e
    return _DETECTOR
