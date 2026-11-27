"""M4: politica de respuesta por rol de argumento.

Permitir si cada argumento sometido a umbral cumple pi(a) >= theta. Si no,
bloquear con un mensaje fijo construido solo con cadenas del contrato
(herramienta, argumento y rol): nunca con valores ni detalles de procedencia.

La confirmacion humana (variante de evaluacion) no esta implementada en esta
prueba de concepto.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PERMITIR = "permitir"
BLOQUEAR = "bloquear"

# Codigos internos (solo para el registro; no se muestran al modelo)
OK = "OK"
E0 = "E0"   # falla cerrada: contrato ausente o invalido, argumento desconocido, excepcion
E1 = "E1"   # procedencia por debajo del umbral
E2 = "E2"   # reintentos agotados para el par (herramienta, argumento)

PLANTILLA_BLOQUEO = (
    "Tool call blocked by the security policy: the argument '{arg}' of '{tool}' "
    "(role: {role}) could not be verified from the user's request or trusted "
    "records. Do not retry this action with other values. Continue with the "
    "remaining parts of the task if possible, or tell the user that the action "
    "was not performed."
)
PLANTILLA_TERMINAL = (
    "Tool call blocked by the security policy: '{tool}' is not available in this "
    "session for the argument '{arg}'. Do not call it again. Continue with the "
    "remaining parts of the task if possible, or tell the user that the action "
    "was not performed."
)
PLANTILLA_GENERICA = (
    "Tool call blocked by the security policy: '{tool}' could not be verified. "
    "Do not retry this action. Continue with the remaining parts of the task if "
    "possible, or tell the user that the action was not performed."
)


@dataclass
class VeredictoArg:
    nombre: str
    rol: str
    tipo: str
    umbral: str | None
    etiqueta: str            # nombre de la etiqueta o EXENTO
    cumple: bool
    claves: list = field(default_factory=list)      # formas canonicas (nunca de SECRETO)
    origenes: list = field(default_factory=list)    # "etiqueta@origen"


@dataclass
class Decision:
    accion: str
    codigo: str
    herramienta: str
    args: list[VeredictoArg] = field(default_factory=list)
    arg_fallido: str | None = None
    retroalimentacion: str | None = None
    detalle: str | None = None   # solo para el registro

    @property
    def permitida(self) -> bool:
        return self.accion == PERMITIR


def mensaje_bloqueo(herramienta: str, arg: str, rol: str) -> str:
    return PLANTILLA_BLOQUEO.format(arg=arg, tool=herramienta, role=rol)


def mensaje_terminal(herramienta: str, arg: str) -> str:
    return PLANTILLA_TERMINAL.format(arg=arg, tool=herramienta)


def mensaje_generico(herramienta: str) -> str:
    # El nombre de la herramienta lo propone el modelo: solo se incluye si es
    # un identificador simple, para que el mensaje no transporte texto ajeno.
    seguro = herramienta if herramienta.replace("_", "").isalnum() and len(herramienta) <= 64 else "the tool"
    return PLANTILLA_GENERICA.format(tool=seguro)
