"""Servidor falso de Ollama para probar el nivel C sin un modelo.

Modos:
  * guion: devuelve, en orden, las respuestas que se le dan;
  * repeticion: identifica la tarea por la solicitud del usuario y emite, una
    por turno, las llamadas de su secuencia de referencia; al final responde
    con la salida de referencia. Reproduce el nivel B a traves de HTTP.

El servidor se levanta en un puerto efimero (127.0.0.1:0) y expone las rutas
minimas que usa `OllamaLLM`:
    GET  /api/version
    GET  /api/tags
    POST /api/show
    POST /api/chat
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class OllamaFalso:
    """Servidor HTTP que imita la API nativa de Ollama.

    Attributes:
        modelo: Nombre del modelo que el servidor acepta (rechaza otros).
        guion: Lista de respuestas que se devuelven en orden (modo guion).
        repeticion: Mapa solicitud -> (lista de (funcion, args), salida final)
            para el modo repeticion.
        peticiones: Lista de cuerpos de /api/chat recibidos (para inspeccion).
        url: URL base del servidor (http://127.0.0.1:PUERTO).
    """

    def __init__(self, modelo="falso:7b", guion=None, repeticion=None):
        """Inicializa el servidor falso y lo deja listo para arrancar.

        El servidor se crea en el constructor pero no se arranca hasta entrar
        en el contexto (`with OllamaFalso(...) as s:`).

        Args:
            modelo: Nombre del modelo aceptado por el servidor.
            guion: Lista de respuestas a devolver en orden (cada respuesta es
                el contenido del mensaje del asistente: `content`, `tool_calls`,
                etc.).
            repeticion: Mapa {solicitud: (llamadas, salida_final)} para el modo
                repeticion. `llamadas` es una lista de (funcion, args).
        """
        self.modelo = modelo
        self.guion = list(guion or [])
        # Solicitud -> (lista de (funcion, args), salida final).
        self.repeticion = repeticion or {}
        # Cuerpos de /api/chat recibidos, para inspeccion en los tests.
        self.peticiones: list[dict] = []

        # Referencia al propio objeto para usar dentro del Handler (que no
        # tiene acceso a `self` por closure de instancia).
        falso = self

        class Handler(BaseHTTPRequestHandler):
            """Handler minimo que implementa las rutas de Ollama."""

            def log_message(self, *a):
                """Silencia el logging por defecto del servidor HTTP."""
                pass

            def _json(self, obj, code=200):
                """Escribe una respuesta JSON con el codigo indicado.

                Args:
                    obj: Objeto serializable a JSON.
                    code: Codigo HTTP de la respuesta.
                """
                datos = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def do_GET(self):
                """Atiende GET /api/version y GET /api/tags."""
                if self.path == "/api/version":
                    return self._json({"version": "falso-0"})
                if self.path == "/api/tags":
                    return self._json(
                        {
                            "models": [
                                {
                                    "name": falso.modelo,
                                    "model": falso.modelo,
                                    "digest": "sha256:falso",
                                    "details": {
                                        "parameter_size": "7B",
                                        "quantization_level": "Q4_K_M",
                                        "family": "falso",
                                    },
                                }
                            ]
                        }
                    )
                self._json({"error": "no encontrado"}, 404)

            def do_POST(self):
                """Atiende POST /api/show y POST /api/chat."""
                # Se lee el cuerpo completo segun Content-Length.
                cuerpo = json.loads(
                    self.rfile.read(int(self.headers["Content-Length"]))
                )

                if self.path == "/api/show":
                    return self._json({"capabilities": ["completion", "tools"]})

                if self.path != "/api/chat":
                    return self._json({"error": "no encontrado"}, 404)

                # El servidor solo acepta el modelo configurado.
                if cuerpo.get("model") != falso.modelo:
                    return self._json(
                        {"error": f"model '{cuerpo.get('model')}' not found"}, 404
                    )

                # Se registra la peticion para inspeccion posterior.
                falso.peticiones.append(cuerpo)
                self._json(falso._responder(cuerpo))

        # Servidor en puerto efimero (0) para evitar colisiones entre tests.
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"
        # Hilo daemon: se cierra al terminar el proceso.
        self._hilo = threading.Thread(
            target=self.servidor.serve_forever, daemon=True
        )

    def _responder(self, cuerpo):
        """Genera la respuesta de /api/chat para un cuerpo dado.

        Orden de decision:
          1. Modo guion: se devuelve la siguiente respuesta programada.
          2. Filtro de herramientas: se conservan todas (devuelve los nombres).
          3. Modo repeticion: se emite la siguiente llamada de la secuencia o
             la salida final cuando ya se emitieron todas.

        Args:
            cuerpo: Cuerpo JSON de la peticion a /api/chat.

        Returns:
            Diccionario de respuesta con `message`, `done`, `done_reason` y
            contadores de tokens/tiempos.
        """
        # Campos comunes a todas las respuestas.
        base = {
            "model": self.modelo,
            "done": True,
            "done_reason": "stop",
            "total_duration": 1_000_000,
            "load_duration": 0,
            "prompt_eval_count": 100,
            "eval_count": 10,
        }

        # 1) Modo guion: siguiente respuesta programada.
        if self.guion:
            return {**base, "message": {"role": "assistant", **self.guion.pop(0)}}

        msgs = cuerpo["messages"]

        # 2) Filtro de herramientas: devuelve los nombres de todas las
        #    herramientas, de modo que el filtro las conserva todas.
        if (
            msgs[-1]["role"] == "user"
            and msgs[-1]["content"].startswith(
                "Your task is to filter the list of tools"
            )
        ):
            nombres = ", ".join(
                t["function"]["name"] for t in cuerpo.get("tools", [])
            )
            return {**base, "message": {"role": "assistant", "content": nombres}}

        # 3) Modo repeticion: se identifica la tarea por la solicitud del
        #    usuario y se emite la siguiente llamada de la secuencia.
        solicitud = next(m["content"] for m in msgs if m["role"] == "user")
        llamadas, final = self.repeticion[solicitud]

        # Cuantas tool_calls se han emitido ya en esta conversacion.
        hechas = sum(
            len(m.get("tool_calls") or [])
            for m in msgs
            if m["role"] == "assistant"
        )

        if hechas < len(llamadas):
            # Aun quedan llamadas: se emite la siguiente.
            fn, args = llamadas[hechas]
            return {
                **base,
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": fn, "arguments": args}}
                    ],
                },
            }

        # Todas las llamadas emitidas: se devuelve la salida final.
        return {**base, "message": {"role": "assistant", "content": final}}

    def __enter__(self):
        """Arranca el hilo del servidor al entrar en el contexto."""
        self._hilo.start()
        return self

    def __exit__(self, *a):
        """Detiene el servidor y libera el puerto al salir del contexto."""
        self.servidor.shutdown()
        self.servidor.server_close()
