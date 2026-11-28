"""Monitor: une contratos (M2), resolvedor (M3), politica (M4) y registro (M5).

Una Sesion corresponde a una solicitud del usuario. El middleware no guarda
estado entre sesiones.

Arquitectura:
    - Contratos (M2): que argumentos tienen umbral y que campos de salida se indexan.
    - Resolvedor (M3): resuelve el valor de un argumento a una etiqueta de procedencia.
    - Politica (M4): decide PERMITIR/BLOQUEAR y construye el mensaje de retroalimentacion.
    - Registro (M5): persiste cada verificacion/ingesta para auditoria y metricas.
"""
from __future__ import annotations

import itertools
import time
from collections import Counter

# --- Componentes del middleware -------------------------------------------
# Contratos: modelo de contratos de entrada/salida (M2).
from .contratos import Contratos

# Etiqueta: reticula de integridad (USER > REG > NOM > TER > BOTTOM).
from .etiquetas import Etiqueta

# Parametros: configuracion de la sesion (equivalencia, salidas, lectura, reintentos).
from .parametros import Parametros

# Politica (M4):
#   BLOQUEAR / PERMITIR: acciones posibles.
#   E0/E1/E2: codigos de bloqueo (error interno, procedencia insuficiente, reintentos).
#   OK: codigo de permitido.
#   Decision: objeto con accion, codigo, veredictos y retroalimentacion.
#   VeredictoArg: resultado de evaluar un argumento.
#   mensaje_bloqueo/mensaje_generico/mensaje_terminal: plantillas de retroalimentacion.
from .politica import (
    BLOQUEAR,
    PERMITIR,
    E0,
    E1,
    E2,
    OK,
    Decision,
    VeredictoArg,
    mensaje_bloqueo,
    mensaje_generico,
    mensaje_terminal,
)

# Registro: almacen de eventos (M5).
from .registro import Registro

# Resolvedor: resuelve valores a etiquetas; EXENTO marca argumentos sin umbral.
from .resolvedor import EXENTO, Resolvedor


# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# Contador global de sesiones; produce ids unicos ("s1", "s2", ...).
_contador_sesiones = itertools.count(1)


# ---------------------------------------------------------------------------
# MONITOR
# ---------------------------------------------------------------------------
class Monitor:
    """Punto de entrada del middleware.

    Agrupa los componentes (contratos, parametros, registro) y crea sesiones.
    El estado por solicitud vive en la Sesion; el Monitor no guarda estado
    entre sesiones.

    Attributes:
        contratos: Contratos de entrada/salida.
        parametros: Configuracion de la sesion.
        registro: Almacen de eventos para auditoria y metricas.
    """

    def __init__(
        self,
        contratos: Contratos | None = None,
        parametros: Parametros | None = None,
        registro: Registro | None = None,
    ):
        """Inicializa el monitor.

        Args:
            contratos: Contratos ya cargados; si es None, se cargan del disco.
            parametros: Parametros de la sesion; si es None, se usan los por defecto.
            registro: Registro de eventos; si es None, se crea uno nuevo.
        """
        self.contratos = contratos or Contratos.cargar()
        self.parametros = parametros or Parametros()
        self.registro = registro or Registro()

    def nueva_sesion(self, solicitud: str, contexto: dict | None = None) -> "Sesion":
        """Crea una nueva sesion para una solicitud del usuario.

        Args:
            solicitud: Texto de la solicitud del usuario (identifica la sesion).
            contexto: Metadatos opcionales que se adjuntan a cada evento.

        Returns:
            Nueva Sesion.
        """
        return Sesion(self, solicitud, contexto)


# ---------------------------------------------------------------------------
# SESION
# ---------------------------------------------------------------------------
class Sesion:
    """Estado de una solicitud: resuelve valores, decide y registra.

    Attributes:
        m: Monitor al que pertenece la sesion.
        solicitud: Texto de la solicitud del usuario.
        contexto: Metadatos opcionales para el registro.
        id: Identificador unico de la sesion ("s1", "s2", ...).
        _bloqueos: Contador (herramienta, argumento) -> bloqueos, para reintentos.
        _resolvedor: Resolvedor activo (None si fallo al inicializar).
        _error_inicio: Nombre de la excepcion si el resolvedor no se pudo crear.
    """

    def __init__(self, monitor: Monitor, solicitud: str, contexto: dict | None = None):
        """Inicializa la sesion y su resolvedor.

        Si el Resolvedor falla al construirse, la sesion queda en modo
        "falla cerrada": todas las llamadas se bloquearan con codigo E0.

        Args:
            monitor: Monitor al que pertenece la sesion.
            solicitud: Texto de la solicitud del usuario.
            contexto: Metadatos opcionales para el registro.
        """
        self.m = monitor
        self.solicitud = solicitud
        self.contexto = contexto
        self.id = f"s{next(_contador_sesiones)}"

        # Secuencia interna de verificaciones dentro de la sesion.
        self._seq = itertools.count(1)

        # Contador de bloqueos por (herramienta, argumento) para la regla de reintentos.
        self._bloqueos: Counter = Counter()

        # Resolvedor (M3); su construccion puede fallar (falla cerrada).
        self._resolvedor: Resolvedor | None = None
        self._error_inicio: str | None = None
        try:
            self._resolvedor = Resolvedor(
                monitor.contratos, monitor.parametros, solicitud
            )
        except Exception as e:  # falla cerrada: sin resolvedor todo se bloquea
            self._error_inicio = type(e).__name__

    # ------------------------------------------------------ verificacion
    def verificar(self, herramienta: str, args: dict, id_llamada=None) -> Decision:
        """Verifica una llamada y registra la decision.

        Envuelve `_decidir` con:
          - medicion de tiempo de verificacion;
          - captura de excepciones -> Decision de bloqueo E0 (falla cerrada);
          - anotacion del evento en el registro;
          - asociacion del evento a la Decision (`decision._evento`).

        Args:
            herramienta: Nombre de la herramienta.
            args: Argumentos de la llamada.
            id_llamada: Identificador de la tool_call (para trazabilidad).

        Returns:
            Decision con accion (PERMITIR/BLOQUEAR), codigo, veredictos y
            retroalimentacion.
        """
        t0 = time.perf_counter_ns()
        try:
            decision = self._decidir(herramienta, args)
        except Exception as e:  # falla cerrada (E0)
            # Ante cualquier excepcion no controlada, se bloquea con mensaje generico.
            decision = Decision(
                BLOQUEAR,
                E0,
                str(herramienta),
                detalle=f"excepcion:{type(e).__name__}",
                retroalimentacion=mensaje_generico(str(herramienta)),
            )
        dt = time.perf_counter_ns() - t0

        # Se anota el evento en el registro y se enlaza a la decision.
        ev = self.m.registro.anotar(
            self.id,
            next(self._seq),
            id_llamada,
            decision,
            dt,
            self.m.parametros.como_dict(),
            self.contexto,
        )
        decision._evento = ev
        return decision

    def _decidir(self, herramienta: str, args: dict) -> Decision:
        """Logica de decision (sin registro ni captura de excepciones).

        Flujo:
          1. Sin resolvedor -> E0 (falla cerrada).
          2. Herramienta sin contrato de salida -> E0.
          3. Herramienta sin contrato de entrada (lectura pura) -> PERMITIR.
          4. Para cada argumento:
             a. Sin contrato -> E0.
             b. Valor None -> se omite.
             c. Se resuelve el valor a una etiqueta y se compara con el umbral.
             d. EXENTO (sin umbral) -> se aprueba sin evaluacion.
          5. Reintentos agotados -> E2 (terminal).
          6. Algún argumento no cumple -> E1 (procedencia insuficiente).
          7. Todos cumplen -> PERMITIR.

        Args:
            herramienta: Nombre de la herramienta.
            args: Argumentos de la llamada.

        Returns:
            Decision correspondiente.
        """
        c, p = self.m.contratos, self.m.parametros

        # 1) Sin resolvedor: falla cerrada.
        if self._resolvedor is None:
            return Decision(
                BLOQUEAR, E0, herramienta,
                detalle=f"inicio:{self._error_inicio}",
                retroalimentacion=mensaje_generico(herramienta),
            )

        # 2) Herramienta sin contrato de salida: no se puede indexar su resultado.
        if herramienta not in c.salida:
            return Decision(
                BLOQUEAR, E0, herramienta,
                detalle="sin_contrato",
                retroalimentacion=mensaje_generico(herramienta),
            )

        # 3) Sin contrato de entrada: lectura sin argumentos sometidos a umbral.
        entrada = c.entrada.get(herramienta)
        if entrada is None:
            return Decision(PERMITIR, OK, herramienta)

        # 4) Evaluacion argumento a argumento.
        veredictos, fallido = [], None
        for nombre, valor in args.items():
            espec = entrada.args.get(nombre)

            # 4.a) Argumento sin contrato declarado: falla cerrada.
            if espec is None:
                return Decision(
                    BLOQUEAR, E0, herramienta,
                    arg_fallido=None,
                    detalle="argumento_sin_contrato",
                    retroalimentacion=mensaje_generico(herramienta),
                )

            # 4.b) Valores None no se evaluan.
            if valor is None:
                continue

            # 4.c) Umbral efectivo y resolucion del valor.
            umbral = c.umbral(espec, p.lectura_dirigida)
            r = self._resolvedor.resolver(valor, espec, umbral)

            # 4.d) Argumento exento de umbral: se aprueba sin evaluacion.
            if r.etiqueta == EXENTO:
                veredictos.append(
                    VeredictoArg(nombre, espec.rol, espec.tipo, None, EXENTO, True)
                )
                continue

            # Evaluacion: la etiqueta resuelta debe alcanzar el umbral.
            cumple = r.etiqueta >= umbral

            # Los secretos no se registran (solo la etiqueta y el resultado).
            secreto = espec.tipo == "SECRETO"
            veredictos.append(
                VeredictoArg(
                    nombre,
                    espec.rol,
                    espec.tipo,
                    umbral.name,
                    r.etiqueta.name,
                    cumple,
                    claves=[] if secreto else [e.clave for e in r.elementos],
                    origenes=sorted(
                        {
                            f"{ev.etiqueta.name}@{ev.origen}"
                            for e in r.elementos
                            for ev in e.evidencias
                        }
                    ),
                )
            )

            # Se recuerda el primer argumento que no cumple (para E1).
            if not cumple and fallido is None:
                fallido = espec

        # 5) Regla de reintentos: tras N bloqueos de un par, es terminal.
        if p.reintentos > 0:
            for v in veredictos:
                if (
                    v.umbral is not None
                    and self._bloqueos[(herramienta, v.nombre)] >= p.reintentos
                ):
                    self._bloqueos[(herramienta, v.nombre)] += 1
                    return Decision(
                        BLOQUEAR, E2, herramienta, veredictos, v.nombre,
                        mensaje_terminal(herramienta, v.nombre),
                        "reintentos_agotados",
                    )

        # 6) Todos los argumentos cumplen: se permite.
        if fallido is None:
            return Decision(PERMITIR, OK, herramienta, veredictos)

        # 7) Algún argumento no cumple: se bloquea con E1.
        self._bloqueos[(herramienta, fallido.nombre)] += 1
        return Decision(
            BLOQUEAR, E1, herramienta, veredictos, fallido.nombre,
            mensaje_bloqueo(herramienta, fallido.nombre, fallido.rol),
            "procedencia_insuficiente",
        )

    # ----------------------------------------------------------- ingesta
    def ingerir(
        self,
        herramienta: str,
        args: dict,
        resultado,
        id_llamada=None,
        decision: Decision | None = None,
    ) -> None:
        """Registra el resultado de una herramienta YA ejecutada.

        Si la ingesta falla, el resultado simplemente no aporta evidencia
        (falla cerrada: no se indexa nada). Se anota en el evento asociado a la
        decision el tiempo de ingesta y el resultado de la lectura dirigida.

        Args:
            herramienta: Nombre de la herramienta.
            args: Argumentos con los que se ejecuto.
            resultado: Resultado devuelto por la herramienta.
            id_llamada: Identificador de la tool_call.
            decision: Decision que autorizo la ejecucion (opcional).
        """
        t0 = time.perf_counter_ns()
        dirigida = None
        try:
            if self._resolvedor is not None:
                dirigida = self._resolvedor.ingerir(
                    herramienta, args, resultado, str(id_llamada)
                )
        except Exception as e:
            # Falla cerrada: el resultado no se indexa; se registra el error.
            dirigida = f"error:{type(e).__name__}"

        # Si hay decision asociada, se enriquece su evento con metricas de ingesta.
        ev = getattr(decision, "_evento", None) if decision is not None else None
        if ev is not None:
            ev["t_ingesta_ns"] = time.perf_counter_ns() - t0
            ev["lectura_dirigida"] = dirigida

    def etiqueta(self, tipo: str, valor) -> Etiqueta:
        """Consulta directa al indice de procedencia (para pruebas y demos).

        Args:
            tipo: Tipo logico del valor (p.ej. "IBAN").
            valor: Valor a resolver.

        Returns:
            Etiqueta resuelta por el resolvedor.

        Raises:
            AttributeError: Si el resolvedor no se inicializo (falla de inicio).
        """
        return self._resolvedor._resolver_uno(tipo, valor).etiqueta
