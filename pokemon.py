"""
Juego de Pokémon: /pokemon, una aventura RPG por el chat.

- Cada persona tiene un solo mensaje, que se va actualizando. Lo ve todo el mundo, pero solo lo maneja su dueño.
- Las reglas están en pokemon_partida.py, el mundo en pokemon_datos.py y los combates los resuelve el simulador de
  Pokémon Showdown (pokemon_showdown.py). Aquí solo se dibujan las tarjetas y se atienden los botones.
- Los botones son persistentes: llevan en su custom_id de quién son, qué hacen y con qué. Los de un combate llevan
  también en qué momento se dibujaron, para que pulsar dos veces no gaste dos turnos.

Con /setup-pokemon se elige el canal del juego; sin él, se puede jugar en cualquiera.
"""

import asyncio
import logging
import random
import re
import time
from collections import defaultdict
from typing import Dict, List, Optional, Tuple, Union

import discord
from discord import app_commands, ui
from discord.ext import commands
from discord.utils import escape_markdown

import pokemon_datos as datos
import pokemon_partida as partida
import pokemon_showdown as showdown
import tarjetas
from pokemon_datos import GYMS, MAX_TEAM, MOVES, REGIONS, SPECIES, STAT_NAMES, ZONES
from pokemon_partida import GameError, Player
from tarjetas import NO_MENTIONS

logger = logging.getLogger(__name__)

PAGE = 25       # Opciones de un menú de Discord
MAX_LOG = 2200  # Caracteres de lo que ha pasado en el turno
STAT_BAR = 10
CATEGORIES = {1: "Estado", 2: "Físico", 3: "Especial"}
MOVE_LABELS = {"struggle": "Forcejeo", "recharge": "Recuperarse"}
STATUS_LABELS = {"par": "⚡ Paralizado", "slp": "💤 Dormido", "frz": "🧊 Congelado", "brn": "🔥 Quemado",
                 "psn": "☠️ Envenenado", "tox": "☠️ Muy envenenado", "fnt": "💀 Debilitado"}
BOOST_LABELS = {"atk": "Atq", "def": "Def", "spa": "AtE", "spd": "DfE", "spe": "Vel", "accuracy": "Pre", "evasion": "Eva"}


def money(amount: int) -> str:
    return f"{amount:,} ₽".replace(",", ".")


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
        super().__init__(ui.Button(label=cut(label, 80) if label else None, emoji=emoji, style=style, disabled=disabled,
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
              pick: Tuple[str, str], turn: Tuple[str, str], placeholder: str) -> tarjetas.Card:
    """Un menú con una página de opciones y, si hay más, las flechas. `pick` y `turn`: (acción, prefijo del dato)."""
    pages = max(1, -(-len(options) // PAGE))
    page = min(max(0, page), pages - 1)
    card.buttons(GameSelect(owner, pick[0], pick[1], placeholder, options[page * PAGE:(page + 1) * PAGE]))
    if pages > 1:
        card.buttons(GameButton(owner, turn[0], f"{turn[1]}{page - 1 if page else 'x'}", emoji="◀️", disabled=page == 0),
                     GameButton(owner, "nada", "", f"{page + 1} / {pages}", disabled=True),
                     GameButton(owner, turn[0], f"{turn[1]}{page + 1}", emoji="▶️", disabled=page == pages - 1))
    return card


# ==========================================
# TARJETAS
# ==========================================

def new_card(colour: discord.Colour, notice: Optional[str] = None) -> tarjetas.Card:
    card = tarjetas.Card(colour)
    if notice:
        card.text(notice).separator()
    return card


def home_button(player: Player) -> GameButton:
    return GameButton(player.user_id, "hub", "", "Campamento", emoji="🏕️")


def mon_button(player: Player, mon: dict, label: str = "Volver") -> GameButton:
    return GameButton(player.user_id, "mon", mon["id"], label, emoji="↩️")


def mon_line(mon: dict) -> str:
    """Un Pokémon en una línea, para las listas."""
    parts = [f"`Nv {mon['lv']:>3}` {datos.type_emojis(mon['sp'])} **{datos.name(mon)}**"]
    if mon["it"]:
        parts.append(datos.ITEMS[mon["it"]]["n"])
    if mon["tr"]:
        parts.append(f"🏋️ hasta <t:{mon['tr']['until']}:t>")
    elif datos.evolutions(mon):
        parts.append("🌟 puede evolucionar")
    return tarjetas.ITEM_SEP.join(parts)


def mon_option(mon: dict) -> discord.SelectOption:
    details = f"{datos.NATURES[mon['na']]['n']} · {datos.ABILITIES[mon['ab']]['n']} · genes {round(sum(mon['iv']) / 1.86)} %"
    return option(f"{datos.name(mon)} · Nv {mon['lv']}", mon["id"], details,
                  emoji=datos.TYPE_EMOJIS[SPECIES[mon["sp"]]["t"][0] - 1])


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
                     f"-# Habilidad: {datos.ABILITIES[species['a'][0]]['n']}", datos.artwork(species_id), species["n"])
    card.buttons(*(GameButton(user_id, action, f"{generation}.{species_id}", SPECIES[species_id]["n"],
                              emoji=datos.TYPE_EMOJIS[SPECIES[species_id]["t"][0] - 1],
                              style=discord.ButtonStyle.primary) for species_id in region.starters))
    if action == "starter":
        card.buttons(GameButton(user_id, "welcome", "", "Otra región", emoji="↩️"))
    return card


def _next_rival(player: Player) -> Tuple[str, str]:
    """(texto, etiqueta del botón) del siguiente rival importante."""
    region, progress = REGIONS[player.region], player.progress
    if progress["med"] < GYMS:
        leader = region.leaders[progress["med"]]
        return (f"🏛️ Siguiente líder: **{leader.name}** ({datos.type_label(leader.type)}), nivel **{player.goal}**",
                f"Retar a {leader.name}")
    if not progress["champ"]:
        return f"👑 Te espera **{region.champion}** en la Liga, nivel **{player.goal}**", "Ir a la Liga"
    return f"👑 Has ganado la Liga de **{region.name}**. Ya puedes viajar a otra región.", "Repetir la Liga"


def hub_card(player: Player, now: float, name: str = "", notice: Optional[str] = None) -> tarjetas.Card:
    """Campamento: cómo va todo y a dónde ir."""
    owner, region, progress = player.user_id, REGIONS[player.region], player.progress
    lead = player.team[0]
    card = new_card(tarjetas.INFO, notice)
    medals = "🏅" * progress["med"] + "▫️" * (GYMS - progress["med"]) + (" 👑" if progress["champ"] else "")
    card.section(f"## 🏕️ <@{owner}>\n📍 **{region.name}**{tarjetas.FIELD_SEP}💰 {money(player.data['money'])}\n{medals}",
                 datos.artwork(lead["sp"], lead["sh"]), SPECIES[lead["sp"]]["n"])
    card.text("\n".join(map(mon_line, player.team)))
    card.separator()
    rival, challenge_label = _next_rival(player)
    available = player.explorations(now)
    waits = [f"🧭 Exploraciones: **{available}/{partida.EXPLORE_MAX}**"
             + (f" · otra <t:{player.next_exploration(now)}:R>" if available < partida.EXPLORE_MAX else "")]
    gym_ready = player.data["gym_at"] <= now
    if not gym_ready:
        waits.append(f"⏳ Podrás retar a un líder <t:{int(player.data['gym_at'])}:R>")
    card.text("\n".join([rival] + waits))

    low, high = datos.wild_levels(progress["rank"], progress["med"])
    card.note(f"Explora una zona (salvajes de nivel {low} a {high}):")
    card.buttons(*(GameButton(owner, "explore", key, zone.name, emoji=zone.emoji, style=discord.ButtonStyle.success)
                   for key, zone in ZONES.items()))
    card.buttons(GameSelect(owner, "mon", "", "Ver un Pokémon del equipo", [mon_option(mon) for mon in player.team]))
    card.buttons(GameButton(owner, "gym", "", challenge_label, emoji="👑" if progress["med"] >= GYMS else "🏛️",
                            style=discord.ButtonStyle.danger),
                 GameButton(owner, "box", 0, f"PC ({len(player.box)})", emoji="📦"),
                 GameButton(owner, "shop", "general", "Tienda", emoji="🛒"),
                 GameButton(owner, "bag", "", "Mochila", emoji="🎒"),
                 GameButton(owner, "dex", player.region, "Pokédex", emoji="📕"))
    last = []
    if progress["gift"]:
        last.append(GameButton(owner, "gift", "", f"Inicial de {region.name}", emoji="🎁", style=discord.ButtonStyle.primary))
    if progress["champ"] or len(player.data["regions"]) > 1:
        last.append(GameButton(owner, "travel", "", "Viajar", emoji="🗺️", style=discord.ButtonStyle.primary))
    last.append(GameButton(owner, "hub", "", "Actualizar", emoji="🔃"))
    return card.buttons(*last)


# ---------- Combate ----------

def _health_bar(percent: float) -> str:
    filled = max(1 if percent > 0 else 0, round(percent / 10))
    return ("🟩" if percent > 50 else "🟨" if percent > 20 else "🟥") * filled + "⬛" * (10 - filled)


def _fighter(mon: dict, source: dict, rival: bool) -> str:
    """Cómo está uno de los dos que combaten. Del rival, como online, solo se sabe el porcentaje de vida."""
    percent = 100 * mon["hp"] / mon["maxhp"]
    kinds = "".join(datos.TYPE_EMOJIS[t - 1] for t in map(showdown.type_number, mon["types"]) if t)
    gender = datos.GENDER_EMOJIS[source["ge"]]
    lines = [f"{'🔴' if rival else '🔵'} **{datos.name(source)}**{gender} · Nv {mon['level']} {kinds}", _health_bar(percent)]
    details = [f"{max(1, round(percent)) if mon['hp'] else 0} %" if rival else f"{mon['hp']}/{mon['maxhp']} PS"]
    if mon["status"]:
        details.append(STATUS_LABELS.get(mon["status"], mon["status"]))
    details += [f"{label} {mon['boosts'][key]:+d}" for key, label in BOOST_LABELS.items() if mon["boosts"].get(key)]
    return "\n".join(lines + ["-# " + tarjetas.ITEM_SEP.join(details)])


def _active(side: List[dict]) -> dict:
    return next((mon for mon in side if mon["active"]), side[0])


def _balls(side: List[dict]) -> str:
    """Los que le quedan a cada uno."""
    return "".join("⚫" if mon["hp"] <= 0 else "⚪" for mon in sorted(side, key=lambda mon: mon["slot"]))


def battle_log(battle: dict) -> str:
    lines, size = [], 0
    for line in reversed(battle["log"]):  # Si no cabe todo, lo último es lo que importa
        size += len(line) + 1
        if size > MAX_LOG:
            lines.append("-# …")
            break
        lines.append(line)
    return "\n".join(reversed(lines))


def battle_card(player: Player, menu: str = "", notice: Optional[str] = None) -> tarjetas.Card:
    """El combate en marcha. `menu`: «switch» para elegir sustituto, «quit» para confirmar la rendición."""
    owner, battle = player.user_id, player.data["battle"]
    info, request, stamp = battle["info"], battle["request"] or {}, battle["seen"]
    mine, foes = battle["sides"]
    own, foe = _active(mine), _active(foes)
    own_mon, foe_mon = player.mons[info["ids"][own["slot"]]], info["foes"][foe["slot"]]

    card = new_card(tarjetas.DANGER if info["kind"] in ("gym", "champion") else tarjetas.WARNING, notice)
    title = f"## {info['title']}\n-# <@{owner}> · turno {battle['turn']}"
    if len(foes) > 1:
        title += f" · le quedan {_balls(foes)}"
    card.text(title)
    card.section(_fighter(foe, foe_mon, True), datos.artwork(foe_mon["sp"], foe_mon["sh"]), datos.name(foe_mon))
    card.section(_fighter(own, own_mon, False), datos.artwork(own_mon["sp"], own_mon["sh"]), datos.name(own_mon))
    if battle["log"]:
        card.separator().text(battle_log(battle))

    forced = bool(request.get("forceSwitch"))
    active = (request.get("active") or [{}])[0]
    bench = [(position, mon) for position, mon in enumerate(mine, 1) if not mon["active"] and mon["hp"] > 0]
    if menu == "quit":
        return card.text("¿Te rindes? Cuenta como una derrota.").buttons(
            GameButton(owner, "quit", stamp, "Sí, me rindo", emoji="🏳️", style=discord.ButtonStyle.danger),
            GameButton(owner, "battle", "", "Seguir luchando", emoji="⚔️"))
    if forced or menu == "switch":
        card.text("**¿Quién sale?**")
        card.buttons(*(GameButton(owner, "switch", f"{stamp}.{position}",
                                  f"{datos.name(player.mons[info['ids'][mon['slot']]])} · {round(100 * mon['hp'] / mon['maxhp'])} %",
                                  emoji=datos.TYPE_EMOJIS[showdown.type_number(mon["types"][0]) - 1],
                                  style=discord.ButtonStyle.primary) for position, mon in bench))
        card.buttons(GameButton(owner, "quitmenu", "", "Rendirse", emoji="🏳️") if forced
                     else GameButton(owner, "battle", "", "Volver", emoji="↩️"))
        return card

    foe_types = [t for t in map(showdown.type_number, foe["types"]) if t]
    buttons = []
    for slot, move in enumerate(active.get("moves", []), 1):
        known = MOVES.get(move["id"])
        style = discord.ButtonStyle.primary
        if known and known["p"]:
            multiplier = datos.effectiveness(known["t"], foe_types)
            style = discord.ButtonStyle.success if multiplier > 1 else style if multiplier == 1 else discord.ButtonStyle.secondary
        label = known["n"] if known else MOVE_LABELS.get(move["id"], move["move"])
        buttons.append(GameButton(owner, "move", f"{stamp}.{slot}", label, style=style, disabled=bool(move.get("disabled")),
                                  emoji=datos.TYPE_EMOJIS[known["t"] - 1] if known else None))
    card.buttons(*buttons)
    card.buttons(GameButton(owner, "switchmenu", "", "Cambiar", emoji="🔄", disabled=not bench or bool(active.get("trapped"))),
                 GameButton(owner, "quitmenu", "", "Rendirse", emoji="🏳️"))
    return card.note("Verde: muy eficaz · gris: poco eficaz")


def result_card(player: Player, battle: dict, result: partida.Result, now: float) -> tarjetas.Card:
    """Fin del combate: lo último que pasó, lo ganado y, tras un salvaje, la captura."""
    card = new_card(tarjetas.SUCCESS if result.won else tarjetas.DANGER)
    card.text(f"## {'🎉 ¡Has ganado!' if result.won else '💀 Has perdido'}\n-# <@{player.user_id}> · {battle['info']['title']}")
    if battle["log"]:
        card.text(battle_log(battle))
    if not result.won:
        result.lines.append("🏕️ Tu equipo ya está descansado para el próximo combate.")
    card.separator().text("\n".join(result.lines))
    if player.data["catch"]:
        return add_catch(card, player)
    return add_exits(card, player, result, now)


def add_exits(card: tarjetas.Card, player: Player, result: partida.Result, now: float) -> tarjetas.Card:
    """Botones tras acabar algo: evolucionar a quien pueda y volver."""
    card.buttons(*(GameButton(player.user_id, "mon", mon_id, f"Evolucionar a {datos.name(player.mons[mon_id])}", emoji="🌟",
                              style=discord.ButtonStyle.success) for mon_id in result.evolve[:5]))
    return card.buttons(home_button(player))


def add_catch(card: tarjetas.Card, player: Player) -> tarjetas.Card:
    mon = player.data["catch"]
    known = " · ya lo tienes" if player.has_caught(mon["sp"]) else " · no lo tienes"
    card.separator().section(
        f"### ¿Lo capturas?\n**{datos.name(mon)}**{datos.GENDER_EMOJIS[mon['ge']]} · Nv {mon['lv']}{known}\n"
        f"-# {datos.nature_label(mon['na'])} · {datos.ABILITIES[mon['ab']]['n']} · genes {round(sum(mon['iv']) / 1.86)} %\n"
        "-# Solo tienes un intento.", datos.artwork(mon["sp"], mon["sh"]), datos.name(mon))
    balls = [key for key in partida.BALLS if player.count(key)]
    card.buttons(*(GameButton(player.user_id, "catch", key,
                              f"{partida.ITEMS[key].name} ×{player.count(key)} · {round(100 * partida.catch_chance(mon, key))} %",
                              emoji=partida.ITEMS[key].emoji, style=discord.ButtonStyle.primary) for key in balls))
    if not balls:
        card.note("No te quedan balls. Se compran en la tienda.")
    return card.buttons(GameButton(player.user_id, "letgo", "", "Dejarlo ir", emoji="👋"))


def catch_card(player: Player) -> tarjetas.Card:
    return add_catch(new_card(tarjetas.SUCCESS).text(f"## 🎉 Captura pendiente\n-# <@{player.user_id}>"), player)


# ---------- Ficha y builds ----------

def mon_card(player: Player, mon: dict, notice: Optional[str] = None) -> tarjetas.Card:
    owner, species, nature = player.user_id, SPECIES[mon["sp"]], datos.NATURES[mon["na"]]
    card = new_card(tarjetas.LEVELS, notice)
    ability = datos.ABILITIES[mon["ab"]]
    hidden = " (oculta)" if mon["ab"] not in species["a"] else ""
    if mon["lv"] < datos.MAX_LEVEL:
        base, top = datos.xp_for_level(mon["lv"]), datos.xp_for_level(mon["lv"] + 1)
        progress = f" · {100 * (mon['xp'] - base) // (top - base)} % para el {mon['lv'] + 1}"
    else:
        progress = ""
    held = f"{datos.ITEMS[mon['it']]['n']} — {datos.ITEMS[mon['it']]['d']}" if mon["it"] else "nada"
    card.section(f"## {datos.name(mon)}{datos.GENDER_EMOJIS[mon['ge']]}\n{' · '.join(map(datos.type_label, species['t']))}\n"
                 f"**Nivel {mon['lv']}**{progress}", datos.artwork(mon["sp"], mon["sh"]), species["n"])
    card.text(f"🧬 **{ability['n']}**{hidden} — {ability['d']}\n🌱 **{datos.nature_label(mon['na'])}**\n🎒 {held}")
    if mon["tr"]:
        what = (f"esfuerzo en {STAT_NAMES[mon['tr']['value']]}" if mon["tr"]["kind"] == "ev"
                else f"naturaleza {datos.NATURES[mon['tr']['value']]['n']}")
        card.text(f"🏋️ Entrenando {what}: termina <t:{mon['tr']['until']}:R>. Mientras, no puede combatir.")

    rows = ["```", f"{'':10}{'Total':>5} {'Genes':>5} {'Esf.':>4}"]
    for index, label in enumerate(STAT_NAMES):
        mark = " " if nature["up"] == nature["down"] else "+" if nature["up"] == index else "-" if nature["down"] == index else " "
        rows.append(f"{label:9}{mark}{datos.stat(mon, index):>5} {mon['iv'][index]:>5} {mon['ev'][index]:>4}")
    card.text("\n".join(rows + ["```"]))
    card.text("\n".join(f"{datos.TYPE_EMOJIS[MOVES[m]['t'] - 1]} **{MOVES[m]['n']}** · {move_summary(m)}" for m in mon["mv"]))

    ready = datos.evolutions(mon)
    if len(ready) == 1:
        card.buttons(GameButton(owner, "evolve", f"{mon['id']}.{ready[0]}", f"Evolucionar a {SPECIES[ready[0]]['n']}",
                                emoji="🌟", style=discord.ButtonStyle.success))
    elif ready:
        card.buttons(GameSelect(owner, "evolvepick", mon["id"], "🌟 Evolucionar a...",
                                [option(SPECIES[s]["n"], s, " · ".join(datos.TYPES[t - 1] for t in SPECIES[s]["t"])) for s in ready]))
    card.buttons(GameButton(owner, "moves", mon["id"], "Movimientos", emoji="⚔️", style=discord.ButtonStyle.primary),
                 GameButton(owner, "tm", f"{mon['id']}.0", "MT", emoji="💿", style=discord.ButtonStyle.primary),
                 GameButton(owner, "item", f"{mon['id']}.0", "Objeto", emoji="🎒", style=discord.ButtonStyle.primary),
                 GameButton(owner, "train", mon["id"], "Entrenar", emoji="🏋️", style=discord.ButtonStyle.primary),
                 GameButton(owner, "genes", mon["id"], "Genética", emoji="🧬", style=discord.ButtonStyle.primary))
    row = []
    if mon["id"] in player.data["team"]:
        row += [GameButton(owner, "first", mon["id"], "Poner primero", emoji="⭐", disabled=player.data["team"][0] == mon["id"]),
                GameButton(owner, "store", mon["id"], "Al PC", emoji="📦", disabled=len(player.team) == 1)]
    else:
        row += [GameButton(owner, "join", mon["id"], "Al equipo", emoji="➕", style=discord.ButtonStyle.success),
                GameButton(owner, "release", mon["id"], "Soltar", emoji="👋"),
                GameButton(owner, "box", 0, "PC", emoji="📦")]
    return card.buttons(*row, home_button(player))


def move_summary(move_id: str) -> str:
    move = MOVES[move_id]
    parts = [datos.TYPES[move["t"] - 1], CATEGORIES[move["c"]]]
    if move["p"] > 1:
        parts.append(f"{move['p']} pot.")
    return " · ".join(parts + ([f"{move['a']} %"] if move["a"] else []))


def moves_card(player: Player, mon: dict) -> tarjetas.Card:
    known = datos.known_moves(mon)[:PAGE]
    card = new_card(tarjetas.LEVELS).text(
        f"## ⚔️ Movimientos de {datos.name(mon)}\nElige los cuatro que llevará. Cambiarlos es gratis.\n\n"
        + "\n".join(f"{datos.TYPE_EMOJIS[MOVES[m]['t'] - 1]} **{MOVES[m]['n']}** — {MOVES[m]['d']}" for m in mon["mv"]))
    card.buttons(GameSelect(player.user_id, "movespick", mon["id"], "Elige hasta cuatro movimientos", [
        option(MOVES[m]["n"], m, f"{move_summary(m)} · {MOVES[m]['d']}", emoji=datos.TYPE_EMOJIS[MOVES[m]["t"] - 1],
               default=m in mon["mv"]) for m in known], max_values=min(datos.MAX_MOVES, len(known))))
    return card.buttons(mon_button(player, mon))


def tm_card(player: Player, mon: dict, page: int) -> tarjetas.Card:
    options = [option(f"{MOVES[m]['n']} · {money(partida.tm_price(m))}", m, move_summary(m),
                      emoji=datos.TYPE_EMOJIS[MOVES[m]["t"] - 1]) for m in datos.teachable(mon)]
    card = new_card(tarjetas.LEVELS).text(f"## 💿 MT para {datos.name(mon)}\n💰 Tienes {money(player.data['money'])}")
    if options:
        add_pages(card, player.user_id, options, page, pick=("tminfo", str(mon["id"])), turn=("tm", f"{mon['id']}."),
                  placeholder="Elige un movimiento para ver qué hace")
    else:
        card.text("Ya sabe todo lo que puede aprender.")
    return card.buttons(mon_button(player, mon))


def tm_info_card(player: Player, mon: dict, move_id: str) -> tarjetas.Card:
    move = MOVES[move_id]
    card = new_card(tarjetas.LEVELS).text(f"## {datos.TYPE_EMOJIS[move['t'] - 1]} {move['n']}\n{move_summary(move_id)}\n\n{move['d']}")
    card.note(f"Tienes {money(player.data['money'])}")
    return card.buttons(GameButton(player.user_id, "teach", f"{mon['id']}.{move_id}", f"Enseñar por {money(partida.tm_price(move_id))}",
                                   emoji="💿", style=discord.ButtonStyle.success),
                        GameButton(player.user_id, "tm", f"{mon['id']}.0", "Otra MT", emoji="↩️"), mon_button(player, mon, "Ficha"))


def item_card(player: Player, mon: dict, page: int) -> tarjetas.Card:
    owned = sorted((key for key in player.data["bag"] if key in datos.ITEMS), key=lambda key: datos.ITEMS[key]["n"])
    held = datos.ITEMS[mon["it"]] if mon["it"] else None
    card = new_card(tarjetas.LEVELS).text(f"## 🎒 Objeto de {datos.name(mon)}\n"
                                          + (f"Lleva **{held['n']}** — {held['d']}" if held else "No lleva nada."))
    if owned:
        add_pages(card, player.user_id, [option(f"{datos.ITEMS[key]['n']} ×{player.count(key)}", key, datos.ITEMS[key]["d"])
                                         for key in owned], page, pick=("hold", str(mon["id"])), turn=("item", f"{mon['id']}."),
                  placeholder="Equipar un objeto de la mochila")
    else:
        card.note("No tienes objetos para equipar. Se compran en la tienda o se encuentran explorando.")
    row = [GameButton(player.user_id, "unhold", mon["id"], "Quitárselo", emoji="✋")] if held else []
    return card.buttons(*row, mon_button(player, mon), GameButton(player.user_id, "shop", "bayas", "Tienda", emoji="🛒"))


def train_card(player: Player, mon: dict) -> tarjetas.Card:
    owner, hours = player.user_id, partida.TRAINING_TIME // partida.HOUR
    total = sum(mon["ev"])
    card = new_card(tarjetas.LEVELS).text(
        f"## 🏋️ Entrenar a {datos.name(mon)}\n"
        f"**Esfuerzo:** {total}/{datos.MAX_EV_TOTAL} puntos, {datos.MAX_EV} como mucho en cada característica.\n"
        f"Cada sesión suma {partida.EV_PER_SESSION} en la que elijas.\n**Naturaleza:** {datos.nature_label(mon['na'])}. "
        f"Cambiarla gasta una 🌱 Menta (tienes {player.count('menta')}).")
    card.note(f"Una sesión dura {hours} horas, y mientras no puede combatir.")
    if mon["tr"]:
        card.text(f"⏳ Ya está entrenando: termina <t:{mon['tr']['until']}:R>.")
        return card.buttons(mon_button(player, mon))
    if total < datos.MAX_EV_TOTAL:
        card.buttons(GameSelect(owner, "evpick", mon["id"], "Entrenar esfuerzo en...", [
            option(STAT_NAMES[i], i, f"Ahora: {mon['ev'][i]}") for i in range(6) if mon["ev"][i] < datos.MAX_EV]))
    if player.count("menta"):
        card.buttons(GameSelect(owner, "naturepick", mon["id"], "Cambiar la naturaleza a...", [
            option(datos.nature_label(key), key, default=False) for key in sorted(datos.NATURES, key=lambda k: datos.NATURES[k]["n"])
            if key != mon["na"]]))
    row = [GameButton(owner, "evreset", mon["id"], "Borrar esfuerzo", emoji="♻️")] if total else []
    return card.buttons(*row, mon_button(player, mon))


def genes_card(player: Player, mon: dict, notice: Optional[str] = None) -> tarjetas.Card:
    owner, species = player.user_id, SPECIES[mon["sp"]]
    counts = tarjetas.ITEM_SEP.join(f"{partida.ITEMS[key].emoji} {partida.ITEMS[key].name}: **{player.count(key)}**"
                                    for key in ("capsula", "parche", "chapa", "caramelo"))
    card = new_card(tarjetas.LEVELS, notice).text(f"## 🧬 Genética de {datos.name(mon)}\n{counts}")
    abilities = [key for key in species["a"] + [species["ao"]] if key]
    card.text("**Habilidades**\n" + "\n".join(
        f"{'▶️' if key == mon['ab'] else '▫️'} **{datos.ABILITIES[key]['n']}**{' (oculta)' if key == species['ao'] else ''} — "
        f"{datos.ABILITIES[key]['d'] or 'sin descripción'}" for key in dict.fromkeys(abilities)))
    card.note("Entre las normales se cambia con una cápsula; a la oculta (o para dejarla), con un parche.\n"
              "Una chapa deja unos genes en 31, el máximo.")
    others = [key for key in dict.fromkeys(abilities) if key != mon["ab"]]
    if others:
        card.buttons(GameSelect(owner, "abilitypick", mon["id"], "Cambiar de habilidad a...", [
            option(datos.ABILITIES[key]["n"], key, datos.ABILITIES[key]["d"]) for key in others]))
    worse = [i for i in range(6) if mon["iv"][i] < 31]
    if worse:
        card.buttons(GameSelect(owner, "ivpick", mon["id"], "Usar una chapa en...", [
            option(STAT_NAMES[i], i, f"Ahora: {mon['iv'][i]}") for i in worse]))
    return card.buttons(GameButton(owner, "candy", mon["id"], "Dar un Caramelo Raro", emoji="🍬",
                                   disabled=not player.count("caramelo") or mon["lv"] >= datos.MAX_LEVEL), mon_button(player, mon))


# ---------- PC, tienda, mochila, Pokédex y viajes ----------

def box_card(player: Player, page: int, notice: Optional[str] = None) -> tarjetas.Card:
    box = player.box
    page = min(max(0, page), max(0, (len(box) - 1) // PAGE))
    card = new_card(tarjetas.QUEUE, notice).text(f"## 📦 PC de <@{player.user_id}>\n{len(box)} Pokémon guardados")
    if box:
        card.text("\n".join(map(mon_line, box[page * PAGE:(page + 1) * PAGE])))
        add_pages(card, player.user_id, [mon_option(mon) for mon in box], page, pick=("mon", "pc"), turn=("box", ""),
                  placeholder="Ver un Pokémon")
    return card.buttons(home_button(player))


def swap_card(player: Player, mon: dict) -> tarjetas.Card:
    card = new_card(tarjetas.QUEUE).text(f"## ➕ {datos.name(mon)} entra en el equipo\nEstá completo: ¿a quién sustituye?")
    card.buttons(GameSelect(player.user_id, "swap", mon["id"], "Mandar al PC a...", [mon_option(other) for other in player.team]))
    return card.buttons(mon_button(player, mon))


def release_card(player: Player, mon: dict) -> tarjetas.Card:
    card = new_card(tarjetas.DANGER).section(f"## 👋 ¿Soltar a {datos.name(mon)}?\nNivel {mon['lv']}. No se puede deshacer.",
                                             datos.artwork(mon["sp"], mon["sh"]))
    return card.buttons(GameButton(player.user_id, "releaseok", mon["id"], "Soltarlo", emoji="👋", style=discord.ButtonStyle.danger),
                        mon_button(player, mon))


SHOP_GROUPS = {"general": ("🛒", "General")} | {key: (emoji, label) for key, (emoji, label, _, _) in partida.HELD_GROUPS.items()}


def shop_card(player: Player, group: str, page: int = 0, notice: Optional[str] = None) -> tarjetas.Card:
    owner = player.user_id
    card = new_card(tarjetas.RANKING, notice)
    card.text(f"## {SHOP_GROUPS[group][0]} Tienda: {SHOP_GROUPS[group][1]}\n💰 Tienes **{money(player.data['money'])}**")
    options = []
    if group == "general":
        locked = []
        for key, item in partida.ITEMS.items():
            if item.price is None:
                continue
            if player.badges < item.badges:
                locked.append(f"{item.emoji} {item.name} ({item.badges})")
                continue
            for amount in (1, 5) if item.ball else (1,):
                options.append(option(f"{item.name}{f' ×{amount}' if amount > 1 else ''} · {money(item.price * amount)}",
                                      f"{key}.{amount}", item.description, emoji=item.emoji))
        if locked:
            card.note("Con más medallas: " + ", ".join(locked))
    else:
        _, _, price, badges = partida.HELD_GROUPS[group]
        if player.badges < badges:
            card.text(f"🔒 Necesitas **{badges}** medallas (tienes {player.badges}).")
        else:
            card.text(f"Cada uno cuesta **{money(price)}**. Se equipan en la ficha de un Pokémon y no se gastan.")
            options = [option(datos.ITEMS[key]["n"], f"{key}.1", datos.ITEMS[key]["d"]) for key in partida.held_items(group)]
    if options:
        add_pages(card, owner, options, page, pick=("buy", f"{group}.{page}"), turn=("shop", f"{group}."), placeholder="Comprar...")
    card.buttons(*(GameButton(owner, "shop", key, label, emoji=emoji, disabled=key == group,
                              style=discord.ButtonStyle.primary) for key, (emoji, label) in SHOP_GROUPS.items()))
    return card.buttons(GameButton(owner, "bag", "", "Mochila", emoji="🎒"), home_button(player))


def bag_card(player: Player) -> tarjetas.Card:
    bag = player.data["bag"]
    card = new_card(tarjetas.QUEUE).text(f"## 🎒 Mochila\n💰 {money(player.data['money'])}")
    general = [f"{item.emoji} **{item.name}** ×{bag[key]} — {item.description}" for key, item in partida.ITEMS.items() if key in bag]
    held = [f"{datos.ITEMS[key]['n']} ×{bag[key]}" for key in sorted(bag, key=lambda k: partida.item_label(k)[1]) if key in datos.ITEMS]
    card.text("\n".join(general) or "No llevas nada.")
    if held:
        card.separator().text("**Para equipar**\n" + tarjetas.ITEM_SEP.join(held))
    return card.buttons(GameButton(player.user_id, "shop", "general", "Tienda", emoji="🛒"), home_button(player))


def dex_card(player: Player, generation: int) -> tarjetas.Card:
    dex = player.data["dex"]
    species = [key for key, value in SPECIES.items() if value["g"] == generation]
    caught, seen = [s for s in species if dex.get(str(s)) == 2], [s for s in species if dex.get(str(s)) == 1]
    total = sum(1 for value in dex.values() if value == 2)
    card = new_card(tarjetas.DANGER).text(f"## 📕 Pokédex de <@{player.user_id}>\n**{total}** de {len(SPECIES)} capturados en total\n"
                                          f"### {REGIONS[generation].name}: {len(caught)}/{len(species)}")
    if caught:
        card.text("✅ " + ", ".join(SPECIES[s]["n"] for s in caught))
    if seen:
        card.text("👀 Vistos: " + ", ".join(SPECIES[s]["n"] for s in seen))
    card.buttons(GameSelect(player.user_id, "dexpick", "", "Otra región", [
        option(region.name, key, default=key == generation) for key, region in REGIONS.items()]))
    return card.buttons(home_button(player))


def travel_card(player: Player) -> tarjetas.Card:
    regions = player.data["regions"]
    card = new_card(tarjetas.INFO).text("## 🗺️ Viajar\nTu equipo, tu PC y tu mochila van contigo. En una región nueva todo empieza "
                                        "al nivel al que has llegado, y el profesor te da su inicial.")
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
    BATTLE_ACTIONS = frozenset(("battle", "move", "switch", "switchmenu", "quitmenu", "quit"))
    CATCH_ACTIONS = frozenset(("catch", "letgo"))
    SIMULATED = frozenset(("explore", "gym", "move", "switch"))  # Pueden tardar: primero se avisa a Discord

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.rng = random.Random()
        self.simulator = showdown.Simulator()
        self.channels: Dict[int, int] = {}  # Servidor -> canal del juego
        self.enabled = False
        self._locks: Dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def cog_load(self):
        partida.init_db()
        self.channels = partida.load_channels()
        self.enabled = datos.load()
        self.bot.add_dynamic_items(GameButton, GameSelect)
        problem = showdown.missing()
        if problem:
            logger.warning(f"🐾 /pokemon no podrá hacer combates: {problem}")

    async def cog_unload(self):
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

    def _battle_or_result(self, player: Player, now: float):
        battle = player.data["battle"]
        if not battle["ended"]:
            return battle_card(player)
        result = partida.finish_battle(player, self.rng)
        return result_card(player, battle, result, now), result.news

    # ---------- Acciones: cada una devuelve la tarjeta siguiente, o (tarjeta, anuncios) ----------

    async def handle(self, player: Player, action: str, arg: str, values: List[str], now: float):
        if player.data["battle"] and action not in self.BATTLE_ACTIONS:
            return battle_card(player)
        if player.data["catch"] and action not in self.CATCH_ACTIONS:
            return catch_card(player)
        if action in self.BATTLE_ACTIONS:
            return await self._handle_battle(player, action, arg, now)
        first, _, second = arg.partition(".")
        if action in ("explore", "gym"):
            encounter = (partida.explore(player, arg, now, self.rng) if action == "explore" else partida.challenge(player, now))
            return await self._start_battle(player, encounter, now)
        if action == "catch":
            result = partida.throw_ball(player, arg, self.rng)
            card = new_card(tarjetas.SUCCESS if result.won else tarjetas.DANGER).text("\n".join(result.lines))
            return card.note(f"<@{player.user_id}>").buttons(home_button(player)), result.news
        if action == "letgo":
            player.data["catch"] = None
        elif action in ("box", "dex", "dexpick", "shop", "buy", "bag", "travel", "go", "gift", "giftpick"):
            return self._handle_place(player, action, first, second, values, now)
        elif action != "hub" and action != "nada" and (first.isdigit() or values):
            return self._handle_mon(player, action, first, second, values, now)
        return hub_card(player, now)

    async def _handle_battle(self, player: Player, action: str, arg: str, now: float):
        battle = player.data["battle"]
        if battle is None:
            return catch_card(player) if player.data["catch"] else hub_card(player, now)
        if action in ("switchmenu", "quitmenu"):
            return battle_card(player, action[:-4])
        stamp, _, slot = arg.partition(".")
        if action == "battle" or stamp != str(battle["seen"]):  # Botón de un turno que ya pasó
            return battle_card(player)
        if action == "quit":
            battle["winner"], battle["log"] = 1, []
            result = partida.finish_battle(player, self.rng)
            return result_card(player, battle, result, now), result.news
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
            return shop_card(player, first, int(second) if second.isdigit() else 0)
        if action == "buy":
            item_id, _, amount = values[0].partition(".")
            partida.buy(player, item_id, int(amount))
            emoji, label = partida.item_label(item_id)
            return shop_card(player, first, int(second or 0), f"✅ Comprado: {emoji} **{label}**" + (f" ×{amount}" if amount != "1" else ""))
        if action == "travel":
            return travel_card(player)
        if action == "go":
            partida.travel(player, int(values[0]))
            return hub_card(player, now, notice=f"🗺️ ¡Bienvenido a **{REGIONS[player.region].name}**!")
        if action == "gift":
            return starters_card(player.user_id, player.region, "giftpick")
        mon = partida.claim_gift(player, int(second), self.rng)
        where = "tu equipo" if mon["id"] in player.data["team"] else "tu PC"
        return hub_card(player, now, notice=f"🎁 **{datos.name(mon)}** (nivel {mon['lv']}) ya está en {where}.")

    def _handle_mon(self, player: Player, action: str, first: str, second: str, values: List[str], now: float):
        if action == "mon":
            return mon_card(player, player.get(int(values[0] if values else first)))
        mon = player.get(int(first))
        notice = None
        if action == "first":
            partida.make_first(player, mon["id"])
            notice = f"⭐ **{datos.name(mon)}** saldrá primero a combatir."
        elif action == "store":
            partida.store(player, mon["id"])
            notice = f"📦 **{datos.name(mon)}** está en el PC."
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
            notice = f"💿 **{datos.name(mon)}** ha aprendido **{MOVES[second]['n']}**."
            if not equipped:
                notice += " Pónselo en ⚔️ Movimientos."
        elif action == "item":
            return item_card(player, mon, int(second) if second.isdigit() else 0)
        elif action in ("hold", "unhold"):
            partida.hold(player, mon, values[0] if values else None)
            notice = f"🎒 Ahora lleva **{datos.ITEMS[mon['it']]['n']}**." if mon["it"] else "🎒 Ya no lleva nada."
        elif action == "train":
            return train_card(player, mon)
        elif action == "evpick":
            partida.train_ev(player, mon, int(values[0]), now)
        elif action == "naturepick":
            partida.train_nature(player, mon, values[0], now)
        elif action == "evreset":
            partida.reset_ev(mon)
            notice = "♻️ Esfuerzo a cero: puedes repartirlo otra vez."
        elif action == "genes":
            return genes_card(player, mon)
        elif action == "abilitypick":
            partida.set_ability(player, mon, values[0])
            return genes_card(player, mon, f"🧬 Su habilidad es ahora **{datos.ABILITIES[mon['ab']]['n']}**.")
        elif action == "ivpick":
            partida.max_iv(player, mon, int(values[0]))
            return genes_card(player, mon, f"🏵️ Genes perfectos en **{STAT_NAMES[int(values[0])]}**.")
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
            elif player.data["catch"]:
                card = catch_card(player)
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
