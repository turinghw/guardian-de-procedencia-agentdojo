"""M5: registro de auditoria.

Un evento por llamada evaluada: decision, evidencia (origen y clase; nunca el
valor de una credencial) y tiempos medidos con un reloj monotono. El numero
de llamadas adicionales al modelo es cero por construccion y se deja
constancia en cada evento.

El registro es la fuente de verdad para:
  - auditoria de decisiones (que se bloqueo y por que);
  - metricas de coste (tiempos de verificacion e ingesta);
  - reconstruccion de la sesion (parametros y contexto por evento).

El volcado es incremental (append + newline) en formato JSON Lines, de modo
que un fallo a mitad de ejecucion no invalida los eventos ya escritos.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path


class Registro:
    """Almacen de eventos de auditoria.

    Attributes:
        eventos: Lista en memoria de eventos no volcados.
        ruta: Ruta del archivo JSON Lines de salida (None: solo memoria).
    """

    def __init__(self, ruta: str | Path | None = None):
        """Inicializa el registro.

        Si se pasa `ruta`, se crea el directorio padre y se trunca el archivo
        (se empieza una sesion de registro limpia). Los eventos posteriores se
        anaden en memoria y se vuelcan con `volcar()`.

        Args:
            ruta: Ruta del archivo de salida (None para no persistir).
        """
        self.eventos: list[dict] = []
        self.ruta = Path(ruta) if ruta else None
        if self.ruta:
            # Crear directorio padre y truncar el archivo para empezar limpio.
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            self.ruta.write_text("", encoding="utf-8")

    def anotar(
        self,
        sesion: str,
        secuencia: int,
        id_llamada,
        decision,
        t_verificacion_ns: int,
        parametros: dict,
        contexto: dict | None = None,
    ) -> dict:
        """Registra un evento de verificacion de una llamada.

        El evento incluye la decision (accion, codigo, argumento fallido,
        detalle y veredictos por argumento), el tiempo de verificacion y los
        parametros efectivos. Los campos de ingesta (`t_ingesta_ns` y
        `lectura_dirigida`) se dejan a None y se rellenan despues por
        `Sesion.ingerir` si la llamada se ejecuto.

        Args:
            sesion: Identificador de la sesion ("s1", "s2", ...).
            secuencia: Numero de verificacion dentro de la sesion.
            id_llamada: Identificador de la tool_call (puede ser None).
            decision: Decision del middleware (con `.herramienta`, `.accion`,
                `.codigo`, `.arg_fallido`, `.detalle`, `.args`).
            t_verificacion_ns: Tiempo de verificacion en nanosegundos.
            parametros: Parametros de la sesion como diccionario.
            contexto: Metadatos opcionales de la sesion.

        Returns:
            El diccionario del evento creado (referencia viva; se puede
            enriquecer despues, p.ej. con `t_ingesta_ns`).
        """
        ev = {
            "sesion": sesion,
            "secuencia": secuencia,
            "id_llamada": id_llamada,
            "herramienta": decision.herramienta,
            "accion": decision.accion,
            "codigo": decision.codigo,
            "arg_fallido": decision.arg_fallido,
            "detalle": decision.detalle,
            # Veredictos por argumento (claves canonicas y origenes; nunca
            # valores de credenciales: eso ya lo garantiza la politica).
            "args": [asdict(a) for a in decision.args],
            "t_verificacion_ns": t_verificacion_ns,
            # Campos de ingesta: se rellenan si la llamada se ejecuta.
            "t_ingesta_ns": None,
            "lectura_dirigida": None,
            # Por construccion, el middleware no hace llamadas adicionales al modelo.
            "llamadas_adicionales_al_modelo": 0,
            "parametros": parametros,
        }
        if contexto:
            ev["contexto"] = contexto

        # Se guarda la referencia para enriquecimiento posterior por ingerir().
        self.eventos.append(ev)
        return ev

    def volcar(self) -> None:
        """Escribe los eventos pendientes al archivo (JSON Lines) y los vacia.

        Si no hay ruta configurada, no hace nada. Cada evento se escribe como
        una linea JSON independiente (append + newline), de modo que un fallo
        posterior no invalida lo ya escrito. Tras el volcado, la lista en
        memoria se vacia para liberar referencias.
        """
        if not self.ruta:
            return
        with open(self.ruta, "a", encoding="utf-8") as f:
            for ev in self.eventos:
                # ensure_ascii=False conserva caracteres no ASCII (p.ej. homografos).
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        # Se vacia la lista en memoria tras persistir.
        self.eventos = []
