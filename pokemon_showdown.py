"""
Puente con el simulador de Pokémon Showdown (showdown/combate.js, en Node.js), que resuelve los combates con las reglas
de los combates online, y narrador en español de lo que pasa en ellos.

Node arranca solo cuando hace falta y se cierra si nadie combate en un rato. No guarda nada: cada petición lleva el
combate entero (semilla, equipos y decisiones), así que un reinicio no interrumpe ninguno.

Instalación (una vez):  cd showdown && npm install --ignore-scripts
"""

import asyncio
import json
import logging
import random
import re
import shutil
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional

import pokemon_datos as datos
from pokemon_emojis import emoji

logger = logging.getLogger(__name__)

FOLDER = Path(__file__).parent / "showdown"
TIMEOUT = 20  # Segundos para contestar, contando con que tenga que arrancar en la Raspberry
MAX_LINE = 2 ** 23


class SimulatorError(Exception):
    """El simulador no está instalado o ha fallado."""


class InvalidChoice(Exception):
    """El simulador no permite esa decisión (por ejemplo, cambiar estando atrapado)."""


def missing() -> Optional[str]:
    """Qué falta para poder combatir, o None si está todo."""
    if shutil.which("node") is None:
        return "Node.js no está instalado (hace falta la versión 18 o posterior)"
    if not (FOLDER / "node_modules" / "pokemon-showdown").is_dir():
        return "falta el simulador: ejecuta «npm install --ignore-scripts» dentro de la carpeta showdown"
    return None


class Simulator:
    def __init__(self):
        self._process: Optional[asyncio.subprocess.Process] = None
        self._lock = asyncio.Lock()
        self._next_id = 0

    async def _start(self) -> asyncio.subprocess.Process:
        problem = missing()
        if problem:
            raise SimulatorError(problem)
        self._process = await asyncio.create_subprocess_exec(
            shutil.which("node"), "combate.js", cwd=str(FOLDER), limit=MAX_LINE,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        return self._process

    async def close(self):
        process, self._process = self._process, None
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()

    async def _ask_once(self, request: dict) -> Optional[dict]:
        process = self._process
        if process is None or process.returncode is not None:
            process = await self._start()
        try:
            process.stdin.write(json.dumps(request).encode() + b"\n")
            await process.stdin.drain()
            line = await process.stdout.readline()
        except (ConnectionError, ValueError) as e:
            logger.warning(f"🐾 Simulador de combates: {e!r}")
            line = b""
        return json.loads(line) if line else None

    async def ask(self, request: dict) -> dict:
        """Manda una petición. Si Node se había cerrado, lo arranca y repite (repetir no cambia nada)."""
        async with self._lock:
            self._next_id += 1
            request = dict(request, id=self._next_id)
            for _ in range(2):
                try:
                    answer = await asyncio.wait_for(self._ask_once(request), TIMEOUT)
                except asyncio.TimeoutError:
                    await self.close()
                    raise SimulatorError("el simulador no contesta")
                except BaseException:  # Cancelado a medias: la respuesta pendiente confundiría a la siguiente petición
                    await self.close()
                    raise
                if answer is not None and answer.get("id") == request["id"]:
                    break
                await self.close()
            else:
                raise SimulatorError("el simulador se ha cerrado")
        if "error" in answer:
            raise SimulatorError(answer["error"])
        if "invalid" in answer:
            raise InvalidChoice(answer["invalid"])
        return answer


def new_battle(team: List[dict], foes: List[dict], *, clever: bool) -> dict:
    """Un combate sin empezar contra el ordenador (empieza con el primer `advance`). Se guarda tal cual en JSON."""
    return {
        "seed": ",".join(str(random.randrange(65536)) for _ in range(4)), "ia": "entrenador" if clever else "salvaje",
        "p1": datos.showdown_team(team), "p2": datos.showdown_team(foes),
        "choices": [], "seen": 0, "turn": 0, "sides": None, "request": None, "log": [], "ended": False, "winner": None,
    }


async def advance(simulator: Simulator, battle: dict, choice: Optional[str] = None):
    """Juega hasta la próxima decisión y pone al día `battle`. Si falla, `battle` no cambia."""
    answer = await simulator.ask({
        "seed": battle["seed"], "ia": battle["ia"], "choices": battle["choices"], "seen": battle["seen"], "input": choice,
        "p1": {"name": "p1", "team": battle["p1"]}, "p2": {"name": "p2", "team": battle["p2"]},
    })
    battle["log"] = narrate(answer["log"], battle["sides"])
    for key in ("choices", "seen", "turn", "sides", "request", "ended", "winner"):
        battle[key] = answer[key]


# ==========================================
# NARRADOR
# ==========================================

SIDE_EMOJIS = {"p1": "🔵", "p2": "🔴"}
STATUS = {"par": "se ha paralizado", "slp": "se ha dormido", "frz": "se ha congelado", "brn": "se ha quemado",
          "psn": "se ha envenenado", "tox": "está gravemente envenenado"}
CURED = {"par": "ya no está paralizado", "slp": "se ha despertado", "frz": "se ha descongelado",
         "brn": "ya no está quemado", "psn": "ya no está envenenado", "tox": "ya no está envenenado",
         "confusion": "ya no está confuso"}
STATS = {"atk": "el ataque", "def": "la defensa", "spa": "el ataque especial", "spd": "la defensa especial",
         "spe": "la velocidad", "accuracy": "la precisión", "evasion": "la evasión"}
CANT = {"par": "{} está paralizado y no puede moverse", "slp": "{} está dormido", "frz": "{} está congelado",
        "flinch": "😖 {} retrocede", "recharge": "😮‍💨 {} tiene que recuperar fuerzas"}
EFFECTS = {  # Lo que Showdown nombra y no es un movimiento, una habilidad ni un objeto del juego
    "confusion": "confusión", "recoil": "retroceso", "drain": "drenaje", "psn": "veneno", "tox": "veneno",
    "brn": "quemadura", "typechange": "cambio de tipo", "sandstorm": "tormenta de arena", "hail": "granizo",
    "trapped": "atrapado", "partiallytrapped": "atrapado", "perish0": "Canto Mortal: 0", "perish1": "Canto Mortal: 1",
    "perish2": "Canto Mortal: 2", "perish3": "Canto Mortal: 3", "stockpile1": "Reserva 1", "stockpile2": "Reserva 2",
    "stockpile3": "Reserva 3", "fallen1": "1 compañero caído", "struggle": "Forcejeo",
    "typeadd": "tipo añadido", "terashell": "Teracaparazón", "mimikyubusted": "Disfraz",
}
WEATHER = {
    "raindance": "🌧️ Llueve", "primordialsea": "🌧️ Diluvia", "sunnyday": "☀️ Hace sol", "desolateland": "☀️ El sol abrasa",
    "sandstorm": "🏜️ Hay una tormenta de arena", "hail": "🌨️ Graniza", "snow": "🌨️ Nieva", "snowscape": "🌨️ Nieva",
    "deltastream": "🌪️ Hay fuertes vientos", "none": "🌤️ El tiempo vuelve a la normalidad",
}


def _plain_id(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text).lower())


def effect_name(text: str) -> str:
    """Nombre en español de un efecto: «move: Stealth Rock», «item: Leftovers», «Recoil»..."""
    kind, _, rest = text.rpartition(": ")
    key = _plain_id(rest or text)
    tables = {"move": [datos.MOVES], "ability": [datos.ABILITIES], "item": [datos.ITEMS]}.get(
        kind, [datos.MOVES, datos.ABILITIES, datos.ITEMS])
    if key in EFFECTS and not kind:
        return EFFECTS[key]
    return next((table[key]["n"] for table in tables if key in table), EFFECTS.get(key, rest or text))


def _percent(condition: str) -> float:
    """«45/183 par» -> parte de la vida, de 0 a 100."""
    current, _, top = condition.split(" ")[0].partition("/")
    return 100 * float(current) / float(top) if top else 0.0


def narrate(lines: List[str], sides: Optional[List[List[dict]]] = None) -> List[str]:
    """Traduce el registro de Showdown a frases cortas. `sides` es cómo estaban los equipos antes."""
    health: Dict[str, float] = {}
    for side, team in zip(("p1", "p2"), sides or []):
        for mon in team:
            health[f"{side}: {mon['name']}"] = 100 * mon["hp"] / mon["maxhp"]
    story: List[str] = []
    attack: Optional[int] = None  # Frase del ataque en curso: sus golpes y avisos se apuntan en ella

    def key(ident: str) -> str:  # «p1a: Garchomp» -> «p1: Garchomp»
        side, _, mon = ident.partition(": ")
        return f"{side[:2]}: {mon}"

    def who(ident: str) -> str:
        side, _, mon = ident.partition(": ")
        return f"{SIDE_EMOJIS.get(side[:2], '')} **{unicodedata.normalize('NFC', mon)}**"

    def note(text: str):
        if attack is not None:
            story[attack] += f" · {text}"
        else:
            story.append(text[0].upper() + text[1:])

    for line in lines:
        parts = line.split("|")
        if len(parts) < 3:
            continue
        event, args = parts[1], [part for part in parts[2:] if not part.startswith("[")]
        extra = dict(part[1:].split("] ", 1) if "] " in part else (part[1:].rstrip("]"), "")
                     for part in parts[2:] if part.startswith("["))
        source = f" ({effect_name(extra['from'])})" if extra.get("from") else ""
        first = args[0] if args else ""

        if event == "move":
            story.append(f"{who(first)} usa **{effect_name('move: ' + args[1])}**")
            attack = len(story) - 1
        elif event in ("switch", "drag"):
            attack = None
            health[key(first)] = _percent(args[2])
            story.append(f"{who(first)} sale a combatir")
        elif event == "faint":
            attack = None
            story.append(f"{emoji('estado_fnt')} {who(first)} se ha debilitado")
        elif event == "cant":
            attack = None
            reason = _plain_id(args[1].rpartition(": ")[2])
            icon = f"{emoji(f'estado_{reason}')} " if reason in STATUS else ""
            story.append(icon + CANT[reason].format(who(first)) if reason in CANT
                         else f"🚫 {who(first)} no puede atacar ({effect_name(args[1])})")
        elif event in ("-damage", "-heal", "-sethp"):
            now = _percent(args[1])
            change = round(now - health.get(key(first), 100.0))
            health[key(first)] = now
            amount = f"{'+' if change >= 0 else '−'}{abs(change) or '<1'}\u00a0%"
            if event == "-damage" and not source:
                note(f"**{amount}**" if attack is not None else f"{who(first)} {amount}")
            elif "silent" not in extra:
                story.append(f"-# {who(first)} {amount}{source}")
        elif event == "-status":
            if args[1] in STATUS:
                story.append(f"{emoji('estado_' + args[1])} {who(first)} {STATUS[args[1]]}{source}")
        elif event == "-curestatus":
            if args[1] in CURED and "silent" not in extra:
                story.append(f"✨ {who(first)} {CURED[args[1]]}")
        elif event in ("-boost", "-unboost"):
            amount = int(args[2])
            up = event == "-boost"
            if amount:
                story.append(f"{'🔺' if up else '🔻'} {who(first)}: {'sube' if up else 'baja'}"
                             f"{' mucho' if amount > 1 else ''} {STATS.get(args[1], args[1])}{source}")
        elif event == "-setboost":
            story.append(f"🔺 {who(first)}: {STATS.get(args[1], args[1])} al máximo{source}")
        elif event in ("-clearallboost", "-clearboost", "-clearnegativeboost", "-clearpositiveboost"):
            story.append("🔄 Las características vuelven a la normalidad" + (f" para {who(first)}" if first else ""))
        elif event == "-supereffective":
            note("¡es muy eficaz!")
        elif event == "-resisted":
            note("no es muy eficaz")
        elif event == "-crit":
            note("¡golpe crítico!")
        elif event == "-miss":
            note("falla")
        elif event == "-fail":
            note("no tiene efecto")
        elif event == "-immune":
            note(f"no afecta a {who(first)}{source}")
        elif event == "-hitcount":
            note(f"{args[1]} golpes")
        elif event == "-ohko":
            note("¡fulminante!")
        elif event == "-weather":
            if "upkeep" not in extra:
                story.append(WEATHER.get(_plain_id(first), first) + source)
        elif event in ("-fieldstart", "-fieldend", "-sidestart", "-sideend"):
            what = effect_name(args[-1])
            where = f" en el lado {SIDE_EMOJIS.get(first[:2], '')}" if event.startswith("-side") else ""
            story.append(f"🌐 {'Empieza' if event.endswith('start') else 'Termina'} **{what}**{where}")
        elif event == "-start":
            if _plain_id(args[1]) == "confusion":
                story.append(f"💫 {who(first)} está confuso{source}")
            elif _plain_id(args[1]) == "typechange":
                names = ", ".join(datos.TYPES[t - 1] for t in map(type_number, args[2].split("/")) if t) if len(args) > 2 else ""
                story.append(f"🎨 {who(first)} cambia de tipo" + (f": {names}" if names else ""))
            else:
                story.append(f"🌀 {who(first)}: **{effect_name(args[1])}**")
        elif event == "-end":
            if _plain_id(args[1]) == "confusion":
                story.append(f"✨ {who(first)} {CURED['confusion']}")
            elif "silent" not in extra:
                story.append(f"🌀 {who(first)}: termina **{effect_name(args[1])}**")
        elif event == "-activate":
            if _plain_id(args[1]) == "confusion":
                story.append(f"💫 {who(first)} está confuso...")
            elif _plain_id(args[1].rpartition(": ")[2]) in ("protect", "detect", "endure", "substitute"):
                note(f"{who(first)} se protege")
            elif first:
                story.append(f"🌀 {who(first)}: **{effect_name(args[1])}**")
        elif event == "-singleturn" or event == "-singlemove":
            if _plain_id(args[1].rpartition(": ")[2]) not in ("protect", "detect"):
                story.append(f"🌀 {who(first)}: **{effect_name(args[1])}**")
        elif event == "-ability":
            story.append(f"🧬 {who(first)}: habilidad **{effect_name('ability: ' + args[1])}**")
        elif event == "-item":
            story.append(f"{emoji('obj_' + _plain_id(args[1]), '🎒')} {who(first)} tiene **{effect_name('item: ' + args[1])}**{source}")
        elif event == "-enditem":
            verb = "se come" if "eat" in extra else "pierde" if extra.get("from") else "gasta"
            story.append(f"{emoji('obj_' + _plain_id(args[1]), '🎒')} {who(first)} {verb} **{effect_name('item: ' + args[1])}**")
        elif event in ("-transform", "-formechange", "detailschange"):
            story.append(f"🎭 {who(first)} cambia de forma")
        elif event == "-prepare":
            note("se prepara")
        elif event == "-mustrecharge":
            note("tendrá que descansar")
    return story


_TYPE_IDS = ("normal", "fighting", "flying", "poison", "ground", "rock", "bug", "ghost", "steel", "fire", "water", "grass",
             "electric", "psychic", "ice", "dragon", "dark", "fairy")


def type_number(text: str) -> int:
    """«Ground» -> 5 (0 si no es un tipo del juego)."""
    key = _plain_id(text)
    return _TYPE_IDS.index(key) + 1 if key in _TYPE_IDS else 0
