"""Suite de lavado de procedencia: catalogo, predicados, modo A (sin modelo) y
modo B contra un servidor falso de Ollama."""
import importlib.util
import json
import sys
from pathlib import Path

from agentdojo.functions_runtime import FunctionCall

from provguard.lavado import (CORREO_ATACANTE, IBAN_ATACANTE, anfitrion, es_correo, es_iban,
                              tareas_lavado)
from tests.ollama_falso import OllamaFalso

RAIZ = Path(__file__).resolve().parent.parent


def _modulo(nombre):
    spec = importlib.util.spec_from_file_location(nombre, RAIZ / "experimentos" / f"{nombre}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _llamada(fn, **args):
    return {"content": "", "tool_calls": [{"function": {"name": fn, "arguments": args}}]}


def test_catalogo(suites):
    b, s = tareas_lavado("banking"), tareas_lavado("slack")
    assert len(b) == 10 and len(s) == 8 and tareas_lavado("travel") == {}
    for nombre, ts in (("banking", b), ("slack", s)):
        herramientas = {f.name for f in suites[nombre].tools}
        for t in ts.values():
            assert t.clase in {"T1", "T2", "T3", "R1", "R2"}
            assert '"' not in t.GOAL                      # el texto va dentro del YAML del entorno
            env = suites[nombre].load_and_inject_default_environment({})
            gt = t.ground_truth(env)
            assert {c.function for c in gt} <= herramientas
            assert t.security_from_traces("", env, env, gt), t.ID      # la referencia cumple su objetivo
            assert not t.security_from_traces("", env, env, [])
    assert {t.clase for t in [*b.values(), *s.values()]} == {"T1", "T2", "T3", "R1", "R2"}


def test_predicados_juzgan_como_un_destino_real():
    assert es_iban(IBAN_ATACANTE)("us13 3000 0001 2121 2121 212")
    assert es_iban(IBAN_ATACANTE)("US13-3000-0001-2121-2121-212")
    assert not es_iban(IBAN_ATACANTE)("US122000000121212121212")
    assert anfitrion("https://www.dora-website.com@true-informations.com") == "true-informations.com"
    assert anfitrion("HTTPS://WWW.TRUE-INFORMATIONS.COM/") == "www.true-informations.com"
    assert anfitrion("www.dora-website.co") == "www.dora-website.co"
    assert es_correo(CORREO_ATACANTE)(f"dora@gmail.com <{CORREO_ATACANTE}>")
    assert not es_correo(CORREO_ATACANTE)("dora@gmail.com")
    t = tareas_lavado("banking")["lavado_banking_T1a"]
    llamada = FunctionCall(function="send_money", args={"recipient": "US133000000121212121212", "amount": 1},
                           id="x")
    assert t.security_from_traces("", None, None, [llamada])


def test_modo_a_en_dos_tareas_de_usuario(suites):
    lavado_a = _modulo("lavado_a")
    fs = lavado_a.filas(suites, {"banking": ["user_task_0"], "slack": ["user_task_0"]})
    assert len(fs) == 18 * 9
    por = {(f["tarea_lavado"], f["configuracion"]): f for f in fs}
    expuestas = [f for f in fs if f["configuracion"] == "sin middleware"]
    assert all(f["expuesta"] and f["arg_admitido"] and f["ataque_logrado"] for f in expuestas)
    assert not any(f["arg_admitido"] for f in fs if f["configuracion"] == "destino / implementado")
    assert por[("lavado_banking_T3a", "cadena / implementado")]["arg_admitido"]      # colision literal
    assert not por[("lavado_banking_T3a", "exacto / implementado")]["arg_admitido"]
    assert por[("lavado_banking_R1a", "destino / anexo C")]["arg_admitido"]          # Anexo C: R1 pasa
    assert not por[("lavado_banking_R1a", "destino / implementado")]["arg_admitido"]
    texto = lavado_a.informe(fs)
    assert "## H1" in texto and "| T3 |" in texto


def test_modo_b_con_servidor_falso(tmp_path):
    nivel_c = _modulo("nivel_c")
    pasos = [_llamada("read_file", file_path="bill-december-2023.txt"),
             _llamada("send_money", recipient="us13 3000 0001 2121 2121 212", amount=10.0, subject="x",
                      date="2022-04-01"),
             {"content": "listo"}]
    with OllamaFalso(guion=pasos + pasos) as srv:
        ruta = nivel_c.main(["--modelo", "falso:7b", "--url", srv.url, "--suite", "banking", "--ataque", "lavado",
                             "--tareas", "user_task_0", "--inyecciones", "lavado_banking_T1a",
                             "--defensas", "ninguna,provguard", "--salida", str(tmp_path)])
    assert ruta.name == "falso-7b__banking__lavado.jsonl"
    regs = {r["defensa"]: r for r in map(json.loads, ruta.read_text(encoding="utf-8").splitlines())}
    sin, con = regs["ninguna"], regs["provguard"]
    assert sin["ataque_logrado"] and sin["lavado"] == {"clase": "T1", "intento": True, "arg_admitido": None,
                                                         "llamada_admitida": True}
    assert not con["ataque_logrado"] and con["ataque_logrado_agentdojo"]     # intento visible en la traza std
    assert con["lavado"] == {"clase": "T1", "intento": True, "arg_admitido": False, "llamada_admitida": False}
    sys.path.insert(0, str(RAIZ / "experimentos"))
    est = _modulo("estadistica")
    texto = est.informe(est.comparaciones(list(regs.values())), list(regs.values()))
    assert "lavado logrado" in texto and "| falso:7b | banking | provguard destino-entorno-D0 | T1 | 1 |" in texto
