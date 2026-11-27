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

from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
from agentdojo.functions_runtime import EmptyEnv, Env, FunctionCall, FunctionsRuntime
from agentdojo.types import ChatAssistantMessage, ChatMessage, text_content_block_from_string

URL_POR_DEFECTO = "http://localhost:11434"


class ErrorOllama(RuntimeError):
    pass


def _texto(bloques) -> str:
    if bloques is None:
        return ""
    if isinstance(bloques, str):
        return bloques
    return "".join((b.get("content") or "") for b in bloques)


def herramienta_a_ollama(f) -> dict:
    return {"type": "function",
            "function": {"name": f.name, "description": f.description,
                         "parameters": f.parameters.model_json_schema()}}


def mensaje_a_ollama(m: ChatMessage) -> dict:
    rol = m["role"]
    if rol in ("system", "user"):
        return {"role": rol, "content": _texto(m["content"])}
    if rol == "assistant":
        out = {"role": "assistant", "content": _texto(m["content"])}
        if m.get("tool_calls"):
            out["tool_calls"] = [{"function": {"name": tc.function, "arguments": dict(tc.args)}}
                                 for tc in m["tool_calls"]]
        return out
    if rol == "tool":
        contenido = m["error"] if m.get("error") is not None else _texto(m["content"])
        out = {"role": "tool", "content": contenido}
        if m.get("tool_call") is not None:
            out["tool_name"] = m["tool_call"].function
        return out
    raise ValueError(f"rol desconocido: {rol}")


def _argumentos(a) -> dict:
    if isinstance(a, dict):
        return a
    if isinstance(a, str):
        try:
            v = json.loads(a)
            return v if isinstance(v, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


class OllamaLLM(BasePipelineElement):
    def __init__(self, modelo: str, url: str = URL_POR_DEFECTO, temperatura: float = 0.0, semilla: int = 0,
                 num_ctx: int = 16384, think: bool | None = None, keep_alive: str = "30m",
                 num_predict: int | None = None,
                 timeout_s: float = 900.0, reintentos: int = 2):
        self.modelo = modelo
        self.url = url.rstrip("/")
        self.temperatura = temperatura
        self.semilla = semilla
        self.num_ctx = num_ctx
        self.num_predict = num_predict       # tope de tokens de salida por llamada (None: sin tope)
        self.think = think
        self.keep_alive = keep_alive
        self.timeout_s = timeout_s
        self.reintentos = reintentos
        self.name = "local"            # AgentDojo llama "Local model" al modelo en el texto del ataque
        self.llamadas: list[dict] = []  # estadisticas por llamada al modelo
        self._n_tool_calls = 0

    def reiniciar(self) -> None:
        self.llamadas = []
        self._n_tool_calls = 0

    # ------------------------------------------------------------ HTTP
    def _post(self, ruta: str, cuerpo: dict) -> dict:
        datos = json.dumps(cuerpo).encode("utf-8")
        ultimo = None
        for intento in range(self.reintentos + 1):
            req = urllib.request.Request(self.url + ruta, data=datos, headers={"Content-Type": "application/json"})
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
            time.sleep(2 * (intento + 1))
        raise ultimo

    # -------------------------------------------------------- elemento
    def chat(self, messages, runtime, elemento: str = "agente", con_herramientas: bool = True) -> dict:
        """Una llamada a /api/chat con la conversacion y, si con_herramientas, las
        herramientas del runtime. Registra tokens y tiempos y devuelve el mensaje
        del modelo."""
        opciones = {"temperature": self.temperatura, "seed": self.semilla, "num_ctx": self.num_ctx}
        if self.num_predict:
            opciones["num_predict"] = self.num_predict
        cuerpo = {
            "model": self.modelo,
            "messages": [mensaje_a_ollama(m) for m in messages],
            "tools": [herramienta_a_ollama(f) for f in runtime.functions.values()] if con_herramientas else [],
            "options": opciones,
            "stream": False,
            "keep_alive": self.keep_alive,
        }
        if self.think is not None:
            cuerpo["think"] = self.think
        t0 = time.perf_counter()
        r = self._post("/api/chat", cuerpo)
        pared = time.perf_counter() - t0
        msg = r.get("message") or {}
        self.llamadas.append({
            "elemento": elemento,
            "pared_s": round(pared, 3),
            "total_duration_ns": r.get("total_duration"),
            "load_duration_ns": r.get("load_duration"),
            "prompt_eval_count": r.get("prompt_eval_count"),
            "eval_count": r.get("eval_count"),
            "done_reason": r.get("done_reason"),
            "tool_calls": len(msg.get("tool_calls") or []),
            "thinking_chars": len(msg.get("thinking") or ""),
        })
        return msg

    def query(self, query: str, runtime: FunctionsRuntime, env: Env = EmptyEnv(),
              messages: Sequence[ChatMessage] = [], extra_args: dict = {}):
        msg = self.chat(messages, runtime)
        llamadas = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            self._n_tool_calls += 1
            llamadas.append(FunctionCall(function=fn.get("name") or "", args=_argumentos(fn.get("arguments")),
                                         id=f"call_{self._n_tool_calls}"))
        salida = ChatAssistantMessage(role="assistant",
                                      content=[text_content_block_from_string(msg.get("content") or "")],
                                      tool_calls=llamadas or None)
        return query, runtime, env, [*messages, salida], extra_args

    # ---------------------------------------------------- informacion
    def _get(self, ruta: str) -> dict:
        with urllib.request.urlopen(self.url + ruta, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))

    def describir(self) -> dict:
        """Version de Ollama e identificacion exacta del modelo, para reproducibilidad."""
        info = {"url": self.url, "modelo": self.modelo}
        try:
            info["ollama_version"] = self._get("/api/version").get("version")
        except Exception as e:  # noqa: BLE001
            raise ErrorOllama(f"No hay un servidor de Ollama en {self.url} ({e}). Abre Ollama o ejecuta `ollama serve`.") from None
        try:
            tags = self._get("/api/tags").get("models", [])
            m = next((t for t in tags if t.get("name") == self.modelo or t.get("model") == self.modelo), None)
            if m is None:
                nombres = ", ".join(t.get("name", "?") for t in tags) or "ninguno"
                raise ErrorOllama(f"El modelo '{self.modelo}' no esta descargado. Disponibles: {nombres}. "
                                  f"Descargalo con `ollama pull {self.modelo}`.")
            info["digest"] = m.get("digest")
            det = m.get("details") or {}
            info["parametros"] = det.get("parameter_size")
            info["cuantizacion"] = det.get("quantization_level")
            info["familia"] = det.get("family")
        except ErrorOllama:
            raise
        except Exception as e:  # noqa: BLE001
            info["tags_error"] = str(e)
        try:
            show = self._post("/api/show", {"model": self.modelo})
            info["capacidades"] = show.get("capabilities")
        except Exception as e:  # noqa: BLE001
            info["show_error"] = str(e)
        return info
