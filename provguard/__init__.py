"""provguard: prototipo del middleware de contratos de capacidad tipados
e inferencia determinista de procedencia (IPA II, TEC).

Modulos (capitulo de diseno):
  M1 interceptor ........ provguard.agentdojo_adapter.GuardedToolsExecutor
  M2 contratos .......... provguard.contratos
  M3 resolvedor ......... provguard.resolvedor + provguard.tipos
  M4 politica ........... provguard.politica
  M5 registro ........... provguard.registro
"""
from .etiquetas import Etiqueta
from .parametros import Parametros
from .contratos import Contratos
from .monitor import Monitor, Sesion

__all__ = ["Etiqueta", "Parametros", "Contratos", "Monitor", "Sesion"]
__version__ = "0.1.0"
