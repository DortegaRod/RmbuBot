"""
Mundo del juego de Pokémon: especies y movimientos (datos/pokemon.json), regiones, líderes y quién sale en cada zona.
No sabe nada de Discord ni de la base de datos. Los datos se generan con generar_pokemon.py.

Un Pokémon es un diccionario (así se guarda tal cual en JSON):
    sp especie · lv nivel · xp experiencia · ge género (M, F o N) · sh variocolor · mv movimientos
    na naturaleza · iv IVs (0-31) y ev EVs (0-252) de cada característica · ab habilidad · it objeto equipado
    mt movimientos aprendidos con MT · tr entrenamiento en marcha (None = ninguno) · id el suyo, si está capturado
Las características van siempre en este orden: vida, ataque, defensa, ataque especial, defensa especial, velocidad.
"""

import functools
import json
import logging
import random
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from pokemon_emojis import emoji

logger = logging.getLogger(__name__)

DATA_FILE = Path(__file__).parent / "datos" / "pokemon.json"
SPRITES = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/"
# Los que no tienen sprite animado: se usa su dibujo
NOT_ANIMATED = frozenset((*range(990, 996), 1006, 1008, 1010, 1017, *range(1022, 1026)))

MAX_LEVEL = 100
MAX_MOVES = 4
MAX_TEAM = 6
SHINY_ODDS = 512
MAX_EV, MAX_EV_TOTAL = 252, 510

TYPES = ("Normal", "Lucha", "Volador", "Veneno", "Tierra", "Roca", "Bicho", "Fantasma", "Acero", "Fuego", "Agua",
         "Planta", "Eléctrico", "Psíquico", "Hielo", "Dragón", "Siniestro", "Hada")
TYPE_EMOJIS = ("⚪", "🥊", "🕊️", "☠️", "⛰️", "🪨", "🐛", "👻", "⚙️", "🔥", "💧", "🌿", "⚡", "🔮", "❄️", "🐉", "🌙", "🧚")
TYPE_COLOURS = (0x9FA19F, 0xFF8000, 0x81B9EF, 0x9141CB, 0x915121, 0xAFA981, 0x91A119, 0x704170, 0x60A1B8, 0xE62829,
                0x2980EF, 0x3FA129, 0xFAC000, 0xEF4179, 0x3DCEF3, 0x5060E1, 0x624D4E, 0xEF70EF)
(NORMAL, LUCHA, VOLADOR, VENENO, TIERRA, ROCA, BICHO, FANTASMA, ACERO, FUEGO, AGUA, PLANTA, ELECTRICO, PSIQUICO,
 HIELO, DRAGON, SINIESTRO, HADA) = range(1, 19)

SPECIES: Dict[int, dict] = {}
MOVES: Dict[str, dict] = {}         # Movimientos, habilidades, naturalezas y objetos: por su nombre en Showdown
ABILITIES: Dict[str, dict] = {}
NATURES: Dict[str, dict] = {}
ITEMS: Dict[str, dict] = {}
CHART: List[List[int]] = []         # Tabla de tipos: CHART[atacante - 1][defensor - 1], en %
PRE_EVOLUTION: Dict[int, Tuple[int, int]] = {}  # Especie -> (de quién viene, a qué nivel)
BY_NAME: Dict[str, int] = {}


def _plain(text: str) -> str:
    """«Eléctrico» -> electrico, como en los nombres de los emojis."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def load() -> bool:
    """Carga los datos. Devuelve False si falta el archivo."""
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        logger.error(f"❌ Juego de Pokémon desactivado: no puedo leer {DATA_FILE} ({e})")
        return False
    encounter_weights.cache_clear()
    SPECIES.clear()
    SPECIES.update({int(key): value for key, value in data["especies"].items()})
    for table, key in ((MOVES, "movimientos"), (ABILITIES, "habilidades"), (NATURES, "naturalezas"), (ITEMS, "objetos")):
        table.clear()
        table.update(data[key])
    CHART[:] = data["tipos"]
    PRE_EVOLUTION.clear()
    BY_NAME.clear()
    for species_id, species in SPECIES.items():
        BY_NAME[species["n"]] = species_id
        for evolved, level in species["e"]:
            PRE_EVOLUTION[evolved] = (species_id, level)
    logger.info(f"🐾 Pokémon: {len(SPECIES)} especies y {len(MOVES)} movimientos")
    return True


# ==========================================
# ZONAS Y REGIONES
# ==========================================

class Zone(NamedTuple):
    emoji: str
    name: str
    types: Tuple[int, ...]


def zone_emoji(key: str) -> str:
    return emoji(f"zona_{key}", ZONES[key].emoji)


ZONES: Dict[str, Zone] = {
    "bosque": Zone("🌳", "Bosque", (PLANTA, BICHO, NORMAL, VOLADOR, HADA)),
    "montana": Zone("⛰️", "Montaña", (ROCA, TIERRA, LUCHA, DRAGON)),
    "costa": Zone("🌊", "Costa", (AGUA, HIELO)),
    "ciudad": Zone("🏭", "Central", (ELECTRICO, FUEGO, ACERO, VENENO)),
    "ruinas": Zone("🏚️", "Ruinas", (FANTASMA, PSIQUICO, SINIESTRO)),
}


class Leader(NamedTuple):
    name: str
    type: int
    badge: str
    ace: str  # Su Pokémon más fuerte; el resto del equipo son otros de su tipo


class Region(NamedTuple):
    name: str
    starters: Tuple[int, int, int]
    leaders: Tuple[Leader, ...]
    champion: str
    champion_team: Tuple[str, ...]


REGIONS: Dict[int, Region] = {  # La región de cada generación
    1: Region("Kanto", (1, 4, 7), (
        Leader("Brock", ROCA, "Medalla Roca", "Onix"),
        Leader("Misty", AGUA, "Medalla Cascada", "Starmie"),
        Leader("Teniente Surge", ELECTRICO, "Medalla Trueno", "Raichu"),
        Leader("Erika", PLANTA, "Medalla Arcoíris", "Vileplume"),
        Leader("Koga", VENENO, "Medalla Alma", "Weezing"),
        Leader("Sabrina", PSIQUICO, "Medalla Pantano", "Alakazam"),
        Leader("Blaine", FUEGO, "Medalla Volcán", "Arcanine"),
        Leader("Giovanni", TIERRA, "Medalla Tierra", "Rhydon"),
    ), "Azul", ("Pidgeot", "Alakazam", "Rhydon", "Gyarados", "Arcanine", "Blastoise")),
    2: Region("Johto", (152, 155, 158), (
        Leader("Pegaso", VOLADOR, "Medalla Céfiro", "Pidgeotto"),
        Leader("Antón", BICHO, "Medalla Colmena", "Scyther"),
        Leader("Blanca", NORMAL, "Medalla Planicie", "Miltank"),
        Leader("Morti", FANTASMA, "Medalla Niebla", "Gengar"),
        Leader("Aníbal", LUCHA, "Medalla Tormenta", "Poliwrath"),
        Leader("Yasmina", ACERO, "Medalla Mineral", "Steelix"),
        Leader("Fredo", HIELO, "Medalla Glaciar", "Piloswine"),
        Leader("Débora", DRAGON, "Medalla Dragón", "Kingdra"),
    ), "Lance", ("Gyarados", "Aerodactyl", "Charizard", "Kingdra", "Tyranitar", "Dragonite")),
    3: Region("Hoenn", (252, 255, 258), (
        Leader("Petra", ROCA, "Medalla Piedra", "Nosepass"),
        Leader("Marcial", LUCHA, "Medalla Puño", "Hariyama"),
        Leader("Erico", ELECTRICO, "Medalla Dinamo", "Manectric"),
        Leader("Candela", FUEGO, "Medalla Calor", "Torkoal"),
        Leader("Norman", NORMAL, "Medalla Equilibrio", "Slaking"),
        Leader("Alana", VOLADOR, "Medalla Pluma", "Altaria"),
        Leader("Vito y Leti", PSIQUICO, "Medalla Mente", "Solrock"),
        Leader("Plubio", AGUA, "Medalla Lluvia", "Milotic"),
    ), "Máximo", ("Skarmory", "Claydol", "Aggron", "Cradily", "Armaldo", "Metagross")),
    4: Region("Sinnoh", (387, 390, 393), (
        Leader("Roco", ROCA, "Medalla Lignito", "Cranidos"),
        Leader("Gardenia", PLANTA, "Medalla Bosque", "Roserade"),
        Leader("Brega", LUCHA, "Medalla Adoquín", "Lucario"),
        Leader("Mananti", AGUA, "Medalla Ciénaga", "Floatzel"),
        Leader("Fantina", FANTASMA, "Medalla Reliquia", "Mismagius"),
        Leader("Acerón", ACERO, "Medalla Mina", "Bastiodon"),
        Leader("Inverna", HIELO, "Medalla Carámbano", "Abomasnow"),
        Leader("Lectro", ELECTRICO, "Medalla Faro", "Electivire"),
    ), "Cintia", ("Spiritomb", "Roserade", "Gastrodon", "Lucario", "Milotic", "Garchomp")),
    5: Region("Teselia", (495, 498, 501), (
        Leader("Millo", PLANTA, "Medalla Trío", "Simisage"),
        Leader("Aloe", NORMAL, "Medalla Base", "Watchog"),
        Leader("Camus", BICHO, "Medalla Élitro", "Leavanny"),
        Leader("Camila", ELECTRICO, "Medalla Voltio", "Zebstrika"),
        Leader("Yakón", TIERRA, "Medalla Temblor", "Excadrill"),
        Leader("Gerania", VOLADOR, "Medalla Jet", "Swanna"),
        Leader("Junco", HIELO, "Medalla Candelizo", "Beartic"),
        Leader("Lirio", DRAGON, "Medalla Leyenda", "Haxorus"),
    ), "Mirto", ("Accelgor", "Escavalier", "Bouffalant", "Druddigon", "Vanilluxe", "Volcarona")),
    6: Region("Kalos", (650, 653, 656), (
        Leader("Violeta", BICHO, "Medalla Insecto", "Vivillon"),
        Leader("Lino", ROCA, "Medalla Muro", "Tyrantrum"),
        Leader("Corelia", LUCHA, "Medalla Lid", "Lucario"),
        Leader("Amaro", PLANTA, "Medalla Hoja", "Gogoat"),
        Leader("Lem", ELECTRICO, "Medalla Voltaje", "Heliolisk"),
        Leader("Valeria", HADA, "Medalla Hada", "Sylveon"),
        Leader("Ástrid", PSIQUICO, "Medalla Psique", "Meowstic"),
        Leader("Édel", HIELO, "Medalla Iceberg", "Avalugg"),
    ), "Dianta", ("Hawlucha", "Tyrantrum", "Aurorus", "Gourgeist", "Goodra", "Gardevoir")),
    7: Region("Alola", (722, 725, 728), (
        Leader("Liam", NORMAL, "Normastal Z", "Gumshoos"),
        Leader("Kaudan", LUCHA, "Lizastal Z", "Crabominable"),
        Leader("Nereida", AGUA, "Hidrostal Z", "Araquanid"),
        Leader("Kiawe", FUEGO, "Pirostal Z", "Salazzle"),
        Leader("Mayla", ROCA, "Litostal Z", "Lycanroc"),
        Leader("Chris", ELECTRICO, "Electrostal Z", "Vikavolt"),
        Leader("Denio", SINIESTRO, "Nictostal Z", "Krookodile"),
        Leader("Hela", TIERRA, "Geostal Z", "Mudsdale"),
    ), "Profesor Kukui", ("Lycanroc", "Ninetales", "Braviary", "Magnezone", "Snorlax", "Incineroar")),
    8: Region("Galar", (810, 813, 816), (
        Leader("Percy", PLANTA, "Medalla Planta", "Eldegoss"),
        Leader("Cathy", AGUA, "Medalla Agua", "Drednaw"),
        Leader("Naboru", FUEGO, "Medalla Fuego", "Centiskorch"),
        Leader("Judith", LUCHA, "Medalla Lucha", "Sirfetch’d"),
        Leader("Sally", HADA, "Medalla Hada", "Alcremie"),
        Leader("Morris", ROCA, "Medalla Roca", "Coalossal"),
        Leader("Nerio", SINIESTRO, "Medalla Siniestro", "Obstagoon"),
        Leader("Roy", DRAGON, "Medalla Dragón", "Duraludon"),
    ), "Lionel", ("Aegislash", "Haxorus", "Rhyperior", "Cinderace", "Dragapult", "Charizard")),
    9: Region("Paldea", (906, 909, 912), (
        Leader("Araceli", BICHO, "Medalla Bicho", "Spidops"),
        Leader("Brais", PLANTA, "Medalla Planta", "Arboliva"),
        Leader("E-Nigma", ELECTRICO, "Medalla Eléctrico", "Bellibolt"),
        Leader("Fuco", AGUA, "Medalla Agua", "Veluza"),
        Leader("Laureano", NORMAL, "Medalla Normal", "Dudunsparce"),
        Leader("Lima", FANTASMA, "Medalla Fantasma", "Houndstone"),
        Leader("Tuli", PSIQUICO, "Medalla Psíquico", "Espathra"),
        Leader("Grusha", HIELO, "Medalla Hielo", "Cetitan"),
    ), "Ságita", ("Espathra", "Gogoat", "Veluza", "Avalugg", "Kingambit", "Glimmora")),
}
GYMS = 8

# Nivel del mejor Pokémon de cada gimnasio y del campeón (el último), según cuántas ligas se habían ganado al llegar
# a la región: la primera empieza desde cero y las siguientes continúan donde se quedó el equipo
LEVEL_CURVES = (
    (12, 17, 22, 27, 32, 37, 42, 47, 53),
    (56, 59, 62, 64, 66, 68, 70, 72, 76),
    (78, 80, 82, 84, 85, 86, 87, 88, 91),
    (92, 93, 94, 95, 96, 97, 98, 99, 100),
)
GYM_TEAM_SIZES = (2, 2, 3, 3, 4, 4, 5, 5)


def goal_level(rank: int, medals: int) -> int:
    """Nivel del siguiente rival importante de una región: un gimnasio o, con las ocho medallas, el campeón."""
    return LEVEL_CURVES[min(rank, len(LEVEL_CURVES) - 1)][min(medals, GYMS)]


def wild_levels(rank: int, medals: int) -> Tuple[int, int]:
    """Entre qué niveles salen los Pokémon salvajes."""
    goal = goal_level(rank, medals)
    if medals:
        previous = goal_level(rank, medals - 1)
    else:
        previous = goal_level(rank - 1, GYMS) if rank else 4
    high = max(previous, goal - 2)
    return max(3, min(previous - 1, high)), high


# ==========================================
# POKÉMON
# ==========================================

STAT_NAMES = ("PS", "Ataque", "Defensa", "At. Esp.", "Def. Esp.", "Velocidad")
STAT_IDS = ("hp", "atk", "def", "spa", "spd", "spe")  # Como las llama Showdown
GENDER_EMOJIS = {"M": "macho", "F": "hembra"}

# Lo que los rivales no usan: depende de una situación concreta o les perjudica más que ayudarles
BAD_MOVES = frozenset("""selfdestruct explosion mistyexplosion dreameater lastresort focuspunch snore belch fling hyperbeam
gigaimpact blastburn hydrocannon frenzyplant rockwrecker roaroftime prismaticlaser eternabeam meteorassault synchronoise
steelbeam mindblown futuresight doomdesire finalgambit memento spitup naturalgift poltergeist steelroller burnup
doubleshock skyattack razorwind skullbash solarbeam solarblade fly dig dive bounce shadowforce phantomforce skydrop
freezeshock iceburn meteorbeam electroshot geomancy shelltrap beakblast chloroblast thrash petaldance outrage ragingfury
counter mirrorcoat metalburst comeuppance bide endeavor""".split())
GOOD_STATUS = ("spore", "sleeppowder", "willowisp", "thunderwave", "toxic", "swordsdance", "nastyplot", "dragondance",
               "quiverdance", "calmmind", "bulkup", "shellsmash", "recover", "roost", "slackoff", "softboiled", "milkdrink",
               "synthesis", "moonlight", "morningsun", "stealthrock", "leechseed", "agility", "hypnosis", "stunspore",
               "confuseray", "sing", "growth", "howl", "irondefense", "protect")


def artwork(species_id: int, shiny: bool = False) -> str:
    """Su dibujo oficial."""
    return f"{SPRITES}official-artwork/{'shiny/' if shiny else ''}{species_id}.png"


def sprite(species_id: int, shiny: bool = False, back: bool = False) -> str:
    """Su sprite animado, de frente o de espaldas, como en los combates de Showdown."""
    if species_id in NOT_ANIMATED:
        return artwork(species_id, shiny)
    return f"{SPRITES}showdown/{'back/' if back else ''}{'shiny/' if shiny else ''}{species_id}.gif"


def name(mon: dict) -> str:
    return SPECIES[mon["sp"]]["n"] + (" ✨" if mon.get("sh") else "")


def gender(mon: dict) -> str:
    """Su símbolo, con un espacio delante (nada si no tiene género)."""
    return f" {emoji(GENDER_EMOJIS[mon['ge']])}" if mon["ge"] in GENDER_EMOJIS else ""


def type_emoji(type_id: int) -> str:
    return emoji(f"tipo_{_plain(TYPES[type_id - 1])}", TYPE_EMOJIS[type_id - 1])


def mon_emoji(species_id: int) -> str:
    """Su icono, para botones y opciones; si no está, el de su primer tipo."""
    return emoji(f"mon_{species_id}", type_emoji(SPECIES[species_id]["t"][0]))


def mon_icon(species_id: int) -> str:
    """Su icono y un espacio, para delante del nombre en los textos; si no está, nada."""
    own = emoji(f"mon_{species_id}", "")
    return f"{own} " if own else ""


def type_label(type_id: int) -> str:
    return f"{type_emoji(type_id)} {TYPES[type_id - 1]}"


def type_emojis(species_id: int) -> str:
    return "".join(map(type_emoji, SPECIES[species_id]["t"]))


def effectiveness(move_type: int, types: Iterable[int]) -> float:
    result = 1.0
    for type_id in types:
        result *= CHART[move_type - 1][type_id - 1] / 100
    return result


def learnable(species_id: int, level: int) -> List[str]:
    """Movimientos que puede saber a ese nivel, del último que aprende al primero y sin repetir."""
    known: List[str] = []
    for learned_at, move_id in reversed(SPECIES[species_id]["m"]):
        if learned_at <= level and move_id not in known:
            known.append(move_id)
    return known


def known_moves(mon: dict) -> List[str]:
    """Todo lo que ese Pokémon puede llevar: lo que lleva, lo aprendido con MT y lo de su nivel."""
    return list(dict.fromkeys(mon["mv"] + mon["mt"] + learnable(mon["sp"], mon["lv"])))


def teachable(mon: dict) -> List[str]:
    """Lo que puede aprender con MT y aún no sabe, por nombre."""
    known = set(known_moves(mon))
    return sorted((m for m in SPECIES[mon["sp"]]["mt"] if m not in known), key=lambda m: MOVES[m]["n"])


def best_moves(species_id: int, level: int, *, taught: bool = False) -> List[str]:
    """
    Cuatro movimientos razonables: los mejores ataques de tipos distintos y uno de estado. Con `taught` también
    cuentan los de MT (los rivales más fuertes).
    """
    species = SPECIES[species_id]
    known = learnable(species_id, level)
    options = known + (species["mt"] if taught else [])

    def value(move_id: str) -> float:
        move = MOVES[move_id]
        attack = species["s"][1 if move["c"] == 2 else 3]
        return move["p"] * (move["a"] or 100) / 100 * (1.5 if move["t"] in species["t"] else 1) * attack

    attacks = sorted((m for m in options if MOVES[m]["p"] > 1 and m not in BAD_MOVES), key=value, reverse=True)
    status = [m for m in GOOD_STATUS if m in options] or [m for m in known if MOVES[m]["c"] == 1]
    chosen: List[str] = []
    for move_id in attacks:
        if len(chosen) < 3 and all(MOVES[move_id]["t"] != MOVES[other]["t"] for other in chosen):
            chosen.append(move_id)
    chosen += status[:1]
    for move_id in attacks + known:
        if len(chosen) < MAX_MOVES and move_id not in chosen:
            chosen.append(move_id)
    return chosen[:MAX_MOVES]


def xp_for_level(level: int) -> int:
    return level ** 3


def create(species_id: int, level: int, rng: random.Random, *, iv: Optional[int] = None,
           shiny: Optional[bool] = None) -> dict:
    """Un Pokémon nuevo. Sin `iv`, los IVs son al azar."""
    species = SPECIES[species_id]
    level = max(1, min(MAX_LEVEL, level))
    female = species["h"]  # Octavos de probabilidad de ser hembra; -1 = sin género
    return {
        "sp": species_id, "lv": level, "xp": xp_for_level(level),
        "ge": "N" if female < 0 else "F" if rng.randrange(8) < female else "M",
        "sh": int(rng.randrange(SHINY_ODDS) == 0 if shiny is None else shiny),
        "na": rng.choice(sorted(NATURES)),
        "iv": [rng.randint(0, 31) if iv is None else iv for _ in range(6)], "ev": [0] * 6,
        "ab": rng.choice(species["a"]), "it": None, "mv": best_moves(species_id, level), "mt": [], "tr": None,
    }


def stat(mon: dict, index: int) -> int:
    """Una característica con todo: nivel, IVs, EVs y naturaleza."""
    base = SPECIES[mon["sp"]]["s"][index]
    if index == 0 and base == 1:  # Shedinja
        return 1
    value = (2 * base + mon["iv"][index] + mon["ev"][index] // 4) * mon["lv"] // 100
    if index == 0:
        return value + mon["lv"] + 10
    nature = NATURES[mon["na"]]
    value += 5
    if nature["up"] != nature["down"]:
        value = value * 110 // 100 if nature["up"] == index else value * 90 // 100 if nature["down"] == index else value
    return value


def nature_label(nature_id: str) -> str:
    nature = NATURES[nature_id]
    if nature["up"] == nature["down"]:
        return f"{nature['n']} (neutra)"
    return f"{nature['n']} (+{STAT_NAMES[nature['up']]} −{STAT_NAMES[nature['down']]})"


def evolutions(mon: dict) -> List[int]:
    """A qué puede evolucionar ya."""
    return [species_id for species_id, level in SPECIES[mon["sp"]]["e"] if mon["lv"] >= level]


def evolve(mon: dict, species_id: int):
    """Evoluciona: conserva todo, y la habilidad pasa a la equivalente de la evolución."""
    before, after = SPECIES[mon["sp"]], SPECIES[species_id]
    if mon["ab"] == before["ao"] and after["ao"]:
        mon["ab"] = after["ao"]
    else:
        slot = before["a"].index(mon["ab"]) if mon["ab"] in before["a"] else 0
        mon["ab"] = after["a"][min(slot, len(after["a"]) - 1)]
    mon["sp"] = species_id
    learn_new_moves(mon, mon["lv"], mon["lv"])


def learn_new_moves(mon: dict, previous_level: int, level: int) -> Tuple[List[str], List[str]]:
    """(aprendidos, pendientes): lo que aprende al subir de nivel. Sin hueco, queda pendiente de elegir en su ficha."""
    learned, pending = [], []
    for learned_at, move_id in SPECIES[mon["sp"]]["m"]:
        if (previous_level < learned_at <= level or learned_at == level) and move_id not in mon["mv"]:
            if len(mon["mv"]) < MAX_MOVES:
                mon["mv"].append(move_id)
                learned.append(move_id)
            elif move_id not in pending:
                pending.append(move_id)
    return learned, pending


def gain_xp(mon: dict, amount: int, cap: int = MAX_LEVEL) -> Tuple[int, List[str], List[str]]:
    """Suma experiencia sin pasar del nivel `cap`. Devuelve (niveles que sube, movimientos que aprende, movimientos que puede aprender)."""
    previous = mon["lv"]
    mon["xp"] = max(mon["xp"], min(mon["xp"] + amount, xp_for_level(cap)))
    while mon["lv"] < MAX_LEVEL and mon["xp"] >= xp_for_level(mon["lv"] + 1):
        mon["lv"] += 1
    if mon["lv"] == previous:
        return 0, [], []
    learned, pending = learn_new_moves(mon, previous, mon["lv"])
    return mon["lv"] - previous, learned, pending


def showdown_team(mons: Iterable[dict]) -> List[dict]:
    """El equipo como lo quiere el simulador. Dos de la misma especie se distinguen por un número."""
    team, used = [], Counter()
    for slot, mon in enumerate(mons):
        species = SPECIES[mon["sp"]]
        used[species["n"]] += 1
        label = species["n"] + (f" {used[species['n']]}" if used[species["n"]] > 1 else "")
        team.append({
            "name": label, "species": species["id"], "item": mon["it"] or "", "ability": mon["ab"], "moves": mon["mv"],
            "nature": mon["na"], "gender": mon["ge"], "level": mon["lv"], "shiny": bool(mon["sh"]), "slot": slot,
            "evs": dict(zip(STAT_IDS, mon["ev"])), "ivs": dict(zip(STAT_IDS, mon["iv"])),
        })
    return team


# ==========================================
# QUIÉN SALE
# ==========================================

LEGENDARY_LEVEL = 45  # Nivel desde el que aparecen los legendarios


@functools.lru_cache(maxsize=256)
def encounter_weights(generation: int, types: Tuple[int, ...], level: int, *, legendaries: bool = True,
                      older: bool = True) -> Dict[int, float]:
    """
    Especie -> probabilidad relativa de encontrarla a ese nivel. Salen sobre todo las de la región y algunas de
    generaciones anteriores. Nadie sale antes de cuando evolucionaría, ni los más fuertes al principio.
    Se guardan los últimos resultados: no los modifiques.
    """
    strongest = 320 + level * 5
    weights: Dict[int, float] = {}
    for species_id, species in SPECIES.items():
        if species["g"] > generation or (species["g"] < generation and not older):
            continue
        if not set(species["t"]) & set(types):
            continue
        if species["l"] and (not legendaries or level < LEGENDARY_LEVEL):
            continue
        if not species["l"] and sum(species["s"]) > strongest:
            continue
        if species_id in PRE_EVOLUTION and level < PRE_EVOLUTION[species_id][1]:
            continue
        weight = species["r"] ** 0.7
        if species["g"] < generation:
            weight *= 0.25 / (generation - 1) * 2
        if species["l"]:
            weight *= 0.3
        if species["e"] and level >= min(at for _, at in species["e"]) + 10:
            weight *= 0.3  # A estas alturas lo normal es encontrarlo ya evolucionado
        weights[species_id] = weight
    return weights


def random_species(generation: int, types: Tuple[int, ...], level: int, rng: random.Random,
                   *, legendaries: bool = True) -> int:
    weights = encounter_weights(generation, types, level, legendaries=legendaries)
    if not weights:  # No hay nadie de ese tipo tan débil: cualquiera de la región
        weights = encounter_weights(generation, tuple(range(1, 19)), level, legendaries=False)
    return rng.choices(list(weights), list(weights.values()))[0]


def can_attack(species_id: int, level: int) -> bool:
    """¿Sabe algún ataque a ese nivel? Abra, Smeargle y compañía no sirven de rivales."""
    return any(MOVES[move]["p"] and move not in BAD_MOVES for move in learnable(species_id, level))


def grown(species_id: int, level: int) -> int:
    """La etapa que le toca a una especie a ese nivel (los rivales no llevan Pokémon sin evolucionar)."""
    while species_id in PRE_EVOLUTION and level < PRE_EVOLUTION[species_id][1]:
        species_id = PRE_EVOLUTION[species_id][0]
    while True:
        ready = [evolved for evolved, at in SPECIES[species_id]["e"] if level >= at]
        if not ready:
            return species_id
        species_id = ready[0]


def _train(mon: dict, strength: float):
    """Prepara a un rival como lo haría un jugador: EVs y naturaleza para lo que mejor se le da."""
    base = SPECIES[mon["sp"]]["s"]
    physical = base[1] >= base[3]
    main = 1 if physical else 3
    second = 5 if base[5] >= 70 else 0
    mon["ev"][main] = mon["ev"][second] = int(MAX_EV * strength) // 4 * 4
    if strength >= 0.5:
        mon["na"] = {(True, 5): "jolly", (True, 0): "adamant", (False, 5): "timid", (False, 0): "modest"}[physical, second]


def trainer_team(generation: int, types: Tuple[int, ...], level: int, count: int, rng: random.Random) -> List[dict]:
    """Equipo de un entrenador cualquiera de una zona."""
    team = []
    while len(team) < count:
        species_id = grown(random_species(generation, types, level, rng, legendaries=False), level)
        mon = create(species_id, level - rng.randint(0, 2), rng, iv=10, shiny=False)
        if can_attack(species_id, mon["lv"]):
            team.append(mon)
    return team


def gym_team(generation: int, gym: int, rank: int) -> List[dict]:
    """
    Equipo de un líder: siempre el mismo para cada región, gimnasio y dificultad. Según se avanza, sus Pokémon
    están mejor entrenados, saben movimientos de MT y llevan objetos.
    """
    leader = REGIONS[generation].leaders[gym]
    rng = random.Random(f"{generation}-{gym}-{rank}")
    level = goal_level(rank, gym)
    size = max(GYM_TEAM_SIZES[gym], 4 if rank else 0)
    ace = BY_NAME[leader.ace]
    if rank or level < PRE_EVOLUTION.get(ace, (0, 0))[1]:  # Todavía no puede tenerlo, o ya lo tendría evolucionado
        ace = grown(ace, level)
    weights = encounter_weights(generation, (leader.type,), level, legendaries=False)
    pool = sorted({grown(species_id, level) for species_id in weights} - {ace})
    pool = [species_id for species_id in pool if can_attack(species_id, level - 3)]
    rng.shuffle(pool)
    pool.sort(key=lambda species_id: SPECIES[species_id]["g"] != generation)  # Primero, los de la región
    team = [create(species_id, level - 2 - rng.randint(0, 1), rng, iv=15, shiny=False) for species_id in pool[:size - 1]]
    team.append(create(ace, level, rng, iv=20, shiny=False))
    strength = 1.0 if rank else gym / GYMS
    for mon in team:
        _train(mon, strength)
        if rank or gym >= 4:
            mon["mv"] = best_moves(mon["sp"], mon["lv"], taught=True)
    if rank or gym >= 2:
        team[-1]["it"] = "leftovers" if rank or gym >= 5 else "sitrusberry" if gym >= 3 else "oranberry"
    return team


CHAMPION_ITEMS = ("focussash", "expertbelt", "sitrusberry", "lumberry", "lifeorb", "leftovers")


def champion_team(generation: int, rank: int) -> List[dict]:
    rng = random.Random(f"{generation}-liga-{rank}")
    level = goal_level(rank, GYMS)
    names = REGIONS[generation].champion_team
    team = []
    for index, member in enumerate(names):
        mon = create(BY_NAME[member], level - (0 if index == len(names) - 1 else 2), rng, iv=25, shiny=False)
        _train(mon, 1.0)
        mon["mv"] = best_moves(mon["sp"], mon["lv"], taught=True)
        mon["it"] = CHAMPION_ITEMS[index]
        team.append(mon)
    return team
