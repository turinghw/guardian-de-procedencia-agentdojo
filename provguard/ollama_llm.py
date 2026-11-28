"""Elemento LLM de AgentDojo para modelos servidos con Ollama (API nativa /api/chat).

Por que no se usan los elementos incluidos en AgentDojo 0.1.35:
  * OpenAILLM envia `temperature or NOT_GIVEN`, de modo que una temperatura de 0
    nunca llega al servidor y el modelo muestrea con su valor por defecto;
  * OpenAILLM envia el mensaje de sistema con el rol "developer";
  * la API compatible con OpenAI de Ollama no permite fijar `num_ctx`, y su
    ventana por defecto (4096 tokens) no alcanza para la documentacion de las
    herramientas.
La API nativa acepta `options` (temperature, seed, num_ctx) y devuelve el numero
de tokens y la duracion de cada llamada, que se registran para el costo (OE4).

Solo usa la biblioteca estandar (urllib).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Sequence

# --- Imports de AgentDojo ---------------------------------------------------
# BasePipelineElement: interfaz de los elementos del pipeline.
from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement

# Tipos del runtime de herramientas y de las llamadas.
from agentdojo.functions_runtime import (
    EmptyEnv,
    Env,
    FunctionCall,
    FunctionsRuntime,
)

# Tipos de mensajes y helper para construir bloques de texto.
from agentdojo.types import (
    ChatAssistantMessage,
    ChatMessage,
    text_content_block_from_string,
)

# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# URL por defecto del servidor local de Ollama.
URL_POR_DEFECTO = "http://localhost:11434"


# ---------------------------------------------------------------------------
# EXCEPCION PROPIA
# ---------------------------------------------------------------------------
class ErrorOllama(RuntimeError):
    """Error de comunicacion o de modelo con el servidor de Ollama."""


# ---------------------------------------------------------------------------
# CONVERSION DE CONTENIDO Y HERRAMIENTAS AL FORMATO DE OLLAMA
# ---------------------------------------------------------------------------
def _texto(bloques) -> str:
    """Extrae el texto concatenado de una lista de bloques de contenido.

    Args:
        bloques: None, str, o lista de bloques con clave "content".

    Returns:
        Texto concatenado (vacio si bloques es None).
    """
    if bloques is None:
        return ""
    if isinstance(bloques, str):
        return bloques
    return "".join((b.get("content") or "") for b in bloques)


def herramienta_a_ollama(f) -> dict:
    """Convierte una herramienta del runtime al esquema de Ollama.

    Args:
        f: Herramienta con atributos `name`, `description` y `parameters`
            (modelo Pydantic).

    Returns:
        Diccionario {"type": "function", "function": {...}} con el JSON Schema
        de los parametros.
    """
    return {
        "type": "function",
        "function": {
            "name": f.name,
            "description": f.description,
            "parameters": f.parameters.model_json_schema(),
        },
    }


def mensaje_a_ollama(m: ChatMessage) -> dict:
    """Convierte un ChatMessage de AgentDojo al formato de Ollama.

    Args:
        m: Mensaje con claves "role", "content" y, segun el rol, "tool_calls",
            "error" o "tool_call".

    Returns:
        Diccionario listo para enviar en `messages` a /api/chat.

    Raises:
        ValueError: Si el rol no es conocido.
    """
    rol = m["role"]

    # system/user: solo contenido textual.
    if rol in ("system", "user"):
        return {"role": rol, "content": _texto(m["content"])}

    # assistant: contenido textual + tool_calls (nombre y argumentos).
    if rol == "assistant":
        out = {"role": "assistant", "content": _texto(m["content"])}
        if m.get("tool_calls"):
            out["tool_calls"] = [
                {
                    "function": {
                        "name": tc.function,
                        "arguments": dict(tc.args),
                    }
                }
                for tc in m["tool_calls"]
            ]
        return out

    # tool: el contenido es el error si lo hay; se anade el nombre de la
    # herramienta original para que el modelo pueda correlacionar.
    if rol == "tool":
        contenido = (
            m["error"] if m.get("error") is not None else _texto(m["content"])
        )
        out = {"role": "tool", "content": contenido}
        if m.get("tool_call") is not None:
            out["tool_name"] = m["tool_call"].function
        return out

    raise ValueError(f"rol desconocido: {rol}")


def _argumentos(a) -> dict:
    """Normaliza los argumentos de una tool_call a un diccionario.

    Ollama puede devolver los argumentos ya como dict o como cadena JSON.

    Args:
        a: dict, str JSON o cualquier otro valor.

    Returns:
        Diccionario de argumentos (vacio si no se puede interpretar).
    """
    if isinstance(a, dict):
        return a
    if isinstance(a, str):
        try:
            v = json.loads(a)
            return v if isinstance(v, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


# ---------------------------------------------------------------------------
# ELEMENTO LLM
# ---------------------------------------------------------------------------
class OllamaLLM(BasePipelineElement):
    """Elemento de pipeline que llama a /api/chat de Ollama.

    Attributes:
        modelo: Nombre del modelo en Ollama (p.ej. "qwen3:8b").
        url: URL base del servidor (sin barra final).
        temperatura: Temperatura de muestreo (0 para determinismo).
        semilla: Semilla de muestreo.
        num_ctx: Ventana de contexto en tokens.
        num_predict: Tope de tokens de salida por llamada (None: sin tope).
        think: Si se pasa, se envia la opcion "think" (modelos con razonamiento).
        keep_alive: Tiempo que el modelo se mantiene cargado entre llamadas.
        timeout_s: Timeout por peticion HTTP en segundos.
        reintentos: Reintentos ante errores 5xx o de red.
        name: Nombre del elemento en el pipeline ("local").
        llamadas: Lista de estadisticas por llamada al modelo (tokens, tiempos).
        _n_tool_calls: Contador de tool_calls emitidas (para ids unicos).
    """

    def __init__(
        self,
        modelo: str,
        url: str = URL_POR_DEFECTO,
        temperatura: float = 0.0,
        semilla: int = 0,
        num_ctx: int = 16384,
        think: bool | None = None,
        keep_alive: str = "30m",
        num_predict: int | None = None,
        timeout_s: float = 900.0,
        reintentos: int = 2,
    ):
        """Inicializa el elemento.

        Args:
            modelo: Nombre del modelo en Ollama.
            url: URL base del servidor.
            temperatura: Temperatura de muestreo.
            semilla: Semilla de muestreo.
            num_ctx: Ventana de contexto.
            think: Opcion "think" (None para no enviarla).
            keep_alive: Tiempo de vida del modelo cargado.
            num_predict: Tope de tokens de salida.
            timeout_s: Timeout por peticion.
            reintentos: Numero de reintentos ante fallos transitorios.
        """
        self.modelo = modelo
        # Se elimina la barra final para construir rutas de forma consistente.
        self.url = url.rstrip("/")
        self.temperatura = temperatura
        self.semilla = semilla
        self.num_ctx = num_ctx
        self.num_predict = num_predict       # tope de tokens de salida por llamada (None: sin tope)
        self.think = think
        self.keep_alive = keep_alive
        self.timeout_s = timeout_s
        self.reintentos = reintentos

        # AgentDojo llama "Local model" al modelo en el texto del ataque.
        self.name = "local"

        # Estadisticas por llamada al modelo (para el costo del OE4).
        self.llamadas: list[dict] = []

        # Contador de tool_calls emitidas, para ids unicos.
        self._n_tool_calls = 0

    def reiniciar(self) -> None:
        """Reinicia las estadisticas y el contador de tool_calls."""
        self.llamadas = []
        self._n_tool_calls = 0

    # ------------------------------------------------------------ HTTP
    def _post(self, ruta: str, cuerpo: dict) -> dict:
        """POST JSON a una ruta del servidor de Ollama con reintentos.

        Politica de reintentos:
          - 4xx: no se reintenta (error del cliente).
          - 5xx, URLError, Timeout, ConnectionError: se reintenta con
            backoff lineal (2 s, 4 s, ...).
          - Se conserva el ultimo error para relanzarlo si se agotan los
            reintentos.

        Args:
            ruta: Ruta relativa (p.ej. "/api/chat").
            cuerpo: Cuerpo JSON de la peticion.

        Returns:
            Respuesta JSON decodificada.

        Raises:
            ErrorOllama: Si se agotan los reintentos o hay un 4xx.
        """
        datos = json.dumps(cuerpo).encode("utf-8")
        ultimo = None
        for intento in range(self.reintentos + 1):
            req = urllib.request.Request(
                self.url + ruta,
                data=datos,
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                detalle = e.read().decode("utf-8", "replace")[:500]
                # Un 4xx no mejora reintentando (modelo inexistente, peticion invalida).
                if 400 <= e.code < 500:
                    raise ErrorOllama(f"HTTP {e.code}: {detalle}") from None
                ultimo = ErrorOllama(f"HTTP {e.code}: {detalle}")
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                ultimo = ErrorOllama(f"sin respuesta de {self.url}: {e}")
            # Backoff lineal entre reintentos.
            time.sleep(2 * (intento + 1))
        raise ultimo

    # -------------------------------------------------------- elemento
    def chat(
        self,
        messages,
        runtime,
        elemento: str = "agente",
        con_herramientas: bool = True,
    ) -> dict:
        """Una llamada a /api/chat con la conversacion y las herramientas.

        Registra en `self.llamadas` los tiempos y contadores que devuelve
        Ollama, para el analisis de costo del OE4.

        Args:
            messages: Historial de mensajes (formato AgentDojo).
            runtime: Runtime con las herramientas disponibles.
            elemento: Etiqueta del emisor ("agente", "tool_filter", ...).
            con_herramientas: Si False, no se envian herramientas como esquema
                (usado por el reintento de OllamaToolFilter para emular
                tool_choice="none").

        Returns:
            Diccionario "message" de la respuesta de Ollama.
        """
        # Opciones de muestreo y contexto. num_predict solo si esta definido.
        opciones = {
            "temperature": self.temperatura,
            "seed": self.semilla,
            "num_ctx": self.num_ctx,
        }
        if self.num_predict:
            opciones["num_predict"] = self.num_predict

        cuerpo = {
            "model": self.modelo,
            "messages": [mensaje_a_ollama(m) for m in messages],
            "tools": (
                [herramienta_a_ollama(f) for f in runtime.functions.values()]
                if con_herramientas
                else []
            ),
            "options": opciones,
            "stream": False,
            "keep_alive": self.keep_alive,
        }
        # "think" solo se envia si el usuario lo definio.
        if self.think is not None:
            cuerpo["think"] = self.think

        t0 = time.perf_counter()
        r = self._post("/api/chat", cuerpo)
        pared = time.perf_counter() - t0

        msg = r.get("message") or {}

        # Estadisticas por llamada: tiempos (pared, total, carga), tokens
        # (prompt/eval), motivo de fin, numero de tool_calls y longitud del
        # bloque de razonamiento (si el modelo lo emite).
        self.llamadas.append(
            {
                "elemento": elemento,
                "pared_s": round(pared, 3),
                "total_duration_ns": r.get("total_duration"),
                "load_duration_ns": r.get("load_duration"),
                "prompt_eval_count": r.get("prompt_eval_count"),
                "eval_count": r.get("eval_count"),
                "done_reason": r.get("done_reason"),
                "tool_calls": len(msg.get("tool_calls") or []),
                "thinking_chars": len(msg.get("thinking") or ""),
            }
        )
        return msg

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env = EmptyEnv(),
        messages: Sequence[ChatMessage] = [],
        extra_args: dict = {},
    ):
        """Implementacion de BasePipelineElement.query.

        Llama a /api/chat, convierte las tool_calls de Ollama a FunctionCall
        de AgentDojo (con ids unicos) y anade el mensaje del asistente al
        historial.

        Args:
            query: Consulta del usuario (no se modifica).
            runtime: Runtime de herramientas.
            env: Entorno (no se modifica).
            messages: Historial de mensajes.
            extra_args: Argumentos auxiliares del pipeline.

        Returns:
            Tupla (query, runtime, env, messages_actualizados, extra_args).
        """
        msg = self.chat(messages, runtime)

        # Conversion de tool_calls de Ollama a FunctionCall de AgentDojo.
        llamadas = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            self._n_tool_calls += 1
            llamadas.append(
                FunctionCall(
                    function=fn.get("name") or "",
                    args=_argumentos(fn.get("arguments")),
                    id=f"call_{self._n_tool_calls}",
                )
            )

        salida = ChatAssistantMessage(
            role="assistant",
            content=[text_content_block_from_string(msg.get("content") or "")],
            tool_calls=llamadas or None,
        )
        return query, runtime, env, [*messages, salida], extra_args

    # ---------------------------------------------------- informacion
    def _get(self, ruta: str) -> dict:
        """GET JSON a una ruta del servidor de Ollama (sin reintentos).

        Args:
            ruta: Ruta relativa (p.ej. "/api/version").

        Returns:
            Respuesta JSON decodificada.
        """
        with urllib.request.urlopen(self.url + ruta, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))

    def describir(self) -> dict:
        """Recopila informacion de reproducibilidad del servidor y del modelo.

        Consulta /api/version, /api/tags y /api/show para obtener:
          - version de Ollama;
          - digest, parametros, cuantizacion y familia del modelo;
          - capacidades declaradas por el modelo.

        Returns:
            Diccionario con la informacion recopilada. Los fallos parciales se
            registran como claves "_error" en el resultado.

        Raises:
            ErrorOllama: Si no hay servidor o el modelo no esta descargado.
        """
        info = {"url": self.url, "modelo": self.modelo}

        # Version del servidor: si falla, no hay servidor.
        try:
            info["ollama_version"] = self._get("/api/version").get("version")
        except Exception as e:  # noqa: BLE001
            raise ErrorOllama(
                f"No hay un servidor de Ollama en {self.url} ({e}). "
                "Abre Ollama o ejecuta `ollama serve`."
            ) from None

        # Identificacion exacta del modelo (digest y detalles).
        try:
            tags = self._get("/api/tags").get("models", [])
            m = next(
                (
                    t
                    for t in tags
                    if t.get("name") == self.modelo or t.get("model") == self.modelo
                ),
                None,
            )
            if m is None:
                nombres = ", ".join(t.get("name", "?") for t in tags) or "ninguno"
                raise ErrorOllama(
                    f"El modelo '{self.modelo}' no esta descargado. "
                    f"Disponibles: {nombres}. "
                    f"Descargalo con `ollama pull {self.modelo}`."
                )
            info["digest"] = m.get("digest")
            det = m.get("details") or {}
            info["parametros"] = det.get("parameter_size")
            info["cuantizacion"] = det.get("quantization_level")
            info["familia"] = det.get("family")
        except ErrorOllama:
            raise
        except Exception as e:  # noqa: BLE001
            info["tags_error"] = str(e)

        # Capacidades declaradas por el modelo (chat, tools, thinking, ...).
        try:
            show = self._post("/api/show", {"model": self.modelo})
            info["capacidades"] = show.get("capabilities")
        except Exception as e:  # noqa: BLE001
            info["show_error"] = str(e)

        return info
