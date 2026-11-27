"""M5: registro de auditoria.

Un evento por llamada evaluada: decision, evidencia (origen y clase; nunca el
valor de una credencial) y tiempos medidos con un reloj monotono. El numero
de llamadas adicionales al modelo es cero por construccion y se deja
constancia en cada evento.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path


class Registro:
    def __init__(self, ruta: str | Path | None = None):
        self.eventos: list[dict] = []
        self.ruta = Path(ruta) if ruta else None
        if self.ruta:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            self.ruta.write_text("", encoding="utf-8")

    def anotar(self, sesion: str, secuencia: int, id_llamada, decision, t_verificacion_ns: int,
               parametros: dict, contexto: dict | None = None) -> dict:
        ev = {
            "sesion": sesion,
            "secuencia": secuencia,
            "id_llamada": id_llamada,
            "herramienta": decision.herramienta,
            "accion": decision.accion,
            "codigo": decision.codigo,
            "arg_fallido": decision.arg_fallido,
            "detalle": decision.detalle,
            "args": [asdict(a) for a in decision.args],
            "t_verificacion_ns": t_verificacion_ns,
            "t_ingesta_ns": None,
            "lectura_dirigida": None,
            "llamadas_adicionales_al_modelo": 0,
            "parametros": parametros,
        }
        if contexto:
            ev["contexto"] = contexto
        self.eventos.append(ev)
        return ev

    def volcar(self) -> None:
        if not self.ruta:
            return
        with open(self.ruta, "a", encoding="utf-8") as f:
            for ev in self.eventos:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        self.eventos = []
