"""
Genera datos/pokemon.json (especies, movimientos, habilidades, naturalezas, objetos y tabla de tipos del juego de
Pokémon) con los datos de PokeAPI. Solo hace falta ejecutarlo cuando salgan Pokémon nuevos; el bot no lo usa:

    python generar_pokemon.py            (descarga las tablas de PokeAPI)
    python generar_pokemon.py carpeta    (usa tablas .csv ya descargadas)

Los movimientos, habilidades y objetos se identifican como en Pokémon Showdown («Poison Jab» -> poisonjab), que es
quien hace los combates. Datos: github.com/PokeAPI/pokeapi (licencia BSD de 3 cláusulas). Pokémon es de Nintendo.
"""

import csv
import io
import json
import re
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

URL = "https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/{}.csv"
OUTPUT = Path(__file__).parent / "datos" / "pokemon.json"
SPANISH = "7"
LEVEL_UP, TAUGHT = "1", ("2", "3", "4")  # Por nivel; por huevo, tutor o MT (todo ello, aquí, con MT)

# Juegos de los que se toman los movimientos por nivel: el primero de la lista en el que salga cada Pokémon
VERSION_GROUPS = (25, 27, 26, 20, 22, 21, 23, 18, 17, 16, 15, 14, 11, 10, 9, 8)

# Objetos que se pueden equipar además de las bayas: los que sirven de algo en combate a cualquier Pokémon
ITEMS = """abilityshield airballoon assaultvest bigroot blackbelt blackglasses blacksludge blunderpolicy brightpowder
charcoal choiceband choicescarf choicespecs clearamulet covertcloak damprock dragonfang ejectbutton ejectpack
electricseed eviolite expertbelt fairyfeather flameorb floatstone focusband focussash grassyseed gripclaw hardstone
heatrock heavydutyboots icyrock ironball kingsrock leftovers lifeorb lightball lightclay loadeddice magnet mentalherb
metalcoat metronome miracleseed mirrorherb mistyseed muscleband mysticwater nevermeltice poisonbarb powerherb
protectivepads psychicseed punchingglove quickclaw razorclaw redcard rockyhelmet roomservice safetygoggles scopelens
sharpbeak shedshell shellbell silkscarf silverpowder smoothrock softsand spelltag stickybarb terrainextender thickclub
throatspray toxicorb twistedspoon utilityumbrella weaknesspolicy whiteherb widelens wiseglasses zoomlens
aguavberry apicotberry aspearberry babiriberry chartiberry cheriberry chestoberry chilanberry chopleberry cobaberry
colburberry custapberry figyberry ganlonberry habanberry iapapaberry kasibberry kebiaberry liechiberry lumberry
magoberry occaberry oranberry passhoberry payapaberry pechaberry persimberry petayaberry rawstberry rindoberry
roseliberry salacberry shucaberry sitrusberry tangaberry wacanberry wikiberry yacheberry""".split()

STATS_FIXES = {774: [60, 100, 60, 100, 60, 120]}  # Minior: Showdown parte de su forma núcleo; PokeAPI, del meteorito


def read(name: str):
    if len(sys.argv) > 1:
        text = (Path(sys.argv[1]) / f"{name}.csv").read_text(encoding="utf-8")
    else:
        with urllib.request.urlopen(URL.format(name), timeout=120) as response:
            text = response.read().decode("utf-8")
    return csv.DictReader(io.StringIO(text))


def number(value, default: int = 0) -> int:
    return int(value) if value not in (None, "") else default


def showdown_id(identifier: str) -> str:
    return re.sub(r"[^a-z0-9]", "", identifier.lower())


def spanish_names(table: str, key: str, language: str = "local_language_id"):
    return {row[key]: row["name"] for row in read(table) if row[language] == SPANISH}


def descriptions(table: str, key: str):
    """La descripción en español más reciente de cada cosa, en una línea."""
    latest = {}
    for row in read(table):
        group = int(row["version_group_id"])
        if row["language_id"] == SPANISH and group >= latest.get(row[key], (0, ""))[0]:
            latest[row[key]] = (group, " ".join(row["flavor_text"].replace("\u00ad", "").split()))
    return {identifier: text for identifier, (_, text) in latest.items()}


def build_evolutions(species, stats):
    """
    Especie -> [[evolución, nivel], ...]. Las que no son por nivel (piedras, intercambio, amistad...) también
    evolucionan aquí por nivel: antes los bebés y los débiles, y siempre más tarde que la etapa anterior.
    """
    levels = {}
    for row in read("pokemon_evolution"):
        if row["minimum_level"]:
            evolved = int(row["evolved_species_id"])
            levels[evolved] = min(levels.get(evolved, 100), int(row["minimum_level"]))

    def level_of(species_id):
        parent = number(species[species_id]["evolves_from_species_id"])
        if not parent:
            return 0
        if species_id in levels:
            return levels[species_id]
        if species[parent]["is_baby"] == "1":
            return 15
        return max(level_of(parent) + 10, min(40, 20 + max(0, sum(stats[species_id]) - 400) // 8))

    evolutions = defaultdict(list)
    for species_id, row in species.items():
        if row["evolves_from_species_id"]:
            evolutions[int(row["evolves_from_species_id"])].append([species_id, level_of(species_id)])
    return evolutions


def main():
    # Movimientos
    names, texts = spanish_names("move_names", "move_id"), descriptions("move_flavor_text", "move_id")
    move_ids, moves = {}, {}
    for row in read("moves"):
        if int(row["id"]) < 10000 and int(row["type_id"]) <= 18 and row["id"] in names and "--" not in row["identifier"]:
            move_ids[int(row["id"])] = key = showdown_id(row["identifier"])
            moves[key] = {"n": names[row["id"]], "t": int(row["type_id"]), "c": int(row["damage_class_id"]),
                          "p": number(row["power"]), "a": number(row["accuracy"]), "d": texts.get(row["id"], "")}

    # Habilidades, naturalezas y objetos
    names, texts = spanish_names("ability_names", "ability_id"), descriptions("ability_flavor_text", "ability_id")
    ability_ids = {row["id"]: showdown_id(row["identifier"]) for row in read("abilities") if row["id"] in names}
    abilities = {key: {"n": names[pk], "d": texts.get(pk, "")} for pk, key in ability_ids.items()}
    names = spanish_names("nature_names", "nature_id")
    natures = {row["identifier"]: {"n": names[row["id"]], "up": int(row["increased_stat_id"]) - 1,
                                   "down": int(row["decreased_stat_id"]) - 1} for row in read("natures")}
    names, texts = spanish_names("item_names", "item_id"), descriptions("item_flavor_text", "item_id")
    all_items = {showdown_id(row["identifier"]): row["id"] for row in read("items") if row["id"] in names}
    items = {key: {"n": names[all_items[key]], "d": texts.get(all_items[key], "")} for key in ITEMS}

    # Especies
    species = {int(row["id"]): row for row in read("pokemon_species")}
    names = {int(pk): name for pk, name in spanish_names("pokemon_species_names", "pokemon_species_id").items()}
    default = {int(row["id"]): row for row in read("pokemon") if row["is_default"] == "1"}
    types, stats, own_abilities, hidden = defaultdict(list), defaultdict(list), defaultdict(list), {}
    for row in sorted(read("pokemon_types"), key=lambda r: int(r["slot"])):
        if int(row["pokemon_id"]) in default:
            types[int(row["pokemon_id"])].append(int(row["type_id"]))
    for row in sorted(read("pokemon_stats"), key=lambda r: int(r["stat_id"])):
        if int(row["pokemon_id"]) in default and int(row["stat_id"]) <= 6:
            stats[int(row["pokemon_id"])].append(int(row["base_stat"]))
    for row in sorted(read("pokemon_abilities"), key=lambda r: int(r["slot"])):
        if int(row["pokemon_id"]) not in default:
            continue
        key = ability_ids[row["ability_id"]]
        if row["is_hidden"] == "1":
            hidden[int(row["pokemon_id"])] = key
        elif key not in own_abilities[int(row["pokemon_id"])]:
            own_abilities[int(row["pokemon_id"])].append(key)

    learnsets, taught = defaultdict(lambda: defaultdict(dict)), defaultdict(set)
    for row in read("pokemon_moves"):
        pokemon_id, group, move_id = int(row["pokemon_id"]), int(row["version_group_id"]), int(row["move_id"])
        if pokemon_id not in default or group not in VERSION_GROUPS or move_id not in move_ids:
            continue
        if row["pokemon_move_method_id"] == LEVEL_UP:
            known = learnsets[pokemon_id][group]
            known[move_ids[move_id]] = min(known.get(move_ids[move_id], 100), max(1, int(row["level"])))
        elif row["pokemon_move_method_id"] in TAUGHT:
            taught[pokemon_id].add(move_ids[move_id])

    evolutions = build_evolutions(species, {int(row["species_id"]): stats[pid] for pid, row in default.items()})
    used, output = set(), {}
    for pokemon_id, pokemon in sorted(default.items()):
        species_id = int(pokemon["species_id"])
        row = species[species_id]
        groups = learnsets[pokemon_id]
        group = next((g for g in VERSION_GROUPS if g in groups), None)
        if group is None:
            raise SystemExit(f"{names[species_id]} no tiene movimientos por nivel")
        learned = groups[group]
        by_tm = sorted(taught[pokemon_id] - set(learned))
        used.update(learned, by_tm)
        output[species_id] = {
            "n": names[species_id], "id": showdown_id(row["identifier"]), "t": types[pokemon_id],
            "s": STATS_FIXES.get(species_id, stats[pokemon_id]), "g": int(row["generation_id"]), "r": int(row["capture_rate"]),
            "x": int(pokemon["base_experience"]), "h": int(row["gender_rate"]),
            "l": int(row["is_legendary"] == "1" or row["is_mythical"] == "1"),
            "e": evolutions.get(species_id, []), "a": own_abilities[pokemon_id], "ao": hidden.get(pokemon_id, ""),
            "m": sorted([level, move] for move, level in learned.items()), "mt": by_tm,
        }

    # Solo las habilidades que tiene alguien: las demás no están en Showdown
    abilities = {key: value for key, value in abilities.items()
                 if any(key in entry["a"] or key == entry["ao"] for entry in output.values())}
    chart = [[0] * 18 for _ in range(18)]
    for row in read("type_efficacy"):
        if int(row["damage_type_id"]) <= 18 and int(row["target_type_id"]) <= 18:
            chart[int(row["damage_type_id"]) - 1][int(row["target_type_id"]) - 1] = int(row["damage_factor"])
    data = {"tipos": chart, "movimientos": {key: moves[key] for key in sorted(used)}, "habilidades": abilities,
            "naturalezas": natures, "objetos": items, "especies": output}
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    print(f"{OUTPUT.name}: {len(output)} especies, {len(used)} movimientos, {len(abilities)} habilidades, "
          f"{len(items)} objetos, {OUTPUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
