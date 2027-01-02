"""
Juego de Pokémon: /pokemon, una aventura RPG por el chat.

- Cada persona tiene un solo mensaje, que se va actualizando. Lo ve todo el mundo, pero solo lo maneja su dueño.
- Las reglas están en pokemon_partida.py, el mundo en pokemon_datos.py y los combates los resuelve el simulador de
  Pokémon Showdown (pokemon_showdown.py). Aquí solo se dibujan las tarjetas y se atienden los botones.
- Los botones son persistentes: llevan en su custom_id de quién son, qué hacen y con qué. Los de un combate llevan
  también en qué momento se dibujaron, para que pulsar dos veces no gaste dos turnos.

Cómo se dibujan las tarjetas (de las guías de Discord para botones y de accesibilidad):
- Título, de quién es y lo importante arriba; los controles, debajo de aquello a lo que se refieren.
- Un solo botón azul por tarjeta, el siguiente paso lógico. Rojo solo para lo que no tiene vuelta atrás, verde para
  lo bueno (evolucionar, un ataque muy eficaz) y los demás grises. Etiquetas de 34 caracteres como mucho.
- El color nunca es la única pista: los ataques muy eficaces llevan también su multiplicador.
- Lo que no hace falta a la vista va en un menú, y de él se vuelve siempre con «Volver» o «Campamento».

Con /setup-pokemon se elige el canal del juego; sin él, se puede jugar en cualquiera.
"""

import asyncio
import logging
import random
import re
import time
from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Tuple, Union

import discord
from discord import app_commands, ui
from discord.ext import commands
from discord.utils import escape_markdown

import pokemon_datos as datos
import pokemon_emojis
import pokemon_partida as partida
import pokemon_showdown as showdown
import tarjetas
from pokemon_datos import GYMS, MAX_TEAM, MOVES, REGIONS, SPECIES, STAT_NAMES, ZONES
from pokemon_emojis import emoji
from pokemon_partida import GameError, Player
from tarjetas import NO_MENTIONS

logger = logging.getLogger(__name__)

PAGE = 25       # Opciones de un menú de Discord
BOX_PAGE = 10   # Pokémon por página del PC
MAX_LABEL = 34  # Lo que recomienda Discord para un botón con emoji
MAX_LOG = 1800  # Caracteres de lo que ha pasado en el turno (un emoji propio ocupa más de 30)
CATEGORIES = {1: "Estado", 2: "Físico", 3: "Especial"}
CATEGORY_EMOJIS = {1: "cat_estado", 2: "cat_fisico", 3: "cat_especial"}
MOVE_LABELS = {"struggle": "Forcejeo", "recharge": "Recuperarse"}
STATUS_LABELS = {"par": "Paralizado", "slp": "Dormido", "frz": "Congelado", "brn": "Quemado", "psn": "Envenenado",
                 "tox": "Muy envenenado", "fnt": "Debilitado"}
BOOST_LABELS = {"atk": "Atq", "def": "Def", "spa": "AtE", "spd": "DfE", "spe": "Vel", "accuracy": "Pre", "evasion": "Eva"}


def money(amount: int) -> str:
    return f"{amount:,}\u00a0₽".replace(",", ".")


def cut(text: str, size: int = 100) -> str:
    return text if len(text) <= size else text[:size - 1] + "…"


# ==========================================
# BOTONES Y MENÚS
# ==========================================

class GameButton(ui.DynamicItem[ui.Button],
                 template=r"reimbou:pkm:(?P<owner>\d+):(?P<action>[a-z]+):(?P<arg>[\w.-]*)"):
    """Botón del juego. Solo le hace caso a su dueño."""

    def __init__(self, owner: int, action: str, arg: Union[str, int] = "", label: Optional[str] = None, *, emoji=None,
                 style: discord.ButtonStyle = discord.ButtonStyle.secondary, disabled: bool = False):
        super().__init__(ui.Button(label=cut(label, MAX_LABEL) if label else None, emoji=emoji, style=style, disabled=disabled,
                                   custom_id=f"reimbou:pkm:{owner}:{action}:{arg}"))
        self.owner, self.action, self.arg = owner, action, str(arg)

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: ui.Button, match: re.Match):
        return cls(int(match["owner"]), match["action"], match["arg"], item.label, emoji=item.emoji, style=item.style)

    async def callback(self, interaction: discord.Interaction):
        await tarjetas.run_safely(interaction, self._press)

    async def _press(self, interaction: discord.Interaction):
        await interaction.client.get_cog("PokemonCog").act(interaction, self.owner, self.action, self.arg, [])


class GameSelect(ui.DynamicItem[ui.Select],
                 template=r"reimbou:pkmsel:(?P<owner>\d+):(?P<action>[a-z]+):(?P<arg>[\w.-]*)"):
    """Menú del juego: como un botón, pero con lo elegido."""

    def __init__(self, owner: int, action: str, arg: Union[str, int] = "", placeholder: Optional[str] = None,
                 options: Optional[List[discord.SelectOption]] = None, *, min_values: int = 1, max_values: int = 1):
        super().__init__(ui.Select(custom_id=f"reimbou:pkmsel:{owner}:{action}:{arg}", placeholder=placeholder,
                                   options=options or [], min_values=min_values, max_values=max_values))
        self.owner, self.action, self.arg = owner, action, str(arg)

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: ui.Select, match: re.Match):
        return cls(int(match["owner"]), match["action"], match["arg"], item.placeholder, item.options,
                   min_values=item.min_values, max_values=item.max_values)

    async def callback(self, interaction: discord.Interaction):
        await tarjetas.run_safely(interaction, self._choose)

    async def _choose(self, interaction: discord.Interaction):
        values = (interaction.data or {}).get("values", [])
        await interaction.client.get_cog("PokemonCog").act(interaction, self.owner, self.action, self.arg, values)


def option(label: str, value: Union[str, int], description: str = "", *, emoji=None, default: bool = False):
    return discord.SelectOption(label=cut(label), value=str(value), description=cut(description) or None, emoji=emoji,
                                default=default)


def add_pages(card: tarjetas.Card, owner: int, options: List[discord.SelectOption], page: int, *,
              pick: Tuple[str, str], turn: Tuple[str, str], placeholder: str, size: int = PAGE) -> tarjetas.Card:
    """Un menú con una página de opciones y, si hay más, las flechas. `pick` y `turn`: (acción, prefijo del dato)."""
    pages = max(1, -(-len(options) // size))
    page = min(max(0, page), pages - 1)
    card.buttons(GameSelect(owner, pick[0], pick[1], placeholder, options[page * size:(page + 1) * size]))
    if pages > 1:
        card.buttons(GameButton(owner, turn[0], f"{turn[1]}{page - 1 if page else 'x'}", emoji="◀️", disabled=page == 0),
                     GameButton(owner, "nada", "", f"{page + 1} / {pages}", disabled=True),
                     GameButton(owner, turn[0], f"{turn[1]}{page + 1}", emoji="▶️", disabled=page == pages - 1))
    return card


# ==========================================
# TARJETAS
# ==========================================

def new_card(colour: discord.Colour, notice: Optional[str] = None) -> tarjetas.Card:
    """Una tarjeta, con lo que acaba de pasar arriba del todo si hay algo que contar."""
    card = tarjetas.Card(colour)
    if notice:
        card.text(notice).separator()
    return card


def type_colour(species_id: int) -> discord.Colour:
    return discord.Colour(datos.TYPE_COLOURS[SPECIES[species_id]["t"][0] - 1])


def title(text: str, player: Player, *details: str) -> str:
    """Título de una tarjeta y, debajo y en pequeño, de quién es: las ve todo el canal."""
    return f"## {text}\n-# " + tarjetas.ITEM_SEP.join([*details, f"Partida de <@{player.user_id}>"])


def wallet(player: Player) -> str:
    return f"{emoji('menu_dinero')} **{money(player.data['money'])}**"


def medal_icon(player: Player) -> str:
    """Para contar medallas: la primera de la región en la que está."""
    return partida.medal_emoji(player.region, 1, "🏅")


def progress_bar(part: float, size: int = 10) -> str:
    filled = min(size, int(part * size))
    return "▰" * filled + "▱" * (size - filled)


def home_button(player: Player, primary: bool = False) -> GameButton:
    return GameButton(player.user_id, "hub", "", "Campamento", emoji=emoji("menu_campamento"),
                      style=discord.ButtonStyle.primary if primary else discord.ButtonStyle.secondary)


def mon_button(player: Player, mon: dict) -> GameButton:
    return GameButton(player.user_id, "mon", mon["id"], "Volver", emoji="↩️")


def shop_button(player: Player, group: str) -> GameButton:
    return GameButton(player.user_id, "shop", group, "Ir a la tienda", emoji=emoji("menu_tienda"))


def zone_select(player: Player) -> GameSelect:
    return GameSelect(player.user_id, "explore", "", "¿Dónde exploras?", [
        option(zone.name, key, ", ".join(datos.TYPES[t - 1] for t in zone.types), emoji=datos.zone_emoji(key))
        for key, zone in ZONES.items()])


def mon_line(mon: dict) -> str:
    """Un Pokémon en una línea, para las listas."""
    parts = [f"{datos.mon_icon(mon['sp'])}{datos.type_emojis(mon['sp'])} **{datos.name(mon)}** Nv {mon['lv']}"]
    if mon["tr"]:
        parts.append(f"{emoji('menu_entrenar')} hasta <t:{mon['tr']['until']}:t>")
    elif datos.evolutions(mon):
        parts.append(emoji("menu_evolucionar") + " puede evolucionar")
    return tarjetas.ITEM_SEP.join(parts)


def mon_option(mon: dict) -> discord.SelectOption:
    details = f"{datos.NATURES[mon['na']]['n']} · {datos.ABILITIES[mon['ab']]['n']} · IVs {round(sum(mon['iv']) / 1.86)}\u00a0%"
    return option(f"{datos.name(mon)} · Nv {mon['lv']}", mon["id"], details,
                  emoji=datos.mon_emoji(mon["sp"]))


def welcome_card(user_id: int) -> tarjetas.Card:
    card = new_card(tarjetas.INFO)
    card.text("## 🐾 Tu aventura Pokémon\n"
              "Elige una región y un inicial, explora, captura, monta tu equipo y gana las ocho medallas y la Liga. "
              "Después podrás viajar a otra región con todo lo que tengas.")
    card.note("Las esperas son largas a propósito: un par de combates, a otra cosa, y vuelves luego.")
    card.buttons(GameSelect(user_id, "start", "", "¿En qué región empiezas?", [
        option(region.name, generation, ", ".join(SPECIES[s]["n"] for s in region.starters))
        for generation, region in REGIONS.items()]))
    return card


def starters_card(user_id: int, generation: int, action: str) -> tarjetas.Card:
    region = REGIONS[generation]
    card = new_card(tarjetas.INFO).text(f"## 🐾 {region.name}\nElige a tu compañero.")
    for species_id in region.starters:
        species = SPECIES[species_id]
        card.section(f"### {species['n']}\n{' · '.join(map(datos.type_label, species['t']))}\n"
                     f"-# {datos.ABILITIES[species['a'][0]]['n']}", datos.artwork(species_id))
    card.buttons(*(GameButton(user_id, action, f"{generation}.{species_id}", SPECIES[species_id]["n"],
                              emoji=datos.mon_emoji(species_id)) for species_id in region.starters))
    if action == "starter":
        card.buttons(GameButton(user_id, "welcome", "", "Otra región", emoji="↩️"))
    return card


def _rival_text(player: Player, now: float) -> Tuple[str, str]:
    """(texto, etiqueta del botón) del siguiente rival importante."""
    region, progress = REGIONS[player.region], player.progress
    if progress["med"] < GYMS:
        leader = region.leaders[progress["med"]]
        medal = partida.medal_emoji(player.region, progress["med"] + 1, "🏛️")
        head, detail, label = f"{medal} {leader.name}", f"{datos.type_label(leader.type)} · nivel {player.goal}", "Retar"
    else:
        head, detail = f"{emoji('menu_liga')} {region.champion}", f"Liga de {region.name} · nivel {player.goal}"
        label = "Repetir Liga" if progress["champ"] else "Ir a la Liga"
        if progress["champ"]:
            detail += " · ya la has ganado"
    if player.data["gym_at"] > now:
        detail += f"\n-# ⏳ Podrás retarle <t:{int(player.data['gym_at'])}:R>"
    detail += f"\n-# 🔒 Límite de nivel de tu equipo: **{player.level_cap}**"
    return f"### {head}\n-# {detail}", label


def hub_card(player: Player, now: float, notice: Optional[str] = None) -> tarjetas.Card:
    """Campamento: cómo va todo y qué hacer ahora, de lo más a lo menos frecuente."""
    owner, region, progress, lead = player.user_id, REGIONS[player.region], player.progress, player.team[0]
    medals = pokemon_emojis.medals(player.region, progress["med"])
    card = new_card(type_colour(lead["sp"]), notice)
    card.section(f"{title(emoji('menu_campamento') + ' Campamento', player)}\n"
                 f"{emoji('menu_viajar', '📍')} **{region.name}**{tarjetas.FIELD_SEP}"
                 f"{medal_icon(player)} **{progress['med']}/{GYMS}**"
                 f"{' ' + emoji('menu_liga') if progress['champ'] else ''}{tarjetas.FIELD_SEP}{wallet(player)}"
                 + (f"\n{medals}" if medals else ""),
                 datos.artwork(lead["sp"], lead["sh"]))
    card.text("\n".join(map(mon_line, player.team)))
    card.buttons(GameSelect(owner, "mon", "", "Ver o preparar un Pokémon", [mon_option(mon) for mon in player.team]))

    card.separator()
    available, (low, high) = player.explorations(now), datos.wild_levels(progress["rank"], progress["med"])
    waiting = f" · otra <t:{player.next_exploration(now)}:R>" if available < partida.EXPLORE_MAX else ""
    card.text(f"### {emoji('menu_explorar')} Explorar\n-# Te quedan **{available}** de {partida.EXPLORE_MAX}{waiting}\n"
              f"-# Salvajes de nivel {low} a {high}")
    card.buttons(zone_select(player))
    text, label = _rival_text(player, now)
    ready = player.data["gym_at"] <= now and not progress["champ"] and max(mon["lv"] for mon in player.team) >= player.goal - 2
    card.action(text, GameButton(owner, "gym", "", label, style=discord.ButtonStyle.primary if ready
                                 else discord.ButtonStyle.secondary))

    card.separator()
    if progress["gift"]:
        card.buttons(GameButton(owner, "gift", "", f"Recoger inicial de {region.name}", emoji=emoji("menu_regalo"),
                                style=discord.ButtonStyle.success))
    places = [GameButton(owner, "box", 0, "PC", emoji=emoji("menu_pc")),
              GameButton(owner, "bag", "", "Mochila", emoji=emoji("menu_mochila")),
              GameButton(owner, "shop", "general", "Tienda", emoji=emoji("menu_tienda")),
              GameButton(owner, "dex", player.region, "Pokédex", emoji=emoji("menu_pokedex"))]
    if progress["champ"] or len(player.data["regions"]) > 1:
        places.append(GameButton(owner, "travel", "", "Viajar", emoji=emoji("menu_viajar")))
    return card.buttons(*places)


# ---------- Combate ----------

def _fighter(mon: dict, source: dict, rival: bool) -> str:
    """Cómo está uno de los dos que combaten. Del rival, como online, solo se sabe el porcentaje de vida."""
    percent = 100 * mon["hp"] / mon["maxhp"]
    kinds = "".join(datos.type_emoji(t) for t in map(showdown.type_number, mon["types"]) if t)
    amount = f"{max(1, round(percent)) if mon['hp'] else 0}\u00a0%" if rival else f"{mon['hp']}/{mon['maxhp']}"
    lines = [f"{'🔴' if rival else '🔵'} **{datos.name(source)}**{datos.gender(source)} Nv {mon['level']} {kinds}",
             f"{pokemon_emojis.health_bar(percent)} **{amount}**"]
    details = [f"{emoji('estado_' + mon['status'])} {STATUS_LABELS[mon['status']]}"] if mon["status"] in STATUS_LABELS else []
    details += [f"{label} {mon['boosts'][key]:+d}" for key, label in BOOST_LABELS.items() if mon["boosts"].get(key)]
    return "\n".join(lines + (["-# " + tarjetas.ITEM_SEP.join(details)] if details else []))


def _active(side: List[dict]) -> dict:
    return next((mon for mon in side if mon["active"]), side[0])


def _balls(side: List[dict]) -> str:
    """Los que le quedan a cada uno."""
    return "".join(emoji("ball_viva" if mon["hp"] > 0 else "ball_debil") for mon in sorted(side, key=lambda mon: mon["slot"]))


def battle_log(battle: dict) -> str:
    lines, size = [], 0
    for line in reversed(battle["log"]):  # Si no cabe todo, lo último es lo que importa
        size += len(line) + 1
        if size > MAX_LOG:
            lines.append("-# …")
            break
        lines.append(line)
    return "\n".join(reversed(lines))


def _move_button(owner: int, stamp: int, slot: int, move: dict, foe_types: List[int]) -> GameButton:
    """Un ataque, con su multiplicador contra el rival si no es el normal."""
    known = MOVES.get(move["id"])
    if known is None:  # Forcejeo, recuperarse...
        return GameButton(owner, "move", f"{stamp}.{slot}", MOVE_LABELS.get(move["id"], move["move"]))
    label, style = known["n"], discord.ButtonStyle.secondary
    multiplier = datos.effectiveness(known["t"], foe_types) if known["p"] else 1
    if multiplier != 1:
        label += f" ×{ {0.5: '½', 0.25: '¼'}.get(multiplier, f'{multiplier:g}')}"
    if multiplier > 1:
        style = discord.ButtonStyle.success
    return GameButton(owner, "move", f"{stamp}.{slot}", label, style=style, disabled=bool(move.get("disabled")),
                      emoji=datos.type_emoji(known["t"]))


def battle_card(player: Player, menu: str = "", notice: Optional[str] = None) -> tarjetas.Card:
    """
    El combate en marcha: el rival arriba, el propio debajo, lo que ha pasado y qué hacer.
    `menu`: «switch» para elegir sustituto, «info» para ver los ataques, «catch» para lanzar una ball (a un salvaje) y
    «quit» para confirmar que se rinde o huye.
    """
    owner, battle = player.user_id, player.data["battle"]
    info, request, stamp = battle["info"], battle["request"] or {}, battle["seen"]
    mine, foes = battle["sides"]
    own, foe = _active(mine), _active(foes)
    own_mon, foe_mon = player.mons[info["ids"][own["slot"]]], info["foes"][foe["slot"]]

    card = new_card(type_colour(foe_mon["sp"]), notice)
    details = [f"Turno {battle['turn']}"] + ([f"Rival {_balls(foes)}"] if len(foes) > 1 else [])
    card.text(title(info["title"], player, *details))
    card.section(_fighter(foe, foe_mon, True), datos.sprite(foe_mon["sp"], foe_mon["sh"]))
    card.section(_fighter(own, own_mon, False), datos.sprite(own_mon["sp"], own_mon["sh"], back=True))
    card.separator()
    back = GameButton(owner, "battle", "", "Volver", emoji="↩️")
    wild, forced = info["kind"] == "wild", bool(request.get("forceSwitch"))
    leave = ("Huir", "🏃") if wild else ("Rendirse", "🏳️")
    active = (request.get("active") or [{}])[0]
    moves = active.get("moves", [])
    bench = [(position, mon) for position, mon in enumerate(mine, 1) if not mon["active"] and mon["hp"] > 0]

    if menu == "info":
        known = [m["id"] for m in moves if m["id"] in MOVES]
        card.text("\n".join(f"{move_line(m)}\n-# {MOVES[m]['d']}"
                            for m in known) or "No tienes ningún ataque que elegir.")
        return card.buttons(back)
    if battle["log"]:
        card.text(battle_log(battle)).separator()
    if menu == "quit":
        text = ("**¿Huyes?** El Pokémon se irá y no recuperas la exploración." if wild else "**¿Te rindes?** Cuenta como una derrota.")
        return card.text(text).buttons(GameButton(owner, "quit", stamp, leave[0], emoji=leave[1], style=discord.ButtonStyle.danger), back)
    if forced or menu == "switch":
        card.text("**¿Quién sale?**")
        card.buttons(*(GameButton(owner, "switch", f"{stamp}.{position}",
                                  f"{datos.name(player.mons[info['ids'][mon['slot']]])} {round(100 * mon['hp'] / mon['maxhp'])}\u00a0%",
                                  emoji=datos.mon_emoji(player.mons[info["ids"][mon["slot"]]]["sp"])) for position, mon in bench))
        return card.buttons(GameButton(owner, "quitmenu", "", leave[0], emoji=leave[1]) if forced else back)
    if menu == "catch":
        return _add_balls(card, player, foe_mon, foe).buttons(back)

    foe_types = [t for t in map(showdown.type_number, foe["types"]) if t]
    buttons = [_move_button(owner, stamp, slot, move, foe_types) for slot, move in enumerate(moves, 1)]
    for start in range(0, len(buttons), 2):  # De dos en dos, como en los juegos
        card.buttons(*buttons[start:start + 2])
    catch = [GameButton(owner, "catchmenu", "", "Capturar", emoji=partida.item_emoji("poke"), disabled=not partida.can_throw(battle),
                        style=discord.ButtonStyle.primary)] if wild else []
    return card.separator(visible=False).buttons(
        *catch, GameButton(owner, "switchmenu", "", "Cambiar", emoji="🔄", disabled=not bench or bool(active.get("trapped"))),
        GameButton(owner, "infomenu", "", "Ver ataques", emoji="🔍"),
        GameButton(owner, "quitmenu", "", leave[0], emoji=leave[1]))


def _add_balls(card: tarjetas.Card, player: Player, mon: dict, state: dict) -> tarjetas.Card:
    """Cómo es el salvaje y qué probabilidad hay ahora mismo con cada ball."""
    known = "ya lo tienes" if player.has_caught(mon["sp"]) else emoji("menu_pokedex") + " nuevo"
    card.text(f"**{datos.name(mon)}** · {known}\n{datos.nature_label(mon['na'])} · {datos.ABILITIES[mon['ab']]['n']}\n"
              f"IVs {progress_bar(sum(mon['iv']) / 186)} {round(sum(mon['iv']) / 1.86)}\u00a0%")
    balls = [key for key in partida.BALLS if player.count(key)]
    if not balls:
        return card.note("No te quedan balls. Se compran en la tienda.")
    card.note("Cuanta menos vida, más fácil; dormido, congelado o con otro estado, más todavía. Cada ball gasta tu turno, "
              "y si lo debilitas lo pierdes.")
    buttons = []
    for key in balls:
        percent = 100 * partida.catch_chance(player, mon, state, key)
        buttons.append(GameButton(player.user_id, "catch", f"{player.data['battle']['seen']}.{key}",
                                  f"{partida.ITEMS[key].name} ×{player.count(key)} · {round(percent) if percent >= 1 else '<1'}\u00a0%",
                                  emoji=partida.item_emoji(key)))
    return card.buttons(*buttons)


def result_card(player: Player, battle: dict, result: partida.Result, now: float) -> tarjetas.Card:
    """Fin del combate: lo último que pasó y lo ganado."""
    card = new_card(tarjetas.SUCCESS if result.won else tarjetas.DANGER)
    if battle.get("caught"):
        mon = battle["info"]["foes"][0]
        card.section(f"{title(f'🎉 ¡{datos.name(mon)} capturado!', player)}\n{datos.type_emojis(mon['sp'])} Nv {mon['lv']}"
                     f"{datos.gender(mon)}\n{datos.nature_label(mon['na'])} · {datos.ABILITIES[mon['ab']]['n']}\n"
                     f"IVs {progress_bar(sum(mon['iv']) / 186)} {round(sum(mon['iv']) / 1.86)}\u00a0%",
                     datos.artwork(mon["sp"], mon["sh"]))
    else:
        head = "🎉 ¡Victoria!" if result.won else "🏃 Has huido" if battle.get("fled") else "💀 Derrota"
        card.text(title(head, player, battle["info"]["title"]))
    if battle["log"]:
        card.text(battle_log(battle))
    lines = result.lines if result.won else result.lines + [f"{emoji('menu_campamento')} Tu equipo ya está recuperado."]
    card.separator().text("\n".join(lines))
    return add_exits(card, player, now, result.evolve)


def add_exits(card: tarjetas.Card, player: Player, now: float, evolve: Iterable[int] = ()) -> tarjetas.Card:
    """Qué hacer tras acabar algo: evolucionar, seguir explorando si se puede o volver."""
    card.buttons(*(GameButton(player.user_id, "mon", mon_id, f"Evolucionar a {SPECIES[player.mons[mon_id]['sp']]['n']}",
                              emoji=emoji("menu_evolucionar"), style=discord.ButtonStyle.success) for mon_id in list(evolve)[:5]))
    if player.explorations(now):
        card.buttons(zone_select(player))
    return card.buttons(home_button(player, primary=True))


# ---------- Ficha y builds ----------

def mon_card(player: Player, mon: dict, notice: Optional[str] = None) -> tarjetas.Card:
    """Ficha: lo que es y cómo va. Todo lo que se puede cambiar está en el menú «Preparar»."""
    owner, species, nature = player.user_id, SPECIES[mon["sp"]], datos.NATURES[mon["na"]]
    card = new_card(type_colour(mon["sp"]), notice)
    if player.level_cap <= mon["lv"] < datos.MAX_LEVEL:
        level = f"**Nivel {mon['lv']}** · 🔒 en el límite\n-# {player.cap_reason}"
    elif mon["lv"] < datos.MAX_LEVEL:
        base, top = datos.xp_for_level(mon["lv"]), datos.xp_for_level(mon["lv"] + 1)
        part = (mon["xp"] - base) / (top - base)
        level = f"**Nivel {mon['lv']}** {progress_bar(part)} {int(100 * part)}\u00a0%"
    else:
        level = f"**Nivel {mon['lv']}** · al máximo"
    card.section(f"{title(datos.name(mon) + datos.gender(mon), player)}\n"
                 f"{' · '.join(map(datos.type_label, species['t']))}\n{level}", datos.artwork(mon["sp"], mon["sh"]))
    hidden = " (oculta)" if mon["ab"] not in species["a"] else ""
    held = datos.ITEMS[mon["it"]]["n"] if mon["it"] else "ninguno"
    card.text(f"{emoji('menu_genetica')} Habilidad: **{datos.ABILITIES[mon['ab']]['n']}**{hidden}\n"
              f"{partida.item_emoji('menta')} Naturaleza: **{datos.nature_label(mon['na'])}**\n"
              f"{partida.item_emoji(mon['it']) if mon['it'] else emoji('menu_mochila')} Objeto: **{held}**")
    if mon["tr"]:
        what = (f"EVs de {STAT_NAMES[mon['tr']['value']]}" if mon["tr"]["kind"] == "ev"
                else f"naturaleza {datos.NATURES[mon['tr']['value']]['n']}")
        card.text(f"{emoji('menu_entrenar')} Entrenando {what}: vuelve <t:{mon['tr']['until']}:R>")

    rows = ["```", f"{'':10}{'Total':>5} {'IV':>5} {'EV':>4}"]
    for index, label in enumerate(STAT_NAMES):
        mark = " " if nature["up"] == nature["down"] else "+" if nature["up"] == index else "-" if nature["down"] == index else " "
        rows.append(f"{label:9}{mark}{datos.stat(mon, index):>5} {mon['iv'][index]:>5} {mon['ev'][index]:>4}")
    card.text("\n".join(rows + ["```"]))
    card.text("\n".join(move_line(m) for m in mon["mv"]))

    card.separator()
    ready = datos.evolutions(mon)
    if len(ready) == 1:
        card.buttons(GameButton(owner, "evolve", f"{mon['id']}.{ready[0]}", f"Evolucionar a {SPECIES[ready[0]]['n']}",
                                emoji=emoji("menu_evolucionar"), style=discord.ButtonStyle.success))
    elif ready:
        card.buttons(GameSelect(owner, "evolvepick", mon["id"], "🌟 Evolucionar a...",
                                [option(SPECIES[s]["n"], s, " · ".join(datos.TYPES[t - 1] for t in SPECIES[s]["t"]),
                                        emoji=datos.mon_emoji(s)) for s in ready]))
    card.buttons(GameSelect(owner, "prep", mon["id"], f"Preparar a {datos.name(mon)}", [
        option("Movimientos", "moves", f"Conoce {len(datos.known_moves(mon))} y lleva {len(mon['mv'])}", emoji="⚔️"),
        option("Enseñar una MT", "tm", f"Puede aprender {len(datos.teachable(mon))} más", emoji=emoji("menu_mt")),
        option("Objeto", "item", f"Lleva: {held}", emoji=emoji("menu_mochila")),
        option("Entrenar", "train", f"EVs {sum(mon['ev'])}/{datos.MAX_EV_TOTAL} y naturaleza", emoji=emoji("menu_entrenar")),
        option("Habilidad e IVs", "genes", "Y caramelos raros, para subir de nivel", emoji=emoji("menu_genetica"))]))
    if mon["id"] in player.data["team"]:
        row = [GameButton(owner, "first", mon["id"], "Poner primero", emoji="⭐", disabled=player.data["team"][0] == mon["id"]),
               GameButton(owner, "store", mon["id"], "Dejar en el PC", emoji=emoji("menu_pc"), disabled=len(player.team) == 1)]
    else:
        row = [GameButton(owner, "join", mon["id"], "Añadir al equipo", emoji="➕", style=discord.ButtonStyle.primary),
               GameButton(owner, "release", mon["id"], "Soltar", emoji="👋"),
               GameButton(owner, "box", 0, "Volver al PC", emoji="↩️")]
    return card.buttons(*row, home_button(player))


def move_summary(move_id: str, icon: bool = False) -> str:
    """Tipo, categoría, potencia y precisión. Con `icon`, la categoría lleva su emoji (solo vale en los textos)."""
    move = MOVES[move_id]
    own = emoji(CATEGORY_EMOJIS[move["c"]], "") if icon else ""
    parts = [datos.TYPES[move["t"] - 1], f"{own} {CATEGORIES[move['c']]}".strip()]
    if move["p"] > 1:
        parts.append(f"{move['p']} pot.")
    return " · ".join(parts + ([f"{move['a']}\u00a0%"] if move["a"] else []))


def move_line(move_id: str) -> str:
    return f"{datos.type_emoji(MOVES[move_id]['t'])} **{MOVES[move_id]['n']}** · {move_summary(move_id, icon=True)}"


def moves_card(player: Player, mon: dict, notice: Optional[str] = None) -> tarjetas.Card:
    known = datos.known_moves(mon)[:PAGE]
    card = new_card(type_colour(mon["sp"]), notice).text(title("⚔️ Movimientos", player, datos.name(mon)))
    card.text("\n".join(f"{move_line(m)}\n-# {MOVES[m]['d']}"
                        for m in mon["mv"]))
    card.separator().note("Marca los que llevará, hasta cuatro. Cambiarlos es gratis.")
    card.buttons(GameSelect(player.user_id, "movespick", mon["id"], "Elige hasta cuatro movimientos", [
        option(MOVES[m]["n"], m, f"{move_summary(m)} · {MOVES[m]['d']}", emoji=datos.type_emoji(MOVES[m]["t"]),
               default=m in mon["mv"]) for m in known], max_values=min(datos.MAX_MOVES, len(known))))
    return card.buttons(mon_button(player, mon))


def tm_card(player: Player, mon: dict, page: int) -> tarjetas.Card:
    options = [option(MOVES[m]["n"], m, f"{money(partida.tm_price(m))} · {move_summary(m)}",
                      emoji=datos.type_emoji(MOVES[m]["t"])) for m in datos.teachable(mon)]
    card = new_card(type_colour(mon["sp"])).text(title(emoji("menu_mt") + " Enseñar una MT", player, datos.name(mon))
                                                 + f"\n{wallet(player)}")
    if options:
        add_pages(card, player.user_id, options, page, pick=("tminfo", str(mon["id"])), turn=("tm", f"{mon['id']}."),
                  placeholder="Elige uno para ver qué hace")
    else:
        card.text("Ya sabe todo lo que puede aprender.")
    return card.buttons(mon_button(player, mon))


def tm_info_card(player: Player, mon: dict, move_id: str, notice: Optional[str] = None) -> tarjetas.Card:
    move = MOVES[move_id]
    card = new_card(discord.Colour(datos.TYPE_COLOURS[move["t"] - 1]), notice)
    card.text(title(f"{datos.type_emoji(move['t'])} {move['n']}", player, f"MT para {datos.name(mon)}"))
    card.text(f"**{move_summary(move_id, icon=True)}**\n{move['d']}\n{emoji('menu_dinero')} Tienes **{money(player.data['money'])}**")
    return card.buttons(GameButton(player.user_id, "teach", f"{mon['id']}.{move_id}", f"Enseñar por {money(partida.tm_price(move_id))}",
                                   emoji=emoji("menu_mt"), style=discord.ButtonStyle.primary),
                        GameButton(player.user_id, "tm", f"{mon['id']}.0", "Volver", emoji="↩️"))


def item_card(player: Player, mon: dict, page: int, notice: Optional[str] = None) -> tarjetas.Card:
    owned = sorted((key for key in player.data["bag"] if key in datos.ITEMS), key=lambda key: datos.ITEMS[key]["n"])
    held = datos.ITEMS[mon["it"]] if mon["it"] else None
    card = new_card(type_colour(mon["sp"]), notice).text(title(emoji("menu_mochila") + " Objeto", player, datos.name(mon)))
    card.text(f"{partida.item_emoji(mon['it'])} Lleva **{held['n']}**\n-# {held['d']}" if held else "No lleva nada.")
    if owned:
        add_pages(card, player.user_id, [option(f"{datos.ITEMS[key]['n']} ×{player.count(key)}", key, datos.ITEMS[key]["d"],
                                                emoji=partida.item_emoji(key)) for key in owned], page,
                  pick=("hold", str(mon["id"])), turn=("item", f"{mon['id']}."),
                  placeholder="Equipar otro objeto" if held else "Equipar un objeto")
    else:
        card.note("No tienes otros objetos para equipar. Se compran en la tienda o se encuentran explorando.")
    row = [GameButton(player.user_id, "unhold", mon["id"], "Quitar objeto", emoji="✋")] if held else []
    return card.buttons(mon_button(player, mon), *row, shop_button(player, "bayas"))


def train_card(player: Player, mon: dict, notice: Optional[str] = None) -> tarjetas.Card:
    owner, total = player.user_id, sum(mon["ev"])
    card = new_card(type_colour(mon["sp"]), notice).text(title(emoji("menu_entrenar") + " Entrenar", player, datos.name(mon)))
    if mon["tr"]:
        return card.text(f"Está entrenando: vuelve <t:{mon['tr']['until']}:R>.").buttons(mon_button(player, mon))
    card.note(f"Cada sesión dura {partida.TRAINING_TIME // partida.HOUR} horas, y mientras no puede combatir.")
    card.text(f"### EVs\n{progress_bar(total / datos.MAX_EV_TOTAL)} {total}/{datos.MAX_EV_TOTAL}\n"
              f"-# Una sesión suma {partida.EV_PER_SESSION} en una característica, con {datos.MAX_EV} como máximo en cada una.")
    if total < datos.MAX_EV_TOTAL:
        card.buttons(GameSelect(owner, "evpick", mon["id"], "Entrenar EVs de...", [
            option(STAT_NAMES[i], i, f"Ahora: {mon['ev'][i]}") for i in range(6) if mon["ev"][i] < datos.MAX_EV]))
    card.text(f"### Naturaleza\n{datos.nature_label(mon['na'])}\n"
              f"-# Cambiarla gasta una {partida.item_emoji('menta')} Menta. Tienes {player.count('menta')}.")
    if player.count("menta"):
        card.buttons(GameSelect(owner, "naturepick", mon["id"], "Cambiar la naturaleza a...", [
            option(datos.nature_label(key), key) for key in sorted(datos.NATURES, key=lambda k: datos.NATURES[k]["n"])
            if key != mon["na"]]))
    row = [GameButton(owner, "evreset", mon["id"], "Borrar EVs", emoji="♻️", style=discord.ButtonStyle.danger)] if total else []
    return card.buttons(mon_button(player, mon), *row)


def genes_card(player: Player, mon: dict, notice: Optional[str] = None) -> tarjetas.Card:
    owner, species = player.user_id, SPECIES[mon["sp"]]
    have = {key: f"{partida.item_emoji(key)} {partida.ITEMS[key].name} ({player.count(key)})" for key in
            ("capsula", "parche", "chapa", "caramelo")}
    card = new_card(type_colour(mon["sp"]), notice).text(title(emoji("menu_genetica") + " Habilidad e IVs", player, datos.name(mon)))
    abilities = list(dict.fromkeys(key for key in species["a"] + [species["ao"]] if key))
    others = [key for key in abilities if key != mon["ab"]]
    card.text("### Habilidad\n" + "\n".join(
        f"{'✅' if key == mon['ab'] else '▫️'} **{datos.ABILITIES[key]['n']}**{' (oculta)' if key not in species['a'] else ''}\n"
        f"-# {datos.ABILITIES[key]['d'] or 'Sin descripción'}" for key in abilities))
    if others:
        card.note(f"Entre las normales: {have['capsula']}. De o a la oculta: {have['parche']}.")
        card.buttons(GameSelect(owner, "abilitypick", mon["id"], "Cambiar de habilidad a...", [
            option(datos.ABILITIES[key]["n"], key, datos.ABILITIES[key]["d"]) for key in others]))
    total = sum(mon["iv"])
    card.text(f"### IVs\n{progress_bar(total / 186)} {round(total / 1.86)}\u00a0%\n-# Dejar una característica en 31, el máximo: {have['chapa']}.")
    worse = [i for i in range(6) if mon["iv"][i] < 31]
    if worse:
        card.buttons(GameSelect(owner, "ivpick", mon["id"], "Subir a 31 el IV de...", [
            option(STAT_NAMES[i], i, f"Ahora: {mon['iv'][i]}") for i in worse]))
    return card.buttons(mon_button(player, mon), GameButton(
        owner, "candy", mon["id"], f"Dar Caramelo Raro ({player.count('caramelo')})", emoji=partida.item_emoji("caramelo"),
        disabled=not player.count("caramelo") or mon["lv"] >= min(player.level_cap, datos.MAX_LEVEL)))


# ---------- PC, tienda, mochila, Pokédex y viajes ----------

def box_card(player: Player, page: int, notice: Optional[str] = None) -> tarjetas.Card:
    box = player.box
    page = min(max(0, page), max(0, (len(box) - 1) // BOX_PAGE))
    card = new_card(tarjetas.QUEUE, notice).text(title(emoji("menu_pc") + " PC", player, f"{len(box)} Pokémon"))
    if box:
        card.text("\n".join(map(mon_line, box[page * BOX_PAGE:(page + 1) * BOX_PAGE])))
        add_pages(card, player.user_id, [mon_option(mon) for mon in box], page, pick=("mon", "pc"), turn=("box", ""),
                  placeholder="Ver o preparar un Pokémon", size=BOX_PAGE)
    else:
        card.text("Está vacío. Aquí van los que captures con el equipo completo.")
    return card.buttons(home_button(player))


def swap_card(player: Player, mon: dict) -> tarjetas.Card:
    card = new_card(type_colour(mon["sp"])).text(title(f"➕ {datos.name(mon)} al equipo", player))
    card.text("El equipo está completo. ¿Quién se va al PC?")
    card.buttons(GameSelect(player.user_id, "swap", mon["id"], "Mandar al PC a...", [mon_option(other) for other in player.team]))
    return card.buttons(mon_button(player, mon))


def release_card(player: Player, mon: dict) -> tarjetas.Card:
    card = new_card(tarjetas.DANGER).section(
        f"{title(f'👋 ¿Soltar a {datos.name(mon)}?', player)}\nNivel {mon['lv']}. **No se puede deshacer.**",
        datos.artwork(mon["sp"], mon["sh"]))
    return card.buttons(GameButton(player.user_id, "releaseok", mon["id"], "Soltar", emoji="👋", style=discord.ButtonStyle.danger),
                        mon_button(player, mon))


SHOP_GROUPS = {"general": "Balls y mejoras"} | {key: label for key, (_, label, _, _) in partida.HELD_GROUPS.items()}
GROUP_ITEMS = {"bayas": "oranberry", "tipos": "charcoal", "utiles": "focusband", "elite": "lifeorb"}  # El que lo ilustra


def shop_card(player: Player, group: str, page: int = 0, notice: Optional[str] = None) -> tarjetas.Card:
    owner, options = player.user_id, []
    card = new_card(tarjetas.RANKING, notice)
    card.text(f"{title(emoji('menu_tienda') + ' Tienda', player)}\n"
              f"{wallet(player)}{tarjetas.FIELD_SEP}{medal_icon(player)} **{player.badges}**")
    sections = []
    for key, label in SHOP_GROUPS.items():
        if key == "general":
            details = "Para capturar y para mejorar a tus Pokémon"
        else:
            _, _, price, badges = partida.HELD_GROUPS[key]
            details = f"{money(price)} cada uno" if player.badges >= badges else f"🔒 Con {badges} medallas"
        icon = partida.item_emoji(GROUP_ITEMS[key]) if key in GROUP_ITEMS else emoji("menu_tienda")
        sections.append(option(label, key, details, emoji=icon, default=key == group))
    card.buttons(GameSelect(owner, "shop", "", "Sección", sections))
    if group == "general":
        locked = []
        for key, item in partida.ITEMS.items():
            if item.price is None:
                continue
            if player.badges < item.badges:
                locked.append(f"{partida.item_emoji(key)} {item.name} ({medal_icon(player)} {item.badges})")
                continue
            for amount in (1, 5) if item.ball else (1,):
                options.append(option(f"{item.name}{f' ×{amount}' if amount > 1 else ''}", f"{key}.{amount}",
                                      f"{money(item.price * amount)} · {item.description}", emoji=partida.item_emoji(key)))
        if locked:
            card.note("🔒 Con más medallas: " + ", ".join(locked))
    else:
        _, _, price, badges = partida.HELD_GROUPS[group]
        if player.badges < badges:
            card.text(f"🔒 Se abre con **{badges}** medallas.")
        else:
            card.note("Se equipan desde la ficha de un Pokémon y no se gastan.")
            options = [option(datos.ITEMS[key]["n"], f"{key}.1", datos.ITEMS[key]["d"], emoji=partida.item_emoji(key))
                       for key in partida.held_items(group)]
    if options:
        add_pages(card, owner, options, page, pick=("buy", f"{group}.{page}"), turn=("shop", f"{group}."), placeholder="Comprar...")
    return card.buttons(GameButton(owner, "bag", "", "Mochila", emoji=emoji("menu_mochila")), home_button(player))


def bag_card(player: Player) -> tarjetas.Card:
    bag = player.data["bag"]
    card = new_card(tarjetas.QUEUE).text(f"{title(emoji('menu_mochila') + ' Mochila', player)}\n{wallet(player)}")
    general = [f"{partida.item_emoji(key)} **{item.name}** ×{bag[key]}\n-# {item.description}"
               for key, item in partida.ITEMS.items() if key in bag]
    held = [f"{datos.ITEMS[key]['n']} ×{bag[key]}" for key in sorted(bag, key=lambda k: partida.item_label(k)[1]) if key in datos.ITEMS]
    card.text("\n".join(general) or "No llevas nada.")
    if held:
        card.separator().text("### Para equipar\n" + tarjetas.ITEM_SEP.join(held))
    return card.buttons(shop_button(player, "general"), home_button(player))


def dex_card(player: Player, generation: int) -> tarjetas.Card:
    dex = player.data["dex"]
    species = [key for key, value in SPECIES.items() if value["g"] == generation]
    caught, seen = [s for s in species if dex.get(str(s)) == 2], [s for s in species if dex.get(str(s)) == 1]
    total = sum(1 for value in dex.values() if value == 2)
    card = new_card(tarjetas.DANGER).text(title(emoji("menu_pokedex") + " Pokédex", player, f"{total} de {len(SPECIES)} en total"))
    card.text(f"### {REGIONS[generation].name}\n{progress_bar(len(caught) / len(species))} **{len(caught)}**/{len(species)}")
    if caught:
        card.text("**Capturados**\n-# " + ", ".join(SPECIES[s]["n"] for s in caught))
    if seen:
        card.text("**Solo vistos**\n-# " + ", ".join(SPECIES[s]["n"] for s in seen))
    card.buttons(GameSelect(player.user_id, "dexpick", "", "Otra región", [
        option(region.name, key, default=key == generation) for key, region in REGIONS.items()]))
    return card.buttons(home_button(player))


def travel_card(player: Player) -> tarjetas.Card:
    regions = player.data["regions"]
    card = new_card(tarjetas.INFO).text(title(emoji("menu_viajar") + " Viajar", player, f"Ahora en {REGIONS[player.region].name}"))
    card.text("Tu equipo, tu PC y tu mochila van contigo. En una región nueva los rivales empiezan a tu nivel y el "
              "profesor te da su inicial.")
    options = []
    for key, region in REGIONS.items():
        entry = regions.get(str(key))
        if key == player.region or (entry is None and not player.progress["champ"]):
            continue
        options.append(option(region.name, key, "Nueva" if entry is None else f"{entry['med']}/{GYMS} medallas"
                                                                              + (" · Liga ganada" if entry["champ"] else "")))
    if options:
        card.buttons(GameSelect(player.user_id, "go", "", "¿A dónde?", options))
    return card.buttons(home_button(player))


# ==========================================
# COG
# ==========================================

class PokemonCog(commands.Cog):
    """/pokemon y /setup-pokemon."""

    # Lo que se puede hacer con un combate o una captura a medias; cualquier otra cosa vuelve a enseñarlos
    BATTLE_ACTIONS = frozenset(("battle", "move", "switch", "switchmenu", "infomenu", "catchmenu", "catch", "quitmenu", "quit"))
    SIMULATED = frozenset(("explore", "gym", "move", "switch", "catch"))  # Pueden tardar: primero se avisa a Discord

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.rng = random.Random()
        self.simulator = showdown.Simulator()
        self.channels: Dict[int, int] = {}  # Servidor -> canal del juego
        self.enabled = False
        self._locks: Dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._emojis: Optional[asyncio.Task] = None

    async def cog_load(self):
        partida.init_db()
        self.channels = partida.load_channels()
        self.enabled = datos.load()
        self.bot.add_dynamic_items(GameButton, GameSelect)
        problem = showdown.missing()
        if problem:
            logger.warning(f"🐾 /pokemon no podrá hacer combates: {problem}")

        # Aparte: la primera vez hay que subirlos todos, y el bot no tiene que esperar
        self._emojis = asyncio.create_task(pokemon_emojis.sync(self.bot))

    async def cog_unload(self):
        if self._emojis is not None:
            self._emojis.cancel()
        await self.simulator.close()

    # ---------- Combates ----------

    async def _advance(self, battle: dict, choice: Optional[str] = None):
        """Avanza el combate y apunta quiénes han luchado (se llevan más experiencia)."""
        await showdown.advance(self.simulator, battle, choice)
        info = battle["info"]
        for mon in battle["sides"][0]:
            if mon["active"] and info["ids"][mon["slot"]] not in info["used"]:
                info["used"].append(info["ids"][mon["slot"]])

    async def _start_battle(self, player: Player, encounter: partida.Encounter, now: float):
        battle = showdown.new_battle(encounter.team, encounter.foes, clever=encounter.clever)
        battle["info"] = dict(encounter.info, used=[])
        player.data["battle"] = battle
        await self._advance(battle)
        return self._battle_or_result(player, now)

    def _battle_or_result(self, player: Player, now: float, menu: str = ""):
        battle = player.data["battle"]
        if not battle["ended"]:
            return battle_card(player, menu)
        result = partida.finish_battle(player, self.rng)
        return result_card(player, battle, result, now), result.news

    # ---------- Acciones: cada una devuelve la tarjeta siguiente, o (tarjeta, anuncios) ----------

    async def handle(self, player: Player, action: str, arg: str, values: List[str], now: float):
        if player.data["battle"] and action not in self.BATTLE_ACTIONS:
            return battle_card(player)
        if action in self.BATTLE_ACTIONS:
            return await self._handle_battle(player, action, arg, now)
        first, _, second = arg.partition(".")
        if action in ("explore", "gym"):
            try:
                encounter = (partida.explore(player, values[0] if values else arg, now, self.rng) if action == "explore"
                             else partida.challenge(player, now))
            except GameError as e:
                return hub_card(player, now, f"⚠️ {e}")
            return await self._start_battle(player, encounter, now)
        if action in ("box", "dex", "dexpick", "shop", "buy", "bag", "travel", "go", "gift", "giftpick"):
            return self._handle_place(player, action, first, second, values, now)
        if action != "hub" and action != "nada" and (first.isdigit() or values):
            return self._handle_mon(player, action, first, second, values, now)
        return hub_card(player, now)

    async def _handle_battle(self, player: Player, action: str, arg: str, now: float):
        battle = player.data["battle"]
        if battle is None:
            return hub_card(player, now)
        if action in ("switchmenu", "infomenu", "catchmenu", "quitmenu"):
            return battle_card(player, action[:-4])
        stamp, _, slot = arg.partition(".")
        if action == "battle" or stamp != str(battle["seen"]):  # Botón de un turno que ya pasó
            return battle_card(player)
        if action == "quit":
            battle.update(winner=1, log=[], fled=battle["info"]["kind"] == "wild")
            result = partida.finish_battle(player, self.rng)
            return result_card(player, battle, result, now), result.news
        if action == "catch":
            try:
                caught, text = partida.throw_ball(player, slot, self.rng)
            except GameError as e:
                return battle_card(player, notice=f"⚠️ {e}")
            if caught:
                battle["log"] = [text]
                return self._battle_or_result(player, now)
            await self._advance(battle, "pass")
            battle["log"].insert(0, text)
            return self._battle_or_result(player, now, "catch")  # Por si quiere lanzar otra
        try:
            await self._advance(battle, f"{action} {int(slot)}")
        except showdown.InvalidChoice:
            return battle_card(player, notice="⚠️ Ahora mismo no puedes hacer eso.")
        return self._battle_or_result(player, now)

    def _handle_place(self, player: Player, action: str, first: str, second: str, values: List[str], now: float):
        if action == "box":
            return box_card(player, int(first) if first.isdigit() else 0)
        if action in ("dex", "dexpick"):
            return dex_card(player, int(values[0] if values else first))
        if action == "bag":
            return bag_card(player)
        if action == "shop":
            return shop_card(player, values[0] if values else first, int(second) if second.isdigit() else 0)
        if action == "buy":
            item_id, _, amount = values[0].partition(".")
            icon, label = partida.item_label(item_id)
            try:
                partida.buy(player, item_id, int(amount))
            except GameError as e:
                return shop_card(player, first, int(second or 0), f"⚠️ {e}")
            return shop_card(player, first, int(second or 0), f"✅ Comprado: {icon} **{label}**" + (f" ×{amount}" if amount != "1" else ""))
        if action == "travel":
            return travel_card(player)
        if action == "go":
            partida.travel(player, int(values[0]))
            return hub_card(player, now, notice=f"{emoji('menu_viajar')} ¡Bienvenido a **{REGIONS[player.region].name}**!")
        if action == "gift":
            return starters_card(player.user_id, player.region, "giftpick")
        mon = partida.claim_gift(player, int(second), self.rng)
        where = "tu equipo" if mon["id"] in player.data["team"] else "tu PC"
        return hub_card(player, now, notice=f"{emoji('menu_regalo')} **{datos.name(mon)}** (nivel {mon['lv']}) ya está en {where}.")

    def _handle_mon(self, player: Player, action: str, first: str, second: str, values: List[str], now: float):
        if action == "mon":
            return mon_card(player, player.get(int(values[0] if values else first)))
        mon = player.get(int(first))
        if action == "prep":  # El menú de la ficha: lleva a la pantalla elegida
            action, values = values[0], []
        try:
            return self._change_mon(player, mon, action, second, values, now)
        except GameError as e:  # El aviso, en la misma pantalla en la que se estaba
            notice = f"⚠️ {e}"
            if action == "teach" and second in MOVES:
                return tm_info_card(player, mon, second, notice)
            if action == "movespick":
                return moves_card(player, mon, notice)
            screen = {"evpick": train_card, "naturepick": train_card, "evreset": train_card, "abilitypick": genes_card,
                      "ivpick": genes_card, "candy": genes_card}.get(action, mon_card)
            return screen(player, mon, notice)

    def _change_mon(self, player: Player, mon: dict, action: str, second: str, values: List[str], now: float):
        notice = None
        if action == "first":
            partida.make_first(player, mon["id"])
            notice = f"⭐ **{datos.name(mon)}** saldrá primero a combatir."
        elif action == "store":
            partida.store(player, mon["id"])
            notice = f"{emoji('menu_pc')} **{datos.name(mon)}** está en el PC."
        elif action == "join":
            if len(player.team) >= MAX_TEAM:
                return swap_card(player, mon)
            partida.join_team(player, mon["id"])
            notice = f"➕ **{datos.name(mon)}** está en tu equipo."
        elif action == "swap":
            partida.join_team(player, mon["id"], int(values[0]))
            notice = f"➕ **{datos.name(mon)}** está en tu equipo."
        elif action == "release":
            return release_card(player, mon)
        elif action == "releaseok":
            partida.release(player, mon["id"])
            return box_card(player, 0, f"👋 Adiós, **{datos.name(mon)}**.")
        elif action in ("evolve", "evolvepick"):
            notice = partida.evolve(player, mon, int(values[0] if values else second))
        elif action == "moves":
            return moves_card(player, mon)
        elif action == "movespick":
            partida.set_moves(mon, values)
            notice = "⚔️ Movimientos cambiados."
        elif action == "tm":
            return tm_card(player, mon, int(second) if second.isdigit() else 0)
        elif action == "tminfo":
            return tm_info_card(player, mon, values[0])
        elif action == "teach":
            equipped = partida.teach(player, mon, second)
            notice = f"{emoji('menu_mt')} **{datos.name(mon)}** ha aprendido **{MOVES[second]['n']}**."
            if not equipped:
                return moves_card(player, mon, notice + " Márcalo para que lo lleve.")
        elif action == "item":
            return item_card(player, mon, int(second) if second.isdigit() else 0)
        elif action in ("hold", "unhold"):
            partida.hold(player, mon, values[0] if values else None)
            notice = (f"{partida.item_emoji(mon['it'])} Ahora lleva **{datos.ITEMS[mon['it']]['n']}**." if mon["it"]
                      else emoji("menu_mochila") + " Ya no lleva nada.")
        elif action == "train":
            return train_card(player, mon)
        elif action == "evpick":
            partida.train_ev(player, mon, int(values[0]), now)
        elif action == "naturepick":
            partida.train_nature(player, mon, values[0], now)
        elif action == "evreset":
            partida.reset_ev(mon)
            notice = "♻️ EVs a cero: puedes repartirlos otra vez."
        elif action == "genes":
            return genes_card(player, mon)
        elif action == "abilitypick":
            partida.set_ability(player, mon, values[0])
            return genes_card(player, mon, f"{emoji('menu_genetica')} Su habilidad es ahora **{datos.ABILITIES[mon['ab']]['n']}**.")
        elif action == "ivpick":
            partida.max_iv(player, mon, int(values[0]))
            return genes_card(player, mon, f"{partida.item_emoji('chapa')} IV de **{STAT_NAMES[int(values[0])]}** a 31.")
        elif action == "candy":
            return genes_card(player, mon, "\n".join(partida.eat_candy(player, mon).lines))
        return mon_card(player, mon, notice)

    # ---------- Discord ----------

    async def act(self, interaction: discord.Interaction, owner: int, action: str, arg: str, values: List[str]):
        """Atiende un botón o un menú del mensaje de alguien."""
        if interaction.user.id != owner:
            return await interaction.response.send_message(
                f"🐾 Esta es la partida de <@{owner}>. Empieza la tuya con {tarjetas.cmd('pokemon')}.",
                ephemeral=True, allowed_mentions=NO_MENTIONS)
        async with self._locks[owner]:
            now, news = time.time(), []
            player = await asyncio.to_thread(partida.load_player, owner)
            if player is None:
                if action == "start":
                    card = starters_card(owner, int(values[0]), "starter")
                elif action == "starter":
                    generation, _, species_id = arg.partition(".")
                    player = partida.new_player(owner, int(generation), int(species_id), self.rng)
                    self._remember(player, interaction.message)
                    card = hub_card(player, now, notice=f"🎉 ¡**{datos.name(player.team[0])}** y tú empezáis la aventura en "
                                                        f"**{REGIONS[player.region].name}**!")
                else:
                    card = welcome_card(owner)
            else:
                if action in self.SIMULATED:
                    await interaction.response.defer()
                try:
                    result = await self.handle(player, action, arg, values, now)
                except (GameError, showdown.SimulatorError) as e:  # No se guarda nada: todo sigue como estaba
                    if isinstance(e, showdown.SimulatorError):
                        logger.error(f"🐾 Combate de Pokémon: {e}")
                        text = "⚠️ El simulador de combates no funciona ahora mismo. No has perdido nada: prueba más tarde."
                    else:
                        text = f"⚠️ {e}"
                    send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
                    return await send(text, ephemeral=True)
                card, news = result if isinstance(result, tuple) else (result, [])
            if player is not None:
                await asyncio.to_thread(partida.save_player, player)
            if interaction.response.is_done():
                await interaction.edit_original_response(view=card, allowed_mentions=NO_MENTIONS)
            else:
                await tarjetas.update(interaction, card)
        for text in news:
            await self._announce(interaction, text.format(f"<@{owner}>"))

    @staticmethod
    def _remember(player: Player, message: Optional[discord.Message]):
        player.data["msg"] = [message.channel.id, message.id] if message is not None else None

    async def _announce(self, interaction: discord.Interaction, text: str):
        """Un logro, en un mensaje aparte que se queda en el canal."""
        try:
            await interaction.channel.send(text, allowed_mentions=NO_MENTIONS)
        except (discord.HTTPException, AttributeError) as e:
            logger.warning(f"🐾 No pude anunciar un logro de Pokémon: {e}")

    async def _delete_message(self, reference: Optional[List[int]]):
        """Borra el mensaje anterior de alguien: solo tiene uno a la vez."""
        channel = self.bot.get_channel(reference[0]) if reference else None
        if channel is None:
            return
        try:
            await channel.get_partial_message(reference[1]).delete()
        except discord.HTTPException:
            pass  # Ya no estaba

    @app_commands.command(name="pokemon", description="Tu aventura Pokémon: explora, captura, monta tu equipo y gana la Liga")
    @app_commands.guild_only()
    async def pokemon(self, interaction: discord.Interaction):
        if not self.enabled:
            return await interaction.response.send_message(
                "⚠️ El juego de Pokémon no está disponible: falta el archivo datos/pokemon.json.", ephemeral=True)
        channel_id = self.channels.get(interaction.guild_id)
        if channel_id and interaction.channel_id != channel_id and interaction.guild.get_channel(channel_id):
            return await interaction.response.send_message(f"🐾 Aquí no: se juega en <#{channel_id}>.", ephemeral=True)
        user_id = interaction.user.id
        async with self._locks[user_id]:
            now = time.time()
            player = await asyncio.to_thread(partida.load_player, user_id)
            if player is None:
                card = welcome_card(user_id)
            elif player.data["battle"]:
                card = battle_card(player)
            else:
                card = hub_card(player, now)
            await interaction.response.send_message(view=card, allowed_mentions=NO_MENTIONS)
            if player is not None:
                previous = player.data["msg"]
                message = await interaction.original_response()
                player.data["msg"] = [interaction.channel_id, message.id]
                await asyncio.to_thread(partida.save_player, player)
                await self._delete_message(previous)

    @app_commands.command(name="setup-pokemon", description="Canal donde se juega a Pokémon (solo admins)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(canal="Canal del juego (vacío = ver la configuración)",
                           quitar="Quita el canal: se podrá jugar en cualquiera")
    async def setup_pokemon(self, interaction: discord.Interaction, canal: Optional[discord.TextChannel] = None,
                            quitar: bool = False):
        guild_id = interaction.guild_id
        if quitar:
            await asyncio.to_thread(partida.save_channel, guild_id, None)
            self.channels.pop(guild_id, None)
            return await interaction.response.send_message("✅ Ahora se puede jugar a Pokémon en cualquier canal.", ephemeral=True)
        if canal is None:
            current = self.channels.get(guild_id)
            status = f"Se juega en <#{current}>." if current else "Se puede jugar en cualquier canal."
            card = tarjetas.Card(tarjetas.INFO).text(f"### 🐾 Pokémon\n{status}")
            problem = showdown.missing()
            if problem:
                card.text(f"⚠️ No se puede combatir: {problem}.")
            card.note("Cámbialo con /setup-pokemon canal:#canal · quitar:True para permitir todos.")
            return await interaction.response.send_message(view=card, ephemeral=True)
        perms = canal.permissions_for(interaction.guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            return await interaction.response.send_message(
                f"⚠️ No puedo escribir bien en {canal.mention}: necesito **Ver canal**, **Enviar mensajes** e **Insertar "
                "enlaces** ahí. Dame esos permisos y repite `/setup-pokemon`.", ephemeral=True)
        await asyncio.to_thread(partida.save_channel, guild_id, canal.id)
        self.channels[guild_id] = canal.id
        await interaction.response.send_message(
            f"✅ A Pokémon se juega en {canal.mention}, con {tarjetas.cmd('pokemon')}.", ephemeral=True)
