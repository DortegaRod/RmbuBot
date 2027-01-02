"""
Partida del juego de Pokémon: lo que tiene cada jugador, cómo se guarda y las reglas de la aventura y de las builds.
Sin Discord: las tarjetas y los botones están en pokemon.py, y los combates los resuelve pokemon_showdown.py.

- Explorar gasta una de las exploraciones, que se recuperan con el tiempo. Cada una es un combate: salvaje o contra un
  entrenador.
- A los salvajes se les captura durante el combate, con la fórmula de Escarlata y Púrpura: cuanta menos vida, mejor, y
  si se les debilita ya no se puede. Cada ball gasta el turno.
- Nadie sube por encima del nivel del siguiente líder: para seguir hay que ganarle.
- Cada región tiene ocho líderes y un campeón. Ganar la liga permite viajar a otra región, que sigue subiendo de nivel.
- Al acabar un combate el equipo se cura solo: lo que cuesta es el tiempo, no la vida.
- Las builds se hacen con entrenamiento (EVs y naturaleza, que llevan horas) y con objetos de la tienda.
"""

import json
import math
import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, NamedTuple, Optional, Tuple

import db
import pokemon_datos as datos
from pokemon_datos import GYMS, MAX_TEAM, MOVES, REGIONS, SPECIES, ZONES
from pokemon_emojis import emoji

HOUR = 3600
EXPLORE_COOLDOWN = 3 * HOUR
EXPLORE_MAX = 2           # Exploraciones que se pueden acumular
GYM_COOLDOWN = 12 * HOUR  # Entre dos intentos de gimnasio o de liga
TRAINING_TIME = 4 * HOUR  # De EVs o de naturaleza: mientras, no puede combatir
EV_PER_SESSION = 128

STARTER_LEVEL = 5
# Combates ganados para llegar del nivel de un líder al del siguiente: en la primera región y en las demás, donde
# hay menos niveles entre uno y otro
WINS_PER_MEDAL = (13, 22)
BENCH_SHARE = 0.7         # Parte de la experiencia para los del equipo que no han combatido
DEFEAT_SHARE = 0.25       # Parte que se gana aunque se pierda, por lo que se haya debilitado
TRAINER_CHANCE = 0.25
FIND_CHANCE = 0.35        # De encontrar algo al ganar explorando


# ==========================================
# MOCHILA Y TIENDA
# ==========================================

class Item(NamedTuple):
    emoji: str  # El de respaldo: para enseñarlo, item_emoji()
    name: str
    description: str
    price: Optional[int]  # None = no se vende
    badges: int = 0       # Medallas (entre todas las regiones) que hacen falta para comprarlo
    ball: float = 0


ITEMS: Dict[str, Item] = {  # Lo que no se equipa. Los objetos equipables están en datos.ITEMS
    "poke": Item("🔴", "Poké Ball", "Para capturar Pokémon salvajes", 200, ball=1),
    "super": Item("🔵", "Super Ball", "Captura mejor que una Poké Ball", 600, 2, 1.5),
    "ultra": Item("🟡", "Ultra Ball", "Captura mucho mejor que una Poké Ball", 1200, 5, 2),
    "master": Item("🟣", "Master Ball", "Nunca falla. Se consigue al ganar una liga", None, ball=math.inf),
    "menta": Item("🌱", "Menta", "Para cambiar la naturaleza de un Pokémon", 6000, 3),
    "capsula": Item("💊", "Cápsula Habilidad", "Cambia entre las habilidades normales de un Pokémon", 10000, 4),
    "chapa": Item("🏵️", "Chapa Plateada", "Sube a 31 el IV de una característica", 15000, 6),
    "parche": Item("🩹", "Parche Habilidad", "Da a un Pokémon su habilidad oculta", 40000, 8),
    "caramelo": Item("🍬", "Caramelo Raro", "Sube un nivel. Se encuentra explorando", None),
}
BALLS = tuple(key for key, item in ITEMS.items() if item.ball)

_TOP_ITEMS = {"choiceband", "choicescarf", "choicespecs", "lifeorb", "leftovers", "focussash", "assaultvest",
              "heavydutyboots", "rockyhelmet", "eviolite", "weaknesspolicy", "covertcloak", "clearamulet", "loadeddice"}
_TYPE_ITEMS = {"blackbelt", "blackglasses", "charcoal", "dragonfang", "fairyfeather", "hardstone", "magnet", "metalcoat",
               "miracleseed", "mysticwater", "nevermeltice", "poisonbarb", "sharpbeak", "silkscarf", "silverpowder",
               "softsand", "spelltag", "twistedspoon"}
HELD_GROUPS = {  # Grupo -> (emoji, nombre, precio, medallas)
    "bayas": ("🫐", "Bayas", 1500, 1),
    "tipos": ("🎯", "Potenciadores de tipo", 5000, 2),
    "utiles": ("🧰", "Objetos de combate", 8000, 4),
    "elite": ("💎", "Objetos de élite", 15000, 6),
}


def held_group(item_id: str) -> str:
    return ("bayas" if item_id.endswith("berry") else "tipos" if item_id in _TYPE_ITEMS
            else "elite" if item_id in _TOP_ITEMS else "utiles")


def held_items(group: str) -> List[str]:
    return sorted((key for key in datos.ITEMS if held_group(key) == group), key=lambda key: datos.ITEMS[key]["n"])


def item_emoji(item_id: str) -> str:
    """El de cualquier objeto; sin imagen propia, los equipables usan el de su grupo."""
    return emoji(f"obj_{item_id}", ITEMS[item_id].emoji if item_id in ITEMS else HELD_GROUPS[held_group(item_id)][0])


def medal_emoji(generation: int, number: int, fallback: str) -> str:
    """La medalla de un líder (del 1 al 8) de una región."""
    return emoji(f"medalla_{generation}_{number}", fallback)


def item_label(item_id: str) -> Tuple[str, str]:
    """(emoji, nombre) de cualquier objeto."""
    return item_emoji(item_id), ITEMS[item_id].name if item_id in ITEMS else datos.ITEMS[item_id]["n"]


def item_price(item_id: str) -> Tuple[Optional[int], int]:
    """(precio, medallas que hacen falta)."""
    if item_id in ITEMS:
        return ITEMS[item_id].price, ITEMS[item_id].badges
    _, _, price, badges = HELD_GROUPS[held_group(item_id)]
    return price, badges


def tm_price(move_id: str) -> int:
    """Precio de enseñar un movimiento con MT: cuanto más potente, más caro."""
    return 3000 if MOVES[move_id]["p"] <= 1 else 1000 + 50 * min(150, MOVES[move_id]["p"])


class GameError(Exception):
    """Algo que el jugador no puede hacer ahora. El texto se le enseña tal cual."""


# ==========================================
# JUGADOR
# ==========================================

@dataclass
class Player:
    user_id: int
    data: dict
    mons: Dict[int, dict] = field(default_factory=dict)  # Todos sus Pokémon, por su id
    _saved: Dict[int, str] = field(default_factory=dict)  # Cómo están en la base de datos

    # ---------- Progreso ----------

    @property
    def region(self) -> int:
        return self.data["region"]

    @property
    def progress(self) -> dict:
        """El de la región donde está: rank (ligas ganadas al llegar), med (medallas) y champ (liga ganada)."""
        return self.data["regions"][str(self.region)]

    @property
    def leagues(self) -> int:
        return sum(entry["champ"] for entry in self.data["regions"].values())

    @property
    def badges(self) -> int:
        """Medallas entre todas las regiones."""
        return sum(entry["med"] for entry in self.data["regions"].values())

    @property
    def goal(self) -> int:
        """Nivel del siguiente rival importante."""
        return datos.goal_level(self.progress["rank"], self.progress["med"])

    @property
    def level_cap(self) -> int:
        """Hasta qué nivel pueden subir sus Pokémon: el del siguiente rival de la región en la que más lejos ha llegado."""
        return max(datos.goal_level(entry["rank"], entry["med"]) for entry in self.data["regions"].values())

    @property
    def cap_reason(self) -> str:
        return "El límite sube al viajar a otra región." if self.progress["champ"] else "El límite sube con la siguiente medalla."

    # ---------- Equipo ----------

    @property
    def team(self) -> List[dict]:
        return [self.mons[mon_id] for mon_id in self.data["team"]]

    @property
    def box(self) -> List[dict]:
        """Los que están en el PC, los últimos primero."""
        in_team = set(self.data["team"])
        return [mon for mon_id, mon in sorted(self.mons.items(), reverse=True) if mon_id not in in_team]

    def ready_team(self) -> List[dict]:
        """Los del equipo que no están entrenando."""
        return [mon for mon in self.team if not mon["tr"]]

    def get(self, mon_id: int) -> dict:
        if mon_id not in self.mons:
            raise GameError("Ese Pokémon ya no está contigo.")
        return self.mons[mon_id]

    def add(self, mon: dict) -> bool:
        """Guarda un Pokémon nuevo. Devuelve True si entra en el equipo y False si va al PC."""
        mon["id"] = self.data["next"]
        self.data["next"] += 1
        self.mons[mon["id"]] = mon
        self.see(mon["sp"], caught=True)
        if len(self.data["team"]) < MAX_TEAM:
            self.data["team"].append(mon["id"])
            return True
        return False

    def see(self, species_id: int, caught: bool = False):
        dex = self.data["dex"]
        dex[str(species_id)] = max(dex.get(str(species_id), 0), 2 if caught else 1)

    def has_caught(self, species_id: int) -> bool:
        return self.data["dex"].get(str(species_id)) == 2

    # ---------- Mochila ----------

    def count(self, item_id: str) -> int:
        return self.data["bag"].get(item_id, 0)

    def give(self, item_id: str, amount: int = 1):
        self.data["bag"][item_id] = self.count(item_id) + amount

    def take(self, item_id: str):
        if not self.count(item_id):
            raise GameError(f"No te queda: **{item_label(item_id)[1]}**.")
        self.data["bag"][item_id] -= 1
        if not self.data["bag"][item_id]:
            del self.data["bag"][item_id]

    def pay(self, amount: int):
        if self.data["money"] < amount:
            raise GameError(f"No te llega: cuesta **{amount:,}\u00a0₽** y tienes **{self.data['money']:,}\u00a0₽**.".replace(",", "."))
        self.data["money"] -= amount

    # ---------- Esperas ----------

    def explorations(self, now: float) -> int:
        """Cuántas exploraciones tiene disponibles."""
        pending = max(0.0, self.data["explore_full"] - now)
        return max(0, EXPLORE_MAX - math.ceil(pending / EXPLORE_COOLDOWN))

    def next_exploration(self, now: float) -> Optional[int]:
        """Cuándo recupera la siguiente, o None si las tiene todas."""
        pending = self.data["explore_full"] - now
        if pending <= 0:
            return None
        return int(now + (pending % EXPLORE_COOLDOWN or EXPLORE_COOLDOWN))


def new_player(user_id: int, generation: int, species_id: int, rng: random.Random) -> Player:
    if species_id not in REGIONS[generation].starters:
        raise GameError("Ese no es uno de los iniciales de la región.")
    player = Player(user_id, {
        "region": generation, "regions": {str(generation): {"rank": 0, "med": 0, "champ": 0, "gift": 0}},
        "team": [], "next": 1, "dex": {}, "money": 2000, "bag": {"poke": 5}, "explore_full": 0, "gym_at": 0,
        "battle": None, "wins": 0, "msg": None,
    })
    player.add(datos.create(species_id, STARTER_LEVEL, rng))
    return player


# ==========================================
# BASE DE DATOS
# ==========================================

def init_db():
    with db.get_db_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS pokemon_jugadores (
            user_id INTEGER PRIMARY KEY,
            datos TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS pokemon_criaturas (
            user_id INTEGER NOT NULL,
            id INTEGER NOT NULL,
            datos TEXT NOT NULL,
            PRIMARY KEY (user_id, id)
        ) WITHOUT ROWID""")
        conn.execute("""CREATE TABLE IF NOT EXISTS pokemon_config (
            guild_id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL
        )""")


def _dump(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def load_player(user_id: int, now: Optional[float] = None) -> Optional[Player]:
    """La partida de alguien, con los entrenamientos que ya hayan terminado aplicados."""
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT datos FROM pokemon_jugadores WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return None
        saved = dict(conn.execute("SELECT id, datos FROM pokemon_criaturas WHERE user_id = ?", (user_id,)).fetchall())
    player = Player(user_id, json.loads(row["datos"]), {key: json.loads(text) for key, text in saved.items()}, saved)
    pending = player.data.pop("catch", None)
    if pending:  # Antes se capturaba tras vencerlo: quien lo dejó a medias se lo queda
        player.add(pending)
    for mon in player.mons.values():
        finish_training(mon, time.time() if now is None else now)
    return player


def save_player(player: Player):
    """Guarda la partida en una sola transacción; de los Pokémon, solo los que han cambiado."""
    current = {key: _dump(mon) for key, mon in player.mons.items()}
    with db.get_db_connection() as conn:
        conn.execute("INSERT OR REPLACE INTO pokemon_jugadores (user_id, datos) VALUES (?, ?)",
                     (player.user_id, _dump(player.data)))
        conn.executemany("INSERT OR REPLACE INTO pokemon_criaturas (user_id, id, datos) VALUES (?, ?, ?)",
                         [(player.user_id, key, text) for key, text in current.items() if player._saved.get(key) != text])
        conn.executemany("DELETE FROM pokemon_criaturas WHERE user_id = ? AND id = ?",
                         [(player.user_id, key) for key in player._saved if key not in current])
    player._saved = current


def load_channels() -> Dict[int, int]:
    with db.get_db_connection() as conn:
        return dict(conn.execute("SELECT guild_id, channel_id FROM pokemon_config").fetchall())


def save_channel(guild_id: int, channel_id: Optional[int]):
    with db.get_db_connection() as conn:
        if channel_id is None:
            conn.execute("DELETE FROM pokemon_config WHERE guild_id = ?", (guild_id,))
        else:
            conn.execute("INSERT OR REPLACE INTO pokemon_config (guild_id, channel_id) VALUES (?, ?)",
                         (guild_id, channel_id))


# ==========================================
# AVENTURA
# ==========================================

class Encounter(NamedTuple):
    """Un combate por empezar. `info` se guarda con la partida mientras dura."""
    team: List[dict]
    foes: List[dict]
    clever: bool
    info: dict


def _fighting_team(player: Player) -> List[dict]:
    team = player.ready_team()
    if not team:
        raise GameError("Todo tu equipo está entrenando. Saca a alguien del PC o espera a que termine.")
    return team


def explore(player: Player, zone: str, now: float, rng: random.Random) -> Encounter:
    """Gasta una exploración y busca un combate en esa zona."""
    team = _fighting_team(player)
    if not player.explorations(now):
        raise GameError(f"Tu equipo está descansando. Podrás explorar <t:{player.next_exploration(now)}:R>.")
    player.data["explore_full"] = max(now, player.data["explore_full"]) + EXPLORE_COOLDOWN
    place, progress = ZONES[zone], player.progress
    low, high = datos.wild_levels(progress["rank"], progress["med"])
    info = {"zone": zone, "ids": [mon["id"] for mon in team]}
    if rng.random() < TRAINER_CHANCE:
        count = 1 if player.badges < 2 else 2 if player.badges < 6 else 3
        foes = datos.trainer_team(player.region, place.types, high, count, rng)
        info.update(kind="trainer", title=f"{datos.zone_emoji(zone)} Entrenador · {place.name}")
    else:
        level = rng.randint(low, high)
        foes = [datos.create(datos.random_species(player.region, place.types, level, rng), level, rng)]
        info.update(kind="wild", title=f"{datos.zone_emoji(zone)} {datos.name(foes[0])} salvaje",
                    known=player.has_caught(foes[0]["sp"]))
    for foe in foes:
        player.see(foe["sp"])
    return Encounter(team, foes, info["kind"] == "trainer", dict(info, foes=foes))


def challenge(player: Player, now: float) -> Encounter:
    """Reta al siguiente líder o, con las ocho medallas, al campeón."""
    team = _fighting_team(player)
    if player.data["gym_at"] > now:
        raise GameError(f"Podrás volver a intentarlo <t:{int(player.data['gym_at'])}:R>.")
    player.data["gym_at"] = now + GYM_COOLDOWN
    region, progress = REGIONS[player.region], player.progress
    info = {"ids": [mon["id"] for mon in team]}
    if progress["med"] < GYMS:
        leader = region.leaders[progress["med"]]
        foes = datos.gym_team(player.region, progress["med"], progress["rank"])
        medal = medal_emoji(player.region, progress["med"] + 1, "🏛️")
        info.update(kind="gym", title=f"{medal} {leader.name} · {datos.type_label(leader.type)}")
    else:
        foes = datos.champion_team(player.region, progress["rank"])
        info.update(kind="champion", title=f"{emoji('menu_liga')} {region.champion} · Liga de {region.name}")
    for foe in foes:
        player.see(foe["sp"])
    return Encounter(team, foes, True, dict(info, foes=foes))


def battle_xp(player: Player, foe: dict) -> int:
    """
    Experiencia por debilitar a un rival. Está medida en combates: con WINS_PER_MEDAL victorias se pasa del nivel de
    un líder al del siguiente, en cualquier momento de la aventura.
    """
    progress = player.progress
    goal = player.goal
    if progress["med"]:
        previous = datos.goal_level(progress["rank"], progress["med"] - 1)
    else:
        previous = datos.goal_level(progress["rank"] - 1, GYMS) if progress["rank"] else STARTER_LEVEL
    step = datos.xp_for_level(goal) - datos.xp_for_level(min(previous, goal - 2))
    # Los más raros dan más y los que están por debajo del nivel que toca, menos
    rarity = max(0.75, min(1.4, SPECIES[foe["sp"]]["x"] / (60 + 2 * foe["lv"])))
    return max(1, int(step / WINS_PER_MEDAL[min(progress["rank"], 1)] * rarity * min(1.0, (foe["lv"] / goal) ** 2 + 0.25)))


@dataclass
class Result:
    won: bool
    lines: List[str]
    news: List[str] = field(default_factory=list)  # Logros que se anuncian en el canal («{}» es quien juega)
    evolve: List[int] = field(default_factory=list)  # Pokémon que pueden evolucionar


def _share_xp(player: Player, battle: dict, won: bool, result: Result):
    """Experiencia por los rivales debilitados o capturados."""
    info, cap = battle["info"], player.level_cap
    beaten = [info["foes"][mon["slot"]] for mon in battle["sides"][1] if mon["hp"] <= 0 or battle.get("caught")]
    total = sum(battle_xp(player, foe) for foe in beaten)
    if info["kind"] == "trainer":  # Varios rivales flojos valen como un combate y medio
        total = int(total * 1.5 / len(info["foes"]))
    elif info["kind"] in ("gym", "champion"):
        total = int(total * 2 / len(info["foes"]))
    if not won:
        total = int(total * DEFEAT_SHARE)
    if not total:
        return
    result.lines.append(f"{emoji('menu_experiencia')} Tu equipo gana experiencia (+{total:,})".replace(",", "."))
    capped = []
    for mon_id in info["ids"]:
        mon = player.mons.get(mon_id)
        if mon is None:
            continue
        share = 1.0 if mon_id in info["used"] else BENCH_SHARE
        levels, learned, pending = datos.gain_xp(mon, int(total * share), cap)
        if cap <= mon["lv"] < datos.MAX_LEVEL:
            capped.append(datos.name(mon))
        if not levels:
            continue
        line = f"⬆️ {datos.mon_icon(mon['sp'])}**{datos.name(mon)}** sube al nivel **{mon['lv']}**"
        if learned:
            line += f" y aprende **{', '.join(MOVES[m]['n'] for m in learned)}**"
        if pending:
            line += f" · puede aprender {', '.join(MOVES[m]['n'] for m in pending)} (en su ficha)"
        result.lines.append(line)
        if datos.evolutions(mon):
            result.evolve.append(mon_id)
            result.lines.append(f"{emoji('menu_evolucionar')} ¡**{datos.name(mon)}** puede evolucionar!")
    if capped:
        result.lines.append(f"-# 🔒 En el límite de nivel ({cap}): {', '.join(capped)}")


def _find_something(player: Player, rng: random.Random, result: Result):
    options = {"poke": 30, "super": 20 if player.badges >= 2 else 0, "ultra": 12 if player.badges >= 5 else 0,
               "caramelo": 12, "menta": 6 if player.badges >= 3 else 0, "capsula": 3 if player.badges >= 4 else 0,
               "chapa": 3 if player.badges >= 6 else 0, "held": 14}
    found = rng.choices(list(options), list(options.values()))[0]
    if found == "held":
        found = rng.choice([key for key in datos.ITEMS if item_price(key)[1] <= player.badges + 1])
    amount = 3 if found == "poke" else 2 if found == "super" else 1
    player.give(found, amount)
    icon, label = item_label(found)
    result.lines.append(f"{icon} Has encontrado: **{label}**" + (f" ×{amount}" if amount > 1 else ""))


def _earn(player: Player, amount: int, result: Result):
    player.data["money"] += amount
    result.lines.append(f"{emoji('menu_dinero')} Ganas **{amount:,}\u00a0₽**".replace(",", "."))


def finish_battle(player: Player, rng: random.Random) -> Result:
    """Reparte lo que toque al acabar el combate en marcha y lo cierra."""
    battle = player.data["battle"]
    info, won = battle["info"], battle["winner"] == 0
    player.data["battle"] = None
    result = Result(won, [])
    _share_xp(player, battle, won, result)
    level = max(foe["lv"] for foe in info["foes"])
    if not won:
        return result

    player.data["wins"] += 1
    progress, region = player.progress, REGIONS[player.region]
    if info["kind"] == "wild":
        _earn(player, 100 + 15 * level, result)
        if battle.get("caught"):
            _keep(player, info["foes"][0], result)
    elif info["kind"] == "trainer":
        _earn(player, 300 + 50 * level, result)
    elif info["kind"] == "gym":
        leader = region.leaders[progress["med"]]
        _earn(player, 1000 + 150 * level, result)
        medal = medal_emoji(player.region, progress["med"] + 1, "🏅")
        progress["med"] += 1
        result.lines.insert(0, f"{medal} **{leader.name}** te entrega: **{leader.badge}**")
        result.news.append(f"{medal} {{}} ha vencido a **{leader.name}** y consigue: **{leader.badge}** "
                           f"({region.name}, {progress['med']}/{GYMS})")
        unlocked = [item.name for item in ITEMS.values() if item.badges == player.badges]
        unlocked += [name for _, name, _, badges in HELD_GROUPS.values() if badges == player.badges]
        if unlocked:
            result.lines.append(f"{emoji('menu_tienda')} Nuevo en la tienda: {', '.join(unlocked)}")
    else:
        first = not progress["champ"]
        _earn(player, (1000 + 300 * level) if first else 100 * level, result)
        if first:
            progress["champ"] = 1
            player.give("master")
            result.lines.insert(0, f"{emoji('menu_liga')} ¡Has ganado la Liga de **{region.name}**! Te llevas una **Master Ball** "
                                   "y ya puedes viajar a otra región.")
            result.news.append(f"{emoji('menu_liga')} ¡{{}} ha vencido a **{region.champion}** y gana la Liga de **{region.name}**!")
    if info["kind"] in ("wild", "trainer") and rng.random() < FIND_CHANCE:
        _find_something(player, rng, result)
    return result


CATCH_STATUS = {"slp": 2.5, "frz": 2.5, "par": 1.5, "brn": 1.5, "psn": 1.5, "tox": 1.5}
CRITICAL = ((600, 2.5), (450, 2), (300, 1.5), (150, 1), (30, 0.5))  # Más de tantas especies capturadas -> modificador


def catch_rate(foe: dict, state: dict, ball: str) -> float:
    """
    Ratio de captura de Escarlata y Púrpura, de 0 a 255 o más (https://www.dragonflycave.com/mechanics/gen-ix-capturing).
    `state` es cómo está en el combate. Falta lo que aquí no existe: bocadillos, pillarlo por la espalda y la
    penalización por medallas, que nunca se daría con los niveles de los salvajes.
    """
    health = (3 * state["maxhp"] - 2 * state["hp"]) / (3 * state["maxhp"])
    low_level = max(1.0, (36 - 2 * foe["lv"]) / 10)
    return health * SPECIES[foe["sp"]]["r"] * ITEMS[ball].ball * low_level * CATCH_STATUS.get(state["status"], 1)


def _hold_chance(rate: float) -> float:
    """Probabilidad de que la ball aguante cada intento de escapar: cuatro, o uno si la captura es crítica."""
    return 1.0 if rate >= 255 else int(65536 / (255 / rate) ** (3 / 16)) / 65536


def _critical_chance(player: Player, rate: float) -> float:
    caught = sum(1 for value in player.data["dex"].values() if value == 2)
    return int(min(255.0, rate) * next((value for over, value in CRITICAL if caught > over), 0) / 6) / 256


def catch_chance(player: Player, foe: dict, state: dict, ball: str) -> float:
    """Probabilidad total de capturarlo ahora mismo con esa ball."""
    rate = catch_rate(foe, state, ball)
    hold, critical = _hold_chance(rate), _critical_chance(player, rate)
    return critical * hold + (1 - critical) * hold ** 4


def can_throw(battle: dict) -> bool:
    """¿Puede lanzar una ball? Solo a los salvajes, y no a mitad de un ataque de varios turnos."""
    active = ((battle["request"] or {}).get("active") or [None])[0]
    if battle["info"]["kind"] != "wild" or not active:
        return False
    return not (active.get("trapped") and "pp" not in active["moves"][0])


def throw_ball(player: Player, ball: str, rng: random.Random) -> Tuple[bool, str]:
    """Lanza una ball al salvaje del combate: (capturado, lo que ha pasado). Si falla, quien llama gasta el turno."""
    battle = player.data["battle"]
    if ball not in BALLS or not can_throw(battle):
        raise GameError("Ahora mismo no puedes lanzar una ball.")
    player.take(ball)
    foe, state = battle["info"]["foes"][0], battle["sides"][1][0]
    rate = catch_rate(foe, state, ball)
    hold, critical = _hold_chance(rate), rng.random() < _critical_chance(player, rate)
    tries = 1 if critical else 4
    held = next((count for count in range(tries) if rng.random() >= hold), tries)
    text = f"{item_emoji(ball)} Lanzas: **{ITEMS[ball].name}**"
    if held < tries:
        shakes = "" if critical or not held else f" · se agita {held} {'vez' if held == 1 else 'veces'}"
        return False, f"{text}{shakes} · ¡se ha escapado!"
    battle.update(caught=True, ended=True, winner=0)
    return True, text + (" · ¡captura crítica!" if critical else "")


def _keep(player: Player, mon: dict, result: Result):
    """El salvaje capturado pasa a ser suyo."""
    name, new = datos.name(mon), not player.has_caught(mon["sp"])
    in_team = player.add(mon)
    result.lines.insert(0, "➕ Se une a tu equipo." if in_team else f"{emoji('menu_pc')} Va al PC, porque tu equipo está completo.")
    if new:
        result.lines.insert(1, f"{emoji('menu_pokedex')} Nuevo en la Pokédex.")
    if mon["sh"] or SPECIES[mon["sp"]]["l"]:
        kind = "legendario variocolor" if mon["sh"] and SPECIES[mon["sp"]]["l"] else "variocolor" if mon["sh"] else "legendario"
        result.news.append(f"{'✨' if mon['sh'] else '🌠'} ¡{{}} ha capturado a {datos.mon_icon(mon['sp'])}**{name}**, un Pokémon {kind}!")


def travel(player: Player, generation: int):
    """Viaja a otra región. La primera vez, su dificultad parte de las ligas ya ganadas."""
    if not player.progress["champ"] and str(generation) not in player.data["regions"]:
        raise GameError(f"Para viajar a una región nueva tienes que ganar la Liga de {REGIONS[player.region].name}.")
    if str(generation) not in player.data["regions"]:
        player.data["regions"][str(generation)] = {"rank": player.leagues, "med": 0, "champ": 0, "gift": 1}
    player.data["region"] = generation


def claim_gift(player: Player, species_id: int, rng: random.Random) -> dict:
    """El inicial que regala el profesor al llegar a una región nueva."""
    if not player.progress["gift"] or species_id not in REGIONS[player.region].starters:
        raise GameError("Ya tienes tu inicial de esta región.")
    player.progress["gift"] = 0
    mon = datos.create(species_id, datos.wild_levels(player.progress["rank"], 0)[0], rng)
    player.add(mon)
    return mon


# ==========================================
# EQUIPO Y BUILDS
# ==========================================

def _check_idle(mon: dict):
    if mon["tr"]:
        raise GameError(f"**{datos.name(mon)}** está entrenando: termina <t:{int(mon['tr']['until'])}:R>.")


def make_first(player: Player, mon_id: int):
    player.get(mon_id)
    if mon_id in player.data["team"]:
        player.data["team"].remove(mon_id)
        player.data["team"].insert(0, mon_id)


def store(player: Player, mon_id: int):
    """Del equipo al PC."""
    player.get(mon_id)
    if mon_id in player.data["team"]:
        if len(player.data["team"]) == 1:
            raise GameError("No puedes quedarte sin equipo.")
        player.data["team"].remove(mon_id)


def join_team(player: Player, mon_id: int, replaced: Optional[int] = None):
    """Del PC al equipo. Con el equipo completo hay que decir a quién sustituye."""
    player.get(mon_id)
    team = player.data["team"]
    if mon_id in team:
        return
    if replaced is not None and replaced in team:
        team[team.index(replaced)] = mon_id
    elif len(team) < MAX_TEAM:
        team.append(mon_id)
    else:
        raise GameError("Tu equipo está completo: elige a quién sustituye.")


def release(player: Player, mon_id: int):
    mon = player.get(mon_id)
    store(player, mon_id)
    if mon["it"]:
        player.give(mon["it"])
    del player.mons[mon_id]


def set_moves(mon: dict, moves: List[str]):
    known = datos.known_moves(mon)
    if not moves or len(moves) > datos.MAX_MOVES or any(move not in known for move in moves):
        raise GameError("Elige entre uno y cuatro movimientos que conozca.")
    forgotten = [move for move in mon["mv"] if move not in moves and move not in datos.learnable(mon["sp"], mon["lv"])]
    mon["mt"] = list(dict.fromkeys(mon["mt"] + forgotten))  # Lo que sabía de antes de evolucionar no se pierde
    mon["mv"] = list(moves)


def teach(player: Player, mon: dict, move_id: str) -> bool:
    """Compra una MT y se la enseña. Devuelve True si ya lo lleva puesto (tenía hueco)."""
    if move_id not in datos.teachable(mon):
        raise GameError("No puede aprender ese movimiento.")
    player.pay(tm_price(move_id))
    mon["mt"].append(move_id)
    if len(mon["mv"]) < datos.MAX_MOVES:
        mon["mv"].append(move_id)
        return True
    return False


def hold(player: Player, mon: dict, item_id: Optional[str]):
    """Equipa un objeto de la mochila (None = quitar el que lleva)."""
    if item_id is not None:
        if item_id not in datos.ITEMS:
            raise GameError("Ese objeto no se puede equipar.")
        player.take(item_id)
    if mon["it"]:
        player.give(mon["it"])
    mon["it"] = item_id


def _start_training(player: Player, mon: dict, now: float, kind: str, value):
    _check_idle(mon)
    if mon["id"] in player.data["team"] and player.ready_team() == [mon]:
        raise GameError("Es el único de tu equipo que puede combatir: mete a otro antes de ponerlo a entrenar.")
    mon["tr"] = {"until": int(now + TRAINING_TIME), "kind": kind, "value": value}


def train_ev(player: Player, mon: dict, index: int, now: float):
    if mon["ev"][index] >= datos.MAX_EV:
        raise GameError(f"Ya tiene los EVs al máximo en {datos.STAT_NAMES[index]}.")
    if sum(mon["ev"]) >= datos.MAX_EV_TOTAL:
        raise GameError(f"Ya ha repartido sus {datos.MAX_EV_TOTAL} EVs. Bórralos para cambiarlos.")
    _start_training(player, mon, now, "ev", index)


def train_nature(player: Player, mon: dict, nature_id: str, now: float):
    if nature_id not in datos.NATURES or nature_id == mon["na"]:
        raise GameError("Elige una naturaleza distinta de la que tiene.")
    if not player.count("menta"):
        raise GameError(f"Necesitas una **Menta** {item_emoji('menta')} para cambiar la naturaleza.")
    _start_training(player, mon, now, "na", nature_id)
    player.take("menta")


def finish_training(mon: dict, now: float):
    training = mon["tr"]
    if not training or training["until"] > now:
        return
    if training["kind"] == "ev":
        index = training["value"]
        mon["ev"][index] += min(EV_PER_SESSION, datos.MAX_EV - mon["ev"][index], datos.MAX_EV_TOTAL - sum(mon["ev"]))
    else:
        mon["na"] = training["value"]
    mon["tr"] = None


def reset_ev(mon: dict):
    _check_idle(mon)
    mon["ev"] = [0] * 6


def set_ability(player: Player, mon: dict, ability_id: str):
    """Cambia la habilidad: entre las normales con una cápsula; a la oculta, con un parche."""
    species = SPECIES[mon["sp"]]
    if ability_id == mon["ab"] or ability_id not in species["a"] + [species["ao"]]:
        raise GameError("Elige otra de sus habilidades.")
    hidden = ability_id not in species["a"]
    # De la oculta a una normal también hace falta un parche, como en los juegos
    player.take("parche" if hidden or mon["ab"] not in species["a"] else "capsula")
    mon["ab"] = ability_id


def max_iv(player: Player, mon: dict, index: int):
    if mon["iv"][index] >= 31:
        raise GameError(f"Su IV de {datos.STAT_NAMES[index]} ya es 31, el máximo.")
    player.take("chapa")
    mon["iv"][index] = 31


def eat_candy(player: Player, mon: dict) -> Result:
    if mon["lv"] >= datos.MAX_LEVEL:
        raise GameError("Ya está al nivel máximo.")
    if mon["lv"] >= player.level_cap:
        raise GameError(f"Está en el límite de nivel ({player.level_cap}). {player.cap_reason}")
    player.take("caramelo")
    _, learned, pending = datos.gain_xp(mon, datos.xp_for_level(mon["lv"] + 1) - mon["xp"])
    lines = [f"⬆️ Sube al nivel **{mon['lv']}**."]
    if learned or pending:
        lines.append(f"{emoji('menu_mt', '📖')} {'Aprende' if learned else 'Puede aprender'}: "
                     f"**{', '.join(MOVES[m]['n'] for m in learned or pending)}**")
    return Result(True, lines)


def evolve(player: Player, mon: dict, species_id: int) -> str:
    if species_id not in datos.evolutions(mon):
        raise GameError("Todavía no puede evolucionar a ese Pokémon.")
    before = datos.name(mon)
    datos.evolve(mon, species_id)
    player.see(species_id, caught=True)
    return f"{emoji('menu_evolucionar')} ¡**{before}** ha evolucionado a {datos.mon_icon(mon['sp'])}**{datos.name(mon)}**!"


def buy(player: Player, item_id: str, amount: int = 1):
    price, badges = item_price(item_id)
    if price is None:
        raise GameError("Eso no se vende.")
    if player.badges < badges:
        raise GameError(f"Necesitas {badges} medallas para comprarlo (tienes {player.badges}).")
    player.pay(price * amount)
    player.give(item_id, amount)
