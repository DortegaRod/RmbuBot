"""Comprobaciones locales compartidas por el bot y diagnose.py."""

import re
import shutil
import subprocess
import time


def find_runtime():
    """Devuelve el primer motor compatible con yt-dlp y los fallos de detección."""
    candidates = []
    try:
        import deno
        candidates.append(("deno", deno.find_deno_bin()))
    except Exception:  # El paquete opcional puede fallar al localizar su binario.
        pass
    candidates.extend((name, shutil.which(name)) for name in ("deno", "node"))
    issues = []
    for name, path in dict.fromkeys(candidates):
        if not path:
            continue
        try:
            result = subprocess.run([path, "--version"], capture_output=True, text=True,
                                    timeout=5, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            issues.append(f"{path} no se pudo ejecutar ({type(exc).__name__})")
            continue
        match = re.match(r"(?:deno |v)(\d+)\.(\d+)\.(\d+)", result.stdout)
        minimum = (2, 3, 0) if name == "deno" else (22, 0, 0)
        if not match or tuple(map(int, match.groups())) < minimum:
            issues.append(f"{path} requiere actualización o no informa de su versión")
            continue
        return {name: {"path": str(path)}}, issues
    return {}, issues


YOUTUBE_VERIFICATION = "YouTube pide verificar que no eres un robot. El administrador puede ejecutar diagnose.py en el servidor"


def youtube_error(text):
    """Distingue los mensajes de YouTube que empiezan por 'Sign in to confirm'."""
    low = text.lower()
    if "confirm your age" in low or "age-restricted" in low or "age restricted" in low:
        return "el vídeo tiene restricción de edad"
    if "not a bot" in low or "no eres un robot" in low:
        return YOUTUBE_VERIFICATION
    return None


def cookie_issue(path):
    """Comprueba el archivo Netscape sin registrar valores ni enviar datos a YouTube."""
    try:
        with path.open(encoding="utf-8-sig") as file:
            if not file.readline().startswith(("# Netscape HTTP Cookie File", "# HTTP Cookie File")):
                return "El archivo de cookies no tiene cabecera Netscape"
            for line in file:
                line = line.removeprefix("#HttpOnly_")
                if line.startswith("#") or not line.strip():
                    continue
                fields = line.rstrip("\r\n").split("\t")
                if len(fields) != 7:
                    return "Formato incorrecto en el archivo de cookies"
                domain = fields[0].lower().lstrip(".")
                if domain != "youtube.com" and not domain.endswith(".youtube.com"):
                    continue
                if fields[5] not in {"SID", "SAPISID", "__Secure-1PSID", "__Secure-3PSID"}:
                    continue
                expires = int(fields[4] or 0)
                if fields[6] and (not expires or expires > time.time()):
                    return None
    except (OSError, ValueError):
        return "No se pudo leer el archivo de cookies en formato Netscape"
    return "No se detectaron cookies de sesión de YouTube vigentes"
