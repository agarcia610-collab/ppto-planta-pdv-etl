#!/usr/bin/env python3
"""Compuerta de calidad automatizada para ppto_planta_pdv (Backend + Frontend + Tests)."""

import py_compile
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
INDEX_HTML = SRC_DIR / "static" / "index.html"
JS_DIR = SRC_DIR / "static" / "js"

errores = []


def ok(msg: str) -> None:
    print(f"  ✅ {msg}")


def fail(msg: str) -> None:
    print(f"  ❌ {msg}")
    errores.append(msg)


def check_python_syntax() -> None:
    print("\n[1/4] Validando sintaxis Python en src/ ...")
    py_files = sorted(SRC_DIR.rglob("*.py"))
    for f in py_files:
        try:
            py_compile.compile(str(f), doraise=True)
        except py_compile.PyCompileError as e:
            fail(f"Error de sintaxis en {f.relative_to(ROOT)}: {e}")
    if not errores:
        ok(f"{len(py_files)} archivos Python compilados sin errores.")


def check_js_balance(code: str, label: str) -> None:
    """Valida balanceo de (), {}, [] soportando strings, comentarios, regex y ${...}."""
    stack = []
    pairs = {")": "(", "}": "{", "]": "["}
    i, n = 0, len(code)
    in_str = None
    in_line_comment = False
    in_block_comment = False
    prev_sig = ""  # último carácter significativo para distinguir regex de división

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue

        if in_str:
            if ch == "\\":
                i += 2
                continue
            if in_str == "`" and ch == "$" and nxt == "{":
                stack.append("${")
                in_str = None
                prev_sig = "{"
                i += 2
                continue
            if ch == in_str:
                in_str = None
                prev_sig = "STR"
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue

        # Detectar literal de expresión regular /.../
        if ch == "/" and prev_sig in ("", "(", ",", "=", ":", "[", "!", "&", "|", "?", "{", "}", ";", "return"):
            i += 1
            in_class = False
            while i < n:
                rc = code[i]
                if rc == "\\":
                    i += 2
                    continue
                if rc == "[":
                    in_class = True
                elif rc == "]":
                    in_class = False
                elif rc == "/" and not in_class:
                    i += 1
                    break
                i += 1
            prev_sig = "REGEX"
            continue

        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue

        if ch in "({[":
            stack.append(ch)
            prev_sig = ch
        elif ch in ")}]":
            if ch == "}" and stack and stack[-1] == "${":
                stack.pop()
                in_str = "`"
                i += 1
                continue
            if not stack or stack[-1] != pairs[ch]:
                fail(f"Desbalanceo de '{ch}' en {label}")
                return
            stack.pop()
            prev_sig = ch
        elif not ch.isspace():
            prev_sig = ch

        i += 1

    if stack:
        fail(f"Símbolos sin cerrar {stack[-3:]} en {label}")
    else:
        ok(f"Balanceo sintáctico válido en {label}")

def check_frontend_modules() -> None:
    print("\n[2/4] Validando integridad de módulos Frontend ...")
    if not INDEX_HTML.exists():
        fail("No existe src/static/index.html")
        return

    html = INDEX_HTML.read_text(encoding="utf-8")
    refs = re.findall(r'<script\s+src="(/static/js/[^"]+)"', html)
    if not refs:
        fail("index.html no referencia ningún módulo en /static/js/")
        return

    for ref in refs:
        rel = ref.lstrip("/").split('?')[0]
        fpath = SRC_DIR / rel
        if not fpath.exists():
            fail(f"Script referenciado no existe en disco: {rel}")
        else:
            ok(f"Módulo enlazado y presente: {rel}")

    din_js = JS_DIR / "dinamica.js"
    if din_js.exists() and "ejUltimoPayload" in din_js.read_text(encoding="utf-8"):
        fail("Acoplamiento detectado: dinamica.js aún referencia ejUltimoPayload")
    else:
        ok("Desacoplamiento confirmado: dinamica.js sin dependencias de ejecutivo.js")


def check_js_syntax() -> None:
    print("\n[3/4] Validando sintaxis de módulos JavaScript ...")
    js_files = sorted(JS_DIR.glob("*.js")) if JS_DIR.exists() else []
    has_node = shutil.which("node") is not None

    for f in js_files:
        rel = str(f.relative_to(ROOT))
        if has_node:
            res = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
            if res.returncode != 0:
                fail(f"Error JS (node --check) en {rel}:\n{res.stderr.strip()}")
            else:
                ok(f"Sintaxis JS certificada (node): {rel}")
        else:
            check_js_balance(f.read_text(encoding="utf-8"), rel)


def check_pytest() -> None:
    print("\n[4/4] Ejecutando pruebas automatizadas (pytest) ...")
    tests_dir = ROOT / "tests"
    if not tests_dir.exists() or not list(tests_dir.glob("test_*.py")):
        ok("Sin archivos test_*.py en tests/ (omitido).")
        return

    res = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT)
    if res.returncode != 0:
        fail("Fallaron pruebas en pytest.")
    else:
        ok("Suite pytest aprobada en verde.")


if __name__ == "__main__":
    print("=== AUDITORÍA DE CALIDAD · ppto_planta_pdv ===")
    check_python_syntax()
    check_frontend_modules()
    check_js_syntax()
    check_pytest()

    print("\n" + "=" * 46)
    if errores:
        print(f"🚫 AUDITORÍA FALLIDA ({len(errores)} hallazgos). Corrige antes de hacer commit.")
        sys.exit(1)
    print("🏆 AUDITORÍA APROBADA AL 100%. Listo para commit / merge.")
