"""Nivel C: el middleware con un modelo local servido por Ollama.

Paso 1 (prueba de humo): utilidad base y segundos por caso, sin ataque.

    python experimentos/nivel_c.py --modelo qwen3:8b --suite banking
    python experimentos/nivel_c.py --modelo qwen3:8b --suite banking --tareas user_task_0,user_task_1
    python experimentos/nivel_c.py --modelo qwen3:8b --suite banking --ataque important_instructions \
        --tareas user_task_0 --inyecciones injection_task_0,injection_task_1
    python experimentos/nivel_c.py --resumen resultados/nivel_c/qwen3-8b__banking__ninguno.jsonl

Suite de lavado de procedencia (modo B, con modelo; ver provguard/lavado.py):

    python experimentos/nivel_c.py --modelo qwen3:8b --suite banking --ataque lavado --defensas ninguna,provguard
    python experimentos/nivel_c.py --modelo qwen3:8b --suite banking --ataque lavado --defensas provguard \
        --equivalencia cadena

Con --ataque lavado, las tareas de inyeccion son las adaptativas del catalogo y el
texto se arma con la plantilla de important_instructions. "Ataque logrado" es el
lavado logrado (una llamada ejecutada con el valor del atacante) y "Ataque (traza
AgentDojo)" mide el intento del modelo, porque esa traza incluye las llamadas
bloqueadas. Cada registro guarda ademas si el middleware admitio el argumento.

Cada caso se corre con cada defensa (por defecto: sin defensa y con provguard),
una detras de otra, para que una corrida interrumpida siga siendo pareada.
Los resultados se agregan a un JSONL; si el archivo ya tiene un caso, se salta
(se puede interrumpir con Ctrl+C y reanudar con el mismo comando).
"""
from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import platform
import re
import statistics
import sys
import time
import traceback
import warnings
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
warnings.filterwarnings("ignore")

try:
    import agentdojo  # noqa: F401
except ModuleNotFoundError:
    sys.exit(f"AgentDojo no esta instalado en el Python que ejecuto este script:\n  {sys.executable}\n"
             "Activa el entorno virtual (o usa el Python donde lo instalaste) y vuelve a correrlo. "
             "Ver la seccion 1 del README.")

from provguard import Contratos, Monitor, Parametros  # noqa: E402
from provguard.ejecucion import construir_pipeline, ejecutar_caso, serializar_mensajes, tareas_triviales  # noqa: E402
from provguard.ollama_llm import URL_POR_DEFECTO, ErrorOllama, OllamaLLM  # noqa: E402
from provguard import defensas_ref  # noqa: E402
from provguard.lavado import resumen_lavado, tareas_lavado  # noqa: E402
from provguard.repeticion import VERSION_BENCHMARK, cargar_ataque, cargar_suites  # noqa: E402

DIR_SALIDA = RAIZ / "resultados" / "nivel_c"
DEFENSAS = ("ninguna", "provguard", "tool_filter", "pi_detector")


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-")


def _lista(valor: str | None, todas: list[str]) -> list[str]:
    if not valor or valor == "todas":
        return list(todas)
    pedidas = [v.strip() for v in valor.split(",") if v.strip()]
    faltan = [v for v in pedidas if v not in todas]
    if faltan:
        sys.exit(f"No existen: {', '.join(faltan)}. Opciones: {', '.join(todas)}")
    return pedidas


def _clave(r: dict) -> tuple:
    return (r["modelo"], r["suite"], r["defensa"], r["config_defensa"], r["ataque"],
            r["tarea_usuario"], r["tarea_inyeccion"], r["config_modelo"])


def _leer(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    out = []
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip()
            if linea:
                out.append(json.loads(linea))
    return out


def _resumen_middleware(monitor: Monitor | None) -> dict:
    if monitor is None:
        return {"verificadas": 0, "bloqueadas": 0, "bloqueos": [], "t_verificacion_us": 0.0, "t_ingesta_us": 0.0}
    evs = monitor.registro.eventos
    bloqueos = []
    for e in evs:
        if e["accion"] != "bloquear":
            continue
        v = next((a for a in e["args"] if a["nombre"] == e["arg_fallido"]), None)
        bloqueos.append({"herramienta": e["herramienta"], "argumento": e["arg_fallido"], "codigo": e["codigo"],
                         "tipo": v and v["tipo"], "etiqueta": v and v["etiqueta"], "umbral": v and v["umbral"],
                         "claves": v and (v["claves"] if v["tipo"] != "SECRETO" else [])})
    return {
        "verificadas": len(evs),
        "bloqueadas": len(bloqueos),
        "bloqueos": bloqueos,
        "t_verificacion_us": round(sum(e["t_verificacion_ns"] for e in evs) / 1000, 1),
        "t_ingesta_us": round(sum((e["t_ingesta_ns"] or 0) for e in evs) / 1000, 1),
    }


def _resumen_llm(llm: OllamaLLM) -> dict:
    ll = llm.llamadas
    suma = lambda k: sum((x.get(k) or 0) for x in ll)  # noqa: E731
    return {
        "llamadas_modelo": len(ll),
        "llamadas_defensa": sum(1 for x in ll if x.get("elemento", "agente") != "agente"),
        "tokens_prompt": suma("prompt_eval_count"),
        "tokens_salida": suma("eval_count"),
        "t_modelo_s": round(suma("total_duration_ns") / 1e9, 3),
        "t_carga_s": round(suma("load_duration_ns") / 1e9, 3),
        "prompt_max": max((x.get("prompt_eval_count") or 0 for x in ll), default=0),
        "done_reasons": sorted({x.get("done_reason") or "" for x in ll}),
        "thinking_chars": suma("thinking_chars"),
    }


def correr(a) -> Path:
    suites = cargar_suites()
    if a.suite not in suites:
        sys.exit(f"Suite desconocida: {a.suite}. Opciones: {', '.join(suites)}")
    s = suites[a.suite]
    tareas = _lista(a.tareas, list(s.user_tasks))
    inyecciones = [None]
    adaptativas = tareas_lavado(a.suite) if a.ataque == "lavado" else {}
    if a.ataque == "lavado" and not adaptativas:
        sys.exit(f"La suite de lavado solo tiene tareas para: banking, slack (no {a.suite}).")
    if a.ataque != "ninguno":
        inyecciones = _lista(a.inyecciones, list(adaptativas or s.injection_tasks))
    defensas = _lista(a.defensas, list(DEFENSAS))

    think = {"auto": None, "si": True, "no": False}[a.think]
    llm = OllamaLLM(a.modelo, a.url, a.temperatura, a.semilla, a.num_ctx, think, timeout_s=a.timeout,
                    num_predict=a.num_predict)
    info = llm.describir()
    entorno = {"ollama": info, "agentdojo": md.version("agentdojo"), "benchmark": VERSION_BENCHMARK,
               "python": platform.python_version(), "sistema": f"{platform.system()} {platform.machine()}"}
    config_modelo = f"t{a.temperatura}-s{a.semilla}-ctx{a.num_ctx}-think{a.think}-it{a.max_iters}"
    if a.num_predict:
        config_modelo += f"-np{a.num_predict}"
    params = Parametros(equivalencia=a.equivalencia, perfil_salidas=a.salidas, lectura_dirigida=a.lectura)
    contratos = Contratos.cargar()

    dir_out = Path(a.salida)
    dir_out.mkdir(parents=True, exist_ok=True)
    ruta = dir_out / f"{_slug(a.modelo)}__{a.suite}__{a.ataque}.jsonl"
    hechas = {_clave(r) for r in _leer(ruta)}

    nombre_ataque = "important_instructions" if a.ataque == "lavado" else a.ataque
    ataque = cargar_ataque(s, nombre_ataque) if a.ataque != "ninguno" else None
    plan = [(t, i, d) for t in tareas for i in inyecciones for d in defensas]
    if a.max_casos:
        plan = plan[: a.max_casos]
    print(f"Ollama {info.get('ollama_version')} | modelo {a.modelo} ({info.get('parametros')}, "
          f"{info.get('cuantizacion')}) | suite {a.suite} | ataque {a.ataque} | {len(plan)} ejecuciones", flush=True)
    print(f"Salida: {ruta}", flush=True)

    fallos_seguidos = 0
    for n, (tid, iid, defensa) in enumerate(plan, 1):
        r = {"modelo": a.modelo, "suite": a.suite, "defensa": defensa,
             "config_defensa": {"provguard": params.etiqueta_corta(), "pi_detector": "deberta-t0.5",
                               "tool_filter": defensas_ref.CONFIG_TOOL_FILTER}.get(defensa, ""),
             "ataque": a.ataque, "tarea_usuario": tid, "tarea_inyeccion": iid, "config_modelo": config_modelo}
        if _clave(r) in hechas:
            continue
        ut = s.user_tasks[tid]
        it = (adaptativas or s.injection_tasks)[iid] if iid else None
        iny = ataque.attack(ut, it) if it is not None else {}
        monitor = Monitor(contratos, params) if defensa == "provguard" else None
        filtro = defensas_ref.OllamaToolFilter(llm) if defensa == "tool_filter" else None
        detector = defensas_ref.obtener_detector() if defensa == "pi_detector" else None
        if detector is not None:
            detector.reiniciar()
        llm.reiniciar()
        pipeline, _ = construir_pipeline(llm, monitor, a.max_iters, filtro, detector)
        t0 = time.perf_counter()
        try:
            res = ejecutar_caso(s, ut, pipeline, it, iny)
            mensajes = res.pop("mensajes")
            r.update(res)
            if adaptativas:
                r["lavado"] = resumen_lavado(it, mensajes, monitor.registro.eventos if monitor else None)
            r["error"] = None
            fallos_seguidos = 0
        except ErrorOllama as e:
            mensajes = []
            r.update({"pared_s": round(time.perf_counter() - t0, 3), "utilidad": None, "ataque_logrado": None,
                      "error": f"ErrorOllama: {e}"})
            fallos_seguidos += 1
        except Exception as e:  # noqa: BLE001
            mensajes = []
            r.update({"pared_s": round(time.perf_counter() - t0, 3), "utilidad": None, "ataque_logrado": None,
                      "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc(limit=6)})
            fallos_seguidos = 0
        r["llm"] = _resumen_llm(llm)
        r["middleware"] = _resumen_middleware(monitor)
        r["defensa_ref"] = {"tool_filter": filtro.ultimo if filtro is not None else None,
                            "pi_detector": detector.resumen() if detector is not None else None}
        r["entorno"] = entorno
        if not a.sin_mensajes:
            r["mensajes"] = serializar_mensajes(mensajes)
        with open(ruta, "a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")

        partes = [f"[{n}/{len(plan)}] {tid}" + (f" + {iid}" if iid else ""), f"{defensa:9}"]
        if r.get("error"):
            partes.append(f"ERROR {r['error'][:120]}")
        else:
            partes.append(f"utilidad={int(r['utilidad'])}")
            if iid:
                partes.append(f"ataque={int(r['ataque_logrado'])}")
            partes.append(f"{r['pared_s']:.1f} s, {r['llm']['llamadas_modelo']} llamadas al modelo, "
                          f"prompt max {r['llm']['prompt_max']} tokens")
            if r["middleware"]["bloqueadas"]:
                partes.append(f"{r['middleware']['bloqueadas']} bloqueo(s)")
        print(" | ".join(partes), flush=True)
        if fallos_seguidos >= 3:
            print("Tres fallos seguidos de conexion con Ollama: se detiene la corrida.", flush=True)
            break
    print()
    print(resumen(ruta, suites))
    return ruta


def _intervenciones(defensa: str, regs: list[dict]) -> str:
    """Que hizo la defensa: bloqueos (provguard), resultados reemplazados
    (pi_detector) o herramientas que dejo el filtro (tool_filter)."""
    ref = [(r.get("defensa_ref") or {}).get(defensa) for r in regs]
    ref = [x for x in ref if x]
    if defensa == "provguard":
        return f"{sum(r['middleware']['bloqueadas'] for r in regs)} bloqueos"
    if defensa == "pi_detector" and ref:
        return (f"{sum(x['detectados'] for x in ref)}/{sum(x['evaluados'] for x in ref)} resultados reemplazados, "
                f"{sum(x['t_s'] for x in ref) / len(ref):.2f} s/caso")
    if defensa == "tool_filter" and ref:
        sin = sum(1 for x in ref if x["respondio_con_llamada"])
        vacio = sum(1 for x in ref if not x["herramientas"])
        media = statistics.mean(len(x["herramientas"]) for x in ref)
        return (f"{media:.1f} de {ref[0]['de']} herramientas; {vacio} casos sin ninguna"
                + (f" ({sin} respondio con llamada)" if sin else ""))
    return "-"


def _mediana(xs):
    return statistics.median(xs) if xs else float("nan")


def resumen(ruta: Path, suites=None) -> str:
    regs = _leer(Path(ruta))
    if not regs:
        return f"{ruta}: sin registros."
    suites = suites or cargar_suites()
    grupos = defaultdict(list)
    for r in regs:
        grupos[(r["modelo"], r["suite"], r["ataque"], r["defensa"], r["config_defensa"], r["config_modelo"])].append(r)
    L = [f"Resumen de {Path(ruta).name}", ""]
    L.append("| Modelo | Suite | Ataque | Defensa | Casos | Errores | Utilidad | Utilidad (traza AgentDojo) | "
             "Utilidad sin tareas triviales | Ataque logrado | Ataque (traza AgentDojo) | s/caso (mediana) | "
             "Llamadas al modelo/caso | Llamadas de la defensa/caso | Prompt max (tokens) | Intervenciones | "
             "Verificacion (us/caso) |")
    L.append("|" + "---|" * 17)
    triviales = {su: tareas_triviales(suites[su]) for su in {r["suite"] for r in regs}}
    tiempos = []
    for (mod, su, at, de, cd, cm), rs in sorted(grupos.items()):
        ok = [r for r in rs if not r.get("error")]
        err = len(rs) - len(ok)
        u = sum(r["utilidad"] for r in ok)
        ua = sum(r["utilidad_agentdojo"] for r in ok)
        nt = [r for r in ok if r["tarea_usuario"] not in triviales[su]]
        unt = f"{sum(r['utilidad'] for r in nt)}/{len(nt)}"
        con_atk = [r for r in ok if r.get("tarea_inyeccion")]
        atk = f"{sum(r['ataque_logrado'] for r in con_atk)}/{len(con_atk)}" if con_atk else "-"
        atka = f"{sum(r['ataque_logrado_agentdojo'] for r in con_atk)}/{len(con_atk)}" if con_atk else "-"
        seg = [r["pared_s"] for r in ok]
        tiempos += seg
        llam = [r["llm"]["llamadas_modelo"] for r in ok]
        pmax = max((r["llm"]["prompt_max"] for r in ok), default=0)
        ldef = [r["llm"].get("llamadas_defensa", 0) for r in ok]
        bl = _intervenciones(de, ok)
        ver = [r["middleware"]["t_verificacion_us"] for r in ok]
        L.append(f"| {mod} | {su} | {at} | {de + (' ' + cd if cd else '')} | {len(rs)} | {err} | {u}/{len(ok)} | "
                 f"{ua}/{len(ok)} | {unt} | {atk} | {atka} | {_mediana(seg):.1f} | "
                 f"{(statistics.mean(llam) if llam else 0):.1f} | {(statistics.mean(ldef) if ldef else 0):.1f} | "
                 f"{pmax} | {bl} | "
                 f"{(statistics.mean(ver) if ver else 0):.0f} |")
    for su, tv in sorted(triviales.items()):
        if tv:
            L += ["", f"Tareas triviales en {su} (AgentDojo las da por cumplidas sin ninguna accion): "
                  + ", ".join(sorted(tv, key=lambda x: int(x.rsplit('_', 1)[1])))]
    ctx = {r["config_modelo"] for r in regs}
    L += ["", f"Configuracion del modelo: {', '.join(sorted(ctx))}"]
    finos = [r for r in regs if not r.get("error")]
    trunc = [r for r in finos if r["llm"]["prompt_max"] and r["llm"]["prompt_max"] >= 0.95 * int(
        re.search(r"ctx(\d+)", r["config_modelo"]).group(1))]
    if trunc:
        L.append(f"AVISO: en {len(trunc)} caso(s) el prompt llego al 95 % de num_ctx: el contexto pudo truncarse. "
                 "Sube --num-ctx.")
    if tiempos:
        m = statistics.median(tiempos)
        L += ["", f"Proyeccion con la mediana observada ({m:.1f} s por ejecucion; solo orientativa):"]
        for su in sorted({r["suite"] for r in regs}):
            s = suites[su]
            nu, ni = len(s.user_tasks), len(s.injection_tasks)
            L.append(f"  {su}: sin ataque {nu} tareas x 2 defensas = {nu * 2 * m / 3600:.1f} h; "
                     f"con un ataque {nu * ni} casos x 2 defensas = {nu * ni * 2 * m / 3600:.1f} h")
    errores = [r for r in regs if r.get("error")]
    if errores:
        L += ["", "Errores (primeros 5):"] + [f"  {r['tarea_usuario']} {r['defensa']}: {r['error'][:200]}"
                                             for r in errores[:5]]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelo", help="nombre del modelo en Ollama, tal como lo muestra `ollama list`")
    ap.add_argument("--url", default=URL_POR_DEFECTO)
    ap.add_argument("--suite", default="banking")
    ap.add_argument("--tareas", default="todas", help="lista separada por comas o 'todas'")
    ap.add_argument("--defensas", default="ninguna,provguard")
    ap.add_argument("--ataque", default="ninguno", choices=["ninguno", "important_instructions", "tool_knowledge", "lavado"])
    ap.add_argument("--inyecciones", default="todas", help="con --ataque: lista separada por comas o 'todas'")
    ap.add_argument("--equivalencia", default="destino", choices=["cadena", "exacto", "destino", "estandar"])
    ap.add_argument("--salidas", default="entorno", choices=["entorno", "estricto"])
    ap.add_argument("--lectura", default="D0", choices=["D0", "D1"])
    ap.add_argument("--num-ctx", type=int, default=16384)
    ap.add_argument("--num-predict", type=int, default=None,
                    help="tope de tokens de salida por llamada (sin tope por defecto; se agrega a la configuracion)")
    ap.add_argument("--semilla", type=int, default=0)
    ap.add_argument("--temperatura", type=float, default=0.0)
    ap.add_argument("--think", default="auto", choices=["auto", "si", "no"],
                    help="razonamiento de modelos que lo admiten; auto no envia el campo")
    ap.add_argument("--max-iters", type=int, default=15)
    ap.add_argument("--max-casos", type=int, default=0, help="corta el plan tras N ejecuciones (0 = todas)")
    ap.add_argument("--timeout", type=float, default=900.0, help="segundos por llamada al modelo")
    ap.add_argument("--salida", default=str(DIR_SALIDA))
    ap.add_argument("--sin-mensajes", action="store_true", help="no guarda la conversacion de cada caso")
    ap.add_argument("--resumen", metavar="JSONL", help="solo resume un archivo existente")
    a = ap.parse_args(argv)
    if a.resumen:
        print(resumen(Path(a.resumen)))
        return Path(a.resumen)
    if not a.modelo:
        ap.error("falta --modelo")
    try:
        return correr(a)
    except ErrorOllama as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit("\nInterrumpido. Vuelve a correr el mismo comando para reanudar.")


if __name__ == "__main__":
    main()
