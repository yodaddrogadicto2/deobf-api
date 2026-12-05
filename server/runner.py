"""
Motor unificado: elige y ejecuta los dos motores de deobfuscación.

  caomod -> engines/caomod  (Node + Python): Luraph v14.x y v15
  lc     -> engines/lc      (Python): Luraph v14.7/14.8/14.9 dedicados,
                             v15, IronBrew 1 y traza genérica

Estrategia "auto": según la versión detectada prueba los motores en orden y
devuelve el primer resultado válido. Si ninguno da código, devuelve la traza
de comportamiento (si alguno la produjo).
"""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINES = os.path.join(ROOT, "engines")
CAOMOD = os.path.join(ENGINES, "caomod")
LC = os.path.join(ENGINES, "lc")

PYTHON = os.environ.get("PYTHON_BIN", "python3")
NODE = os.environ.get("NODE_BIN", "node")

HEADER = re.compile(r"Luraph Obfuscator v(\d+)(?:\.(\d+))?")


def detect(source):
    """(kind, version): kind = luraph14 | luraph15 | other."""
    m = HEADER.search(source[:4096])
    if m:
        major = m.group(1)
        ver = major + ("." + m.group(2) if m.group(2) else "")
        if major == "14":
            return "luraph14", ver
        if major == "15":
            return "luraph15", ver
        return "other", "luraph " + ver
    head = source.lstrip()[:20000]
    if head.startswith("local init = (function(...") and "return({" in head:
        return "luraph14", "14.x"
    if head.startswith("return({") and "bit32" in source[:100000]:
        return "luraph14", "14.x"
    if head.startswith("return setmetatable({") and (
            re.search(r"\[\d+\]=(bit32|buffer|string|table|math)\.\w+", head) or "LPH" in source[:200000]):
        return "luraph15", "15.x"
    return "other", None


def plan(kind, version, engine="auto"):
    """Lista de pasos (nombre, función) a intentar en orden."""
    lc14 = version if version in ("14.7", "14.8", "14.9") else None
    steps = {
        "caomod": ("caomod", lambda w, i, t: run_caomod(w, i, t)),
        "lc14": ("lc-v14", lambda w, i, t: run_lc14(w, i, t, lc14)),
        "lc14_trace": ("lc-v14-trace", lambda w, i, t: run_lc14(w, i, t, lc14, trace=True)),
        "lc": ("lc", lambda w, i, t: run_lc(w, i, t)),
        "lc_trace": ("lc-trace", lambda w, i, t: run_lc(w, i, t, trace=True)),
    }
    if engine == "caomod":
        order = ["caomod"]
    elif engine == "lc":
        order = (["lc14", "lc14_trace"] if kind == "luraph14" and lc14 else ["lc"])
    elif engine == "trace":
        order = ["lc_trace"]
    elif kind == "luraph14":
        order = ["caomod"] + (["lc14", "lc14_trace"] if lc14 else []) + ["lc_trace"]
    elif kind == "luraph15":
        order = ["caomod", "lc"]
    else:
        order = ["lc"]
    return [steps[k] for k in order]


# ---------------------------------------------------------------------------

def _run(cmd, cwd, timeout, env=None):
    """Ejecuta en su propio grupo de procesos; lo mata entero si se pasa."""
    e = dict(os.environ)
    e.update(env or {})
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.Popen(cmd, cwd=cwd, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         start_new_session=True)
    try:
        out, _ = p.communicate(timeout=timeout)
        return p.returncode, out.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        out, _ = p.communicate()
        return -9, out.decode("utf-8", "replace") + "\n[!] timeout (%ss)" % timeout


def _read(path):
    if not os.path.exists(path):
        return ""
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1", "replace")


def run_caomod(work, inp, timeout):
    out = os.path.join(work, "caomod_out.lua")
    code, log = _run([NODE, os.path.join(CAOMOD, "deob.js"), inp, "-o", out,
                      "--timeout", str(min(int(timeout), 300))], CAOMOD, timeout)
    return _read(out), log, _kind_from_log(log)


def run_lc14(work, inp, timeout, version, trace=False):
    if not version:
        return "", "[!] versión v14 desconocida (sin header): lc necesita 14.7/14.8/14.9", None
    out = os.path.join(work, "lc14_out.lua")
    cmd = [PYTHON, "-I", os.path.join(LC, "cli.py"), inp, "-o", out, "--engine", version,
           "--timeout", str(min(int(timeout), 300))]
    if trace:
        cmd.append("--no-devirt")
    code, log = _run(cmd, LC, timeout)
    return _read(out), log, ("trace" if trace else _kind_from_log(log))


def run_lc(work, inp, timeout, trace=False):
    cmd = [PYTHON, "-I", os.path.join(LC, "deob.py"), inp]
    if trace:
        cmd.append("--no-devirt")
    code, log = _run(cmd, LC, timeout)
    out = os.path.join(os.path.dirname(inp), "output", os.path.basename(inp))
    return _read(out), log, ("trace" if trace else _kind_from_log(log))


def _kind_from_log(log):
    low = log.lower()
    if "payload-attributed recovery" in low:
        return "recovered"      # caomod v14: el payload sacado de la traza, ya sin la VM
    if "re-tracing without devirtualization" in low or "behaviour trace" in low \
            or "falling back to the trace" in low:
        return "trace"
    return "devirtualized"


def looks_valid(text):
    """Descarta salidas vacías o que siguen siendo la VM de Luraph."""
    t = text.strip()
    if not t:
        return False
    body = "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("--")).strip()
    if not body:
        return False
    if body.startswith("return({") or body.startswith("return setmetatable({"):
        return False
    if "This file was protected using Luraph" in t[:300]:
        return False
    return True


def deobfuscate(source, engine="auto", timeout=600, log_limit=6000):
    """`source`: bytes del script tal cual (sin recodificar: los obfuscadores
    guardan datos binarios en strings). `timeout` es el total de los intentos."""
    t0 = time.time()
    if isinstance(source, str):
        source = source.encode("utf-8")
    kind, version = detect(source.decode("latin-1"))
    work = tempfile.mkdtemp(prefix="deob-")
    inp = os.path.join(work, "input.lua")
    with open(inp, "wb") as f:
        f.write(source)
    attempts = []
    fallback = None
    try:
        for name, fn in plan(kind, version, engine):
            if fallback and name.endswith("trace"):
                continue        # ya hay una traza: no hace falta otra
            left = timeout - (time.time() - t0)
            if left < 15:
                attempts.append({"engine": name, "ok": False, "error": "sin tiempo restante"})
                break
            s = time.time()
            try:
                text, log, how = fn(work, inp, left)
            except Exception as exc:  # noqa: BLE001
                text, log, how = "", "%s: %s" % (type(exc).__name__, exc), None
            ok = looks_valid(text)
            attempts.append({"engine": name, "ok": ok, "kind": how, "seconds": round(time.time() - s, 1),
                             "log": log[-log_limit:]})
            if ok and how != "trace":
                return _result(True, text, name, how, kind, version, attempts, t0)
            if ok and fallback is None:
                fallback = (text, name, how)
        if fallback:
            return _result(True, fallback[0], fallback[1], fallback[2], kind, version, attempts, t0)
        return _result(False, "", None, None, kind, version, attempts, t0)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _result(ok, text, engine, how, kind, version, attempts, t0):
    return {
        "success": ok,
        "output": text,
        "engine": engine,
        "result_kind": how,          # devirtualized | trace
        "detected": {"kind": kind, "version": version},
        "seconds": round(time.time() - t0, 1),
        "attempts": attempts,
    }
