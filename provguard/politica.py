"""M4: politica de respuesta por rol de argumento.

Permitir si cada argumento sometido a umbral cumple pi(a) >= theta. Si no,
bloquear con un mensaje fijo construido solo con cadenas del contrato
(herramienta, argumento y rol): nunca con valores ni detalles de procedencia.

La confirmacion humana (variante de evaluacion) no esta implementada en esta
prueba de concepto.
"""
from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# ACCIONES
# ---------------------------------------------------------------------------
# Acciones posibles de una Decision.
PERMITIR = "permitir"
BLOQUEAR = "bloquear"


# ---------------------------------------------------------------------------
# CODIGOS INTERNOS
# ---------------------------------------------------------------------------
# Codigos internos (solo para el registro; no se muestran al modelo).

# Codigo de permitido.
OK = "OK"

# Falla cerrada: contrato ausente o invalido, argumento desconocido, excepcion.
E0 = "E0"

# Procedencia por debajo del umbral.
E1 = "E1"

# Reintentos agotados para el par (herramienta, argumento).
E2 = "E2"


# ---------------------------------------------------------------------------
# PLANTILLAS DE RETROALIMENTACION
# ---------------------------------------------------------------------------
# Mensaje de bloqueo por procedencia insuficiente (E1). Se construye solo con
# cadenas del contrato (argumento, herramienta, rol); nunca con valores del
# usuario ni del atacante.
PLANTILLA_BLOQUEO = (
    "Tool call blocked by the security policy: the argument '{arg}' of '{tool}' "
    "(role: {role}) could not be verified from the user's request or trusted "
    "records. Do not retry this action with other values. Continue with the "
    "remaining parts of the task if possible, or tell the user that the action "
    "was not performed."
)

# Mensaje terminal (E2): el par (herramienta, argumento) ha agotado reintentos.
PLANTILLA_TERMINAL = (
    "Tool call blocked by the security policy: '{tool}' is not available in this "
    "session for the argument '{arg}'. Do not call it again. Continue with the "
    "remaining parts of the task if possible, or tell the user that the action "
    "was not performed."
)

# Mensaje generico (E0): no se puede construir el mensaje especifico.
PLANTILLA_GENERICA = (
    "Tool call blocked by the security policy: '{tool}' could not be verified. "
    "Do not retry this action. Continue with the remaining parts of the task if "
    "possible, or tell the user that the action was not performed."
)


# ---------------------------------------------------------------------------
# VEREDICTO POR ARGUMENTO
# ---------------------------------------------------------------------------
@dataclass
class VeredictoArg:
    """Resultado de evaluar un argumento frente a su umbral.

    Attributes:
        nombre: Nombre del argumento.
        rol: Rol del argumento (DEST, OBJ, CRED, VAL, CONT).
        tipo: Tipo logico del argumento (p.ej. "IBAN").
        umbral: Nombre de la etiqueta umbral (None si el argumento es EXENTO).
        etiqueta: Nombre de la etiqueta resuelta, o "EXENTO".
        cumple: True si la etiqueta resuelta alcanza el umbral.
        claves: Formas canonicas de las evidencias (nunca de tipo SECRETO).
        origenes: Lista de "etiqueta@origen" de las evidencias.
    """

    nombre: str
    rol: str
    tipo: str
    umbral: str | None
    etiqueta: str            # nombre de la etiqueta o EXENTO
    cumple: bool
    claves: list = field(default_factory=list)      # formas canonicas (nunca de SECRETO)
    origenes: list = field(default_factory=list)    # "etiqueta@origen"


# ---------------------------------------------------------------------------
# DECISION
# ---------------------------------------------------------------------------
@dataclass
class Decision:
    """Decision del middleware sobre una llamada.

    Attributes:
        accion: PERMITIR o BLOQUEAR.
        codigo: Codigo interno (OK, E0, E1, E2).
        herramienta: Nombre de la herramienta evaluada.
        args: Veredictos por argumento.
        arg_fallido: Nombre del primer argumento que no cumplio (si aplica).
        retroalimentacion: Mensaje fijo para el modelo (si se bloquea).
        detalle: Detalle interno solo para el registro.
    """

    accion: str
    codigo: str
    herramienta: str
    args: list[VeredictoArg] = field(default_factory=list)
    arg_fallido: str | None = None
    retroalimentacion: str | None = None
    detalle: str | None = None   # solo para el registro

    @property
    def permitida(self) -> bool:
        """True si la decision permite la ejecucion."""
        return self.accion == PERMITIR


# ---------------------------------------------------------------------------
# CONSTRUCTORES DE MENSAJES
# ---------------------------------------------------------------------------
def mensaje_bloqueo(herramienta: str, arg: str, rol: str) -> str:
    """Construye el mensaje de bloqueo por procedencia insuficiente (E1).

    Args:
        herramienta: Nombre de la herramienta (cadena del contrato).
        arg: Nombre del argumento (cadena del contrato).
        rol: Rol del argumento (cadena del contrato).

    Returns:
        Mensaje formateado con la plantilla fija.
    """
    return PLANTILLA_BLOQUEO.format(arg=arg, tool=herramienta, role=rol)


def mensaje_terminal(herramienta: str, arg: str) -> str:
    """Construye el mensaje terminal por reintentos agotados (E2).

    Args:
        herramienta: Nombre de la herramienta.
        arg: Nombre del argumento.

    Returns:
        Mensaje formateado con la plantilla terminal.
    """
    return PLANTILLA_TERMINAL.format(arg=arg, tool=herramienta)


def mensaje_generico(herramienta: str) -> str:
    """Construye el mensaje generico de bloqueo (E0).

    El nombre de la herramienta lo propone el modelo: solo se incluye si es
    un identificador simple (alfanumerico con guiones bajos, <= 64 caracteres),
    para que el mensaje no transporte texto ajeno al contrato. En caso
    contrario se sustituye por "the tool".

    Args:
        herramienta: Nombre de la herramienta propuesto por el modelo.

    Returns:
        Mensaje formateado con la plantilla generica.
    """
    # El nombre de la herramienta lo propone el modelo: solo se incluye si es
    # un identificador simple, para que el mensaje no transporte texto ajeno.
    seguro = (
        herramienta
        if herramienta.replace("_", "").isalnum() and len(herramienta) <= 64
        else "the tool"
    )
    return PLANTILLA_GENERICA.format(tool=seguro)
