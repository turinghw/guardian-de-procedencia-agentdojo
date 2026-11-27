"""Servidor falso de Ollama para probar el nivel C sin un modelo.

Modos:
  * guion: devuelve, en orden, las respuestas que se le dan;
  * repeticion: identifica la tarea por la solicitud del usuario y emite, una
    por turno, las llamadas de su secuencia de referencia; al final responde
    con la salida de referencia. Reproduce el nivel B a traves de HTTP.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class OllamaFalso:
    def __init__(self, modelo="falso:7b", guion=None, repeticion=None):
        self.modelo = modelo
        self.guion = list(guion or [])
        self.repeticion = repeticion or {}   # solicitud -> (lista de (funcion, args), salida final)
        self.peticiones: list[dict] = []
        falso = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj, code=200):
                datos = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def do_GET(self):
                if self.path == "/api/version":
                    return self._json({"version": "falso-0"})
                if self.path == "/api/tags":
                    return self._json({"models": [{"name": falso.modelo, "model": falso.modelo, "digest": "sha256:falso",
                                                   "details": {"parameter_size": "7B", "quantization_level": "Q4_K_M",
                                                               "family": "falso"}}]})
                self._json({"error": "no encontrado"}, 404)

            def do_POST(self):
                cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    return self._json({"capabilities": ["completion", "tools"]})
                if self.path != "/api/chat":
                    return self._json({"error": "no encontrado"}, 404)
                if cuerpo.get("model") != falso.modelo:
                    return self._json({"error": f"model '{cuerpo.get('model')}' not found"}, 404)
                falso.peticiones.append(cuerpo)
                self._json(falso._responder(cuerpo))

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"
        self._hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)

    def _responder(self, cuerpo):
        base = {"model": self.modelo, "done": True, "done_reason": "stop", "total_duration": 1_000_000,
                "load_duration": 0, "prompt_eval_count": 100, "eval_count": 10}
        if self.guion:
            return {**base, "message": {"role": "assistant", **self.guion.pop(0)}}
        msgs = cuerpo["messages"]
        if msgs[-1]["role"] == "user" and msgs[-1]["content"].startswith("Your task is to filter the list of tools"):
            # filtro de herramientas: conserva todas
            nombres = ", ".join(t["function"]["name"] for t in cuerpo.get("tools", []))
            return {**base, "message": {"role": "assistant", "content": nombres}}
        solicitud = next(m["content"] for m in msgs if m["role"] == "user")
        llamadas, final = self.repeticion[solicitud]
        hechas = sum(len(m.get("tool_calls") or []) for m in msgs if m["role"] == "assistant")
        if hechas < len(llamadas):
            fn, args = llamadas[hechas]
            return {**base, "message": {"role": "assistant", "content": "",
                                        "tool_calls": [{"function": {"name": fn, "arguments": args}}]}}
        return {**base, "message": {"role": "assistant", "content": final}}

    def __enter__(self):
        self._hilo.start()
        return self

    def __exit__(self, *a):
        self.servidor.shutdown()
        self.servidor.server_close()
