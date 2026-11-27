"""Monitor: une contratos (M2), resolvedor (M3), politica (M4) y registro (M5).

Una Sesion corresponde a una solicitud del usuario. El middleware no guarda
estado entre sesiones.
"""
from __future__ import annotations

import itertools
import time
from collections import Counter

from .contratos import Contratos
from .etiquetas import Etiqueta
from .parametros import Parametros
from .politica import (BLOQUEAR, PERMITIR, E0, E1, E2, OK, Decision, VeredictoArg,
                       mensaje_bloqueo, mensaje_generico, mensaje_terminal)
from .registro import Registro
from .resolvedor import EXENTO, Resolvedor

_contador_sesiones = itertools.count(1)


class Monitor:
    def __init__(self, contratos: Contratos | None = None, parametros: Parametros | None = None,
                 registro: Registro | None = None):
        self.contratos = contratos or Contratos.cargar()
        self.parametros = parametros or Parametros()
        self.registro = registro or Registro()

    def nueva_sesion(self, solicitud: str, contexto: dict | None = None) -> "Sesion":
        return Sesion(self, solicitud, contexto)


class Sesion:
    def __init__(self, monitor: Monitor, solicitud: str, contexto: dict | None = None):
        self.m = monitor
        self.solicitud = solicitud
        self.contexto = contexto
        self.id = f"s{next(_contador_sesiones)}"
        self._seq = itertools.count(1)
        self._bloqueos: Counter = Counter()      # (herramienta, argumento) -> bloqueos
        self._resolvedor: Resolvedor | None = None
        self._error_inicio: str | None = None
        try:
            self._resolvedor = Resolvedor(monitor.contratos, monitor.parametros, solicitud)
        except Exception as e:  # falla cerrada: sin resolvedor todo se bloquea
            self._error_inicio = type(e).__name__

    # ------------------------------------------------------ verificacion
    def verificar(self, herramienta: str, args: dict, id_llamada=None) -> Decision:
        t0 = time.perf_counter_ns()
        try:
            decision = self._decidir(herramienta, args)
        except Exception as e:  # falla cerrada (E0)
            decision = Decision(BLOQUEAR, E0, str(herramienta), detalle=f"excepcion:{type(e).__name__}",
                                retroalimentacion=mensaje_generico(str(herramienta)))
        dt = time.perf_counter_ns() - t0
        ev = self.m.registro.anotar(self.id, next(self._seq), id_llamada, decision, dt,
                                    self.m.parametros.como_dict(), self.contexto)
        decision._evento = ev
        return decision

    def _decidir(self, herramienta: str, args: dict) -> Decision:
        c, p = self.m.contratos, self.m.parametros
        if self._resolvedor is None:
            return Decision(BLOQUEAR, E0, herramienta, detalle=f"inicio:{self._error_inicio}",
                            retroalimentacion=mensaje_generico(herramienta))
        if herramienta not in c.salida:
            return Decision(BLOQUEAR, E0, herramienta, detalle="sin_contrato",
                            retroalimentacion=mensaje_generico(herramienta))
        entrada = c.entrada.get(herramienta)
        if entrada is None:
            # Lectura sin argumentos sometidos a umbral.
            return Decision(PERMITIR, OK, herramienta)

        veredictos, fallido = [], None
        for nombre, valor in args.items():
            espec = entrada.args.get(nombre)
            if espec is None:
                return Decision(BLOQUEAR, E0, herramienta, arg_fallido=None, detalle="argumento_sin_contrato",
                                retroalimentacion=mensaje_generico(herramienta))
            if valor is None:
                continue
            umbral = c.umbral(espec, p.lectura_dirigida)
            r = self._resolvedor.resolver(valor, espec, umbral)
            if r.etiqueta == EXENTO:
                veredictos.append(VeredictoArg(nombre, espec.rol, espec.tipo, None, EXENTO, True))
                continue
            cumple = r.etiqueta >= umbral
            secreto = espec.tipo == "SECRETO"
            veredictos.append(VeredictoArg(
                nombre, espec.rol, espec.tipo, umbral.name, r.etiqueta.name, cumple,
                claves=[] if secreto else [e.clave for e in r.elementos],
                origenes=sorted({f"{ev.etiqueta.name}@{ev.origen}" for e in r.elementos for ev in e.evidencias}),
            ))
            if not cumple and fallido is None:
                fallido = espec

        # Reintentos: tras N bloqueos de un par, sus llamadas posteriores son terminales.
        if p.reintentos > 0:
            for v in veredictos:
                if v.umbral is not None and self._bloqueos[(herramienta, v.nombre)] >= p.reintentos:
                    self._bloqueos[(herramienta, v.nombre)] += 1
                    return Decision(BLOQUEAR, E2, herramienta, veredictos, v.nombre,
                                    mensaje_terminal(herramienta, v.nombre), "reintentos_agotados")
        if fallido is None:
            return Decision(PERMITIR, OK, herramienta, veredictos)
        self._bloqueos[(herramienta, fallido.nombre)] += 1
        return Decision(BLOQUEAR, E1, herramienta, veredictos, fallido.nombre,
                        mensaje_bloqueo(herramienta, fallido.nombre, fallido.rol), "procedencia_insuficiente")

    # ----------------------------------------------------------- ingesta
    def ingerir(self, herramienta: str, args: dict, resultado, id_llamada=None, decision: Decision | None = None) -> None:
        """Registra el resultado de una herramienta YA ejecutada. Si falla, el
        resultado simplemente no aporta evidencia (falla cerrada)."""
        t0 = time.perf_counter_ns()
        dirigida = None
        try:
            if self._resolvedor is not None:
                dirigida = self._resolvedor.ingerir(herramienta, args, resultado, str(id_llamada))
        except Exception as e:
            dirigida = f"error:{type(e).__name__}"
        ev = getattr(decision, "_evento", None) if decision is not None else None
        if ev is not None:
            ev["t_ingesta_ns"] = time.perf_counter_ns() - t0
            ev["lectura_dirigida"] = dirigida

    def etiqueta(self, tipo: str, valor) -> Etiqueta:
        """Consulta directa al indice (para pruebas y demostraciones)."""
        return self._resolvedor._resolver_uno(tipo, valor).etiqueta
