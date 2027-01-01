"""
Jugar: /jugar convoca a la gente de un juego (un rol) en el canal elegido, con una votación.

- Un admin elige el canal y los roles de juegos con /setup-jugar. Solo se puede convocar a esos roles:
  si no, cualquiera podría usar el bot para mencionar a quien quisiera.
- La tarjeta menciona al rol y lleva botones para votar: ✅ Asisto · 💭 Puede · ❌ No. Puede votar
  cualquiera; pulsar otra vez tu voto lo quita. Quien convoca empieza votado como Asisto.
- La hora es opcional (hora de España; si ya ha pasado, es la de mañana). Sin hora, es para ahora.
- A su hora, el bot menciona en el canal a quienes votaron Asisto o Puede.
- Quien convoca (o un admin) puede cancelar con un botón, y se avisa a los mismos.
- La votación se cierra CLOSE_AFTER segundos después de la hora.
"""

import asyncio
import logging
import re
import time as clock
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Dict, List, Optional, Set, Union

import discord
from discord import app_commands, ui
from discord.ext import commands, tasks
from discord.utils import escape_markdown

import db
import tarjetas
from palabra import SPAIN_TZ
from tarjetas import NO_MENTIONS

logger = logging.getLogger(__name__)

COOLDOWN = 10 * 60         # Entre convocatorias del mismo rol (los admins se lo saltan)
CLOSE_AFTER = 3 * 60 * 60  # Cuánto sigue abierta la votación después de la hora
REMIND_GRACE = 30 * 60     # Si el bot estaba apagado a la hora y vuelve más tarde que esto, ya no avisa
MAX_SHOWN = 40             # Personas que se enseñan en cada opción (la tarjeta admite 4000 caracteres)
MENTIONS_PER_MESSAGE = 80  # Menciones que caben en un mensaje normal (2000 caracteres)
MENU_SIZE = 25             # Opciones que admite un menú de Discord

YES, MAYBE, NO = "si", "puede", "no"
# Voto -> (emoji, texto, estilo del botón)
VOTES = {YES: ("✅", "Asisto", discord.ButtonStyle.success),
         MAYBE: ("💭", "Puede", discord.ButtonStyle.primary),
         NO: ("❌", "No", discord.ButtonStyle.secondary)}
OPEN, CANCELLED, CLOSED = "abierta", "cancelada", "cerrada"


# ==========================================
# BASE DE DATOS
# ==========================================

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS jugar_config (guild_id INTEGER PRIMARY KEY, channel_id INTEGER NOT NULL)",
    """CREATE TABLE IF NOT EXISTS jugar_roles (
        guild_id INTEGER NOT NULL,
        role_id INTEGER NOT NULL,
        PRIMARY KEY (guild_id, role_id)
    )""",
    """CREATE TABLE IF NOT EXISTS jugar_partidas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        message_id INTEGER,
        role_id INTEGER NOT NULL,
        juego TEXT NOT NULL,
        host_id INTEGER NOT NULL,
        creada INTEGER NOT NULL,
        inicio INTEGER NOT NULL,
        con_hora INTEGER NOT NULL,
        avisada INTEGER NOT NULL,
        estado TEXT NOT NULL DEFAULT 'abierta'
    )""",
    """CREATE TABLE IF NOT EXISTS jugar_votos (
        partida_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        voto TEXT NOT NULL,
        PRIMARY KEY (partida_id, user_id)
    )""",
)


@dataclass
class Game:
    id: int
    guild_id: int
    channel_id: int
    message_id: Optional[int]
    role_id: int
    juego: str      # Nombre del rol al convocar (por si luego lo borran)
    host_id: int
    inicio: int     # Marca de tiempo (segundos)
    con_hora: bool  # False si es para ahora
    estado: str


_SELECT = ("SELECT id, guild_id, channel_id, message_id, role_id, juego, host_id, inicio, con_hora, estado "
           "FROM jugar_partidas ")


def init_db():
    with db.get_db_connection() as conn:
        for sql in _SCHEMA:
            conn.execute(sql)


def get_channel_id(guild_id: int) -> Optional[int]:
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT channel_id FROM jugar_config WHERE guild_id = ?", (guild_id,)).fetchone()
    return row[0] if row else None


def set_channel_id(guild_id: int, channel_id: Optional[int]):
    """Fija el canal de un servidor o, con None, desactiva /jugar."""
    with db.get_db_connection() as conn:
        if channel_id is None:
            conn.execute("DELETE FROM jugar_config WHERE guild_id = ?", (guild_id,))
        else:
            conn.execute("INSERT OR REPLACE INTO jugar_config (guild_id, channel_id) VALUES (?, ?)",
                         (guild_id, channel_id))


def get_role_ids(guild_id: int) -> List[int]:
    with db.get_db_connection() as conn:
        rows = conn.execute("SELECT role_id FROM jugar_roles WHERE guild_id = ?", (guild_id,)).fetchall()
    return [row[0] for row in rows]


def set_role_ids(guild_id: int, role_ids: List[int]):
    with db.get_db_connection() as conn:
        conn.execute("DELETE FROM jugar_roles WHERE guild_id = ?", (guild_id,))
        conn.executemany("INSERT INTO jugar_roles (guild_id, role_id) VALUES (?, ?)",
                         [(guild_id, role_id) for role_id in role_ids])


def create_game(guild_id: int, channel_id: int, role_id: int, juego: str, host_id: int, now: int,
                inicio: Optional[int]) -> int:
    """Guarda la convocatoria, con el voto de quien la hace. Sin `inicio` es para ahora, y no hay aviso."""
    with db.get_db_connection() as conn:
        game_id = conn.execute(
            "INSERT INTO jugar_partidas (guild_id, channel_id, role_id, juego, host_id, creada, inicio, con_hora, "
            "avisada) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (guild_id, channel_id, role_id, juego, host_id, now, inicio or now, inicio is not None, inicio is None)
        ).lastrowid
        conn.execute("INSERT INTO jugar_votos (partida_id, user_id, voto) VALUES (?, ?, ?)", (game_id, host_id, YES))
    return game_id


def delete_game(game_id: int):
    with db.get_db_connection() as conn:
        conn.execute("DELETE FROM jugar_votos WHERE partida_id = ?", (game_id,))
        conn.execute("DELETE FROM jugar_partidas WHERE id = ?", (game_id,))


def set_message(game_id: int, message_id: int):
    with db.get_db_connection() as conn:
        conn.execute("UPDATE jugar_partidas SET message_id = ? WHERE id = ?", (message_id, game_id))


def get_game(game_id: int) -> Optional[Game]:
    with db.get_db_connection() as conn:
        row = conn.execute(_SELECT + "WHERE id = ?", (game_id,)).fetchone()
    return Game(*row) if row else None


def last_call(guild_id: int, role_id: int) -> int:
    """Cuándo se convocó por última vez a ese rol (0 si nunca). Cuentan también las canceladas: ya lo mencionaron."""
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT MAX(creada) FROM jugar_partidas WHERE guild_id = ? AND role_id = ?",
                           (guild_id, role_id)).fetchone()
    return row[0] or 0


def games_to_remind(now: int) -> List[Game]:
    with db.get_db_connection() as conn:
        rows = conn.execute(_SELECT + "WHERE estado = ? AND avisada = 0 AND inicio <= ?", (OPEN, now)).fetchall()
    return [Game(*row) for row in rows]


def games_to_close(now: int) -> List[Game]:
    with db.get_db_connection() as conn:
        rows = conn.execute(_SELECT + "WHERE estado = ? AND inicio <= ?", (OPEN, now - CLOSE_AFTER)).fetchall()
    return [Game(*row) for row in rows]


def mark_reminded(game_id: int):
    with db.get_db_connection() as conn:
        conn.execute("UPDATE jugar_partidas SET avisada = 1 WHERE id = ?", (game_id,))


def finish_game(game_id: int, estado: str) -> bool:
    """Cancela o cierra una convocatoria abierta. False si ya no lo estaba."""
    with db.get_db_connection() as conn:
        return conn.execute("UPDATE jugar_partidas SET estado = ? WHERE id = ? AND estado = ?",
                            (estado, game_id, OPEN)).rowcount == 1


def get_votes(game_id: int) -> Dict[str, List[int]]:
    """{voto: personas}, en el orden en que votaron."""
    votes: Dict[str, List[int]] = {key: [] for key in VOTES}
    with db.get_db_connection() as conn:
        for user_id, vote in conn.execute("SELECT user_id, voto FROM jugar_votos WHERE partida_id = ? ORDER BY rowid",
                                          (game_id,)):
            votes[vote].append(user_id)
    return votes


def toggle_vote(game_id: int, user_id: int, vote: str):
    """Pone el voto (sustituye al que hubiera); si ya era ese, lo quita."""
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT voto FROM jugar_votos WHERE partida_id = ? AND user_id = ?",
                           (game_id, user_id)).fetchone()
        conn.execute("DELETE FROM jugar_votos WHERE partida_id = ? AND user_id = ?", (game_id, user_id))
        if row is None or row[0] != vote:
            conn.execute("INSERT INTO jugar_votos (partida_id, user_id, voto) VALUES (?, ?, ?)",
                         (game_id, user_id, vote))


# ==========================================
# HORA (de España)
# ==========================================

_TIME = re.compile(r"(\d{1,2})(?:\s*[:.h]\s*(\d{2}))?\s*h?")


def parse_time(text: str, now: Optional[datetime] = None) -> Optional[datetime]:
    """«22:30», «22.30», «22h30», «22h» o «22»: la próxima vez que sea esa hora. None si no se entiende."""
    now = now or datetime.now(SPAIN_TZ)
    found = _TIME.fullmatch(text.strip().lower())
    if found is None:
        return None
    hour, minute = int(found[1]), int(found[2] or 0)
    if hour > 23 or minute > 59:
        return None
    moment = datetime.combine(now.date(), time(hour, minute), tzinfo=SPAIN_TZ)
    return moment if moment > now else moment + timedelta(days=1)


def describe_time(moment: datetime, now: datetime) -> str:
    """«hoy a las 22:30» o «mañana a las 10:00»."""
    return f"{'hoy' if moment.date() == now.date() else 'mañana'} a las {moment:%H:%M}"


# ==========================================
# TARJETA
# ==========================================

def _mention(user_ids: List[int]) -> str:
    return " ".join(f"<@{user_id}>" for user_id in user_ids)


def role_mentions(game: Game) -> discord.AllowedMentions:
    """
    Permite mencionar solo al rol de la convocatoria (a quienes han votado, no). También al editar: no vuelve
    a avisar, pero sin esto el mensaje dejaría de contar como mención para los del rol.
    """
    return discord.AllowedMentions(everyone=False, users=False, roles=[discord.Object(game.role_id)])


def game_card(game: Game) -> tarjetas.Card:
    """La convocatoria: juego, hora, quién va y los botones (mientras esté abierta)."""
    title = escape_markdown(game.juego)
    if game.estado == CANCELLED:
        colour, head = tarjetas.DANGER, f"## ❌ ~~{title}~~\nCancelada"
    else:
        colour = tarjetas.SUCCESS if game.estado == OPEN else tarjetas.PLAYED
        when = f"<t:{game.inicio}:t> (<t:{game.inicio}:R>)" if game.con_hora else f"Ahora (<t:{game.inicio}:R>)"
        head = f"## 🎮 ¿Jugamos a {title}?\n⏰ {when}"
    card = tarjetas.Card(colour).text(f"{head}\n<@&{game.role_id}>").separator()

    lines = []
    for key, user_ids in get_votes(game.id).items():
        emoji, label, _ = VOTES[key]
        line = f"{emoji} **{label} ({len(user_ids)})**"
        if user_ids:
            line += f": {_mention(user_ids[:MAX_SHOWN])}"
        if len(user_ids) > MAX_SHOWN:
            line += f" y {len(user_ids) - MAX_SHOWN} más"
        lines.append(line)
    card.text("\n".join(lines))
    card.note(f"Convoca <@{game.host_id}>" + (" · votación cerrada" if game.estado == CLOSED else ""))
    if game.estado == OPEN:
        card.buttons(*(VoteButton(game.id, key) for key in VOTES))
        card.buttons(CancelButton(game.id))  # En otra fila, para no pulsarlo sin querer al votar
    return card


# ==========================================
# BOTONES
# ==========================================

# Por convocatoria: si dos votan a la vez, la tarjeta se queda con la versión que tiene los dos votos
_locks: Dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


async def _open_game(interaction: discord.Interaction, game_id: int) -> Optional[Game]:
    """La convocatoria si sigue abierta; si no, se lo dice a quien ha pulsado y devuelve None."""
    game = get_game(game_id)
    if game is not None and game.estado == OPEN:
        return game
    await interaction.response.send_message("⌛ Esta votación ya está cerrada.", ephemeral=True)
    return None


class VoteButton(ui.DynamicItem[ui.Button], template=r"reimbou:jugar:(?P<id>\d+):(?P<vote>si|puede|no)"):
    """✅ Asisto · 💭 Puede · ❌ No (persistentes: siguen funcionando tras reiniciar el bot)."""

    def __init__(self, game_id: int, vote: str):
        emoji, label, style = VOTES[vote]
        super().__init__(ui.Button(emoji=emoji, label=label, style=style, custom_id=f"reimbou:jugar:{game_id}:{vote}"))
        self.game_id, self.vote = game_id, vote

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: ui.Button, match):
        return cls(int(match["id"]), match["vote"])

    async def callback(self, interaction: discord.Interaction):
        await tarjetas.run_safely(interaction, self._vote)

    async def _vote(self, interaction: discord.Interaction):
        async with _locks[self.game_id]:
            game = await _open_game(interaction, self.game_id)
            if game is None:
                return
            toggle_vote(game.id, interaction.user.id, self.vote)
            await tarjetas.update(interaction, game_card(game), allowed_mentions=role_mentions(game))


class CancelButton(ui.DynamicItem[ui.Button], template=r"reimbou:jugar:(?P<id>\d+):cancelar"):
    """Cancela la convocatoria. Solo quien la hizo o un admin."""

    def __init__(self, game_id: int):
        super().__init__(ui.Button(label="Cancelar partida", style=discord.ButtonStyle.danger,
                                   custom_id=f"reimbou:jugar:{game_id}:cancelar"))
        self.game_id = game_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: ui.Button, match):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        await tarjetas.run_safely(interaction, self._cancel)

    async def _cancel(self, interaction: discord.Interaction):
        async with _locks[self.game_id]:
            game = await _open_game(interaction, self.game_id)
            if game is None:
                return
            if interaction.user.id != game.host_id and not interaction.user.guild_permissions.manage_guild:
                return await interaction.response.send_message(
                    f"❌ Solo puede cancelarla <@{game.host_id}> o un admin.", ephemeral=True,
                    allowed_mentions=NO_MENTIONS
                )
            finish_game(game.id, CANCELLED)
            await tarjetas.update(interaction, game_card(get_game(game.id)), allowed_mentions=role_mentions(game))
        votes = get_votes(game.id)
        people = [user_id for user_id in votes[YES] + votes[MAYBE] if user_id != interaction.user.id]
        if people:
            await notify(interaction.guild, game, f"❌ Se ha cancelado la partida de **{escape_markdown(game.juego)}**.",
                         people)


async def notify(guild: discord.Guild, game: Game, text: str, user_ids: List[int]):
    """Menciona a esas personas en el canal, como respuesta a la tarjeta (en varios mensajes si son muchas)."""
    channel = guild.get_channel(game.channel_id)
    if channel is None:
        return
    reference = None
    if game.message_id is not None:
        reference = discord.MessageReference(message_id=game.message_id, channel_id=game.channel_id,
                                             guild_id=game.guild_id, fail_if_not_exists=False)
    try:
        for start in range(0, len(user_ids), MENTIONS_PER_MESSAGE):
            people = _mention(user_ids[start:start + MENTIONS_PER_MESSAGE])
            await channel.send(f"{text}\n{people}" if start == 0 else people, reference=reference, mention_author=False,
                               allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True))
    except discord.HTTPException as e:
        logger.warning(f"Jugar: no pude avisar en #{channel} de la partida de «{game.juego}»: {e}")


# ==========================================
# CONFIGURACIÓN
# ==========================================

def game_roles(guild: discord.Guild) -> List[discord.Role]:
    """Los roles de juegos que siguen existiendo, por orden alfabético."""
    roles = [guild.get_role(role_id) for role_id in get_role_ids(guild.id)]
    return sorted((role for role in roles if role is not None), key=lambda role: role.name.casefold())


def selectable_roles(guild: discord.Guild) -> List[discord.Role]:
    """
    Los roles que se ofrecen en el menú, por orden alfabético: los que cualquiera puede mencionar (así son los de
    juegos; los de rango o de permisos, no) y los ya elegidos, para poder quitarlos aunque dejen de serlo.
    """
    chosen = set(get_role_ids(guild.id))
    return sorted((role for role in guild.roles if not (role.is_default() or role.managed)
                   and (role.mentionable or role.id in chosen)), key=lambda role: role.name.casefold())


def will_ping(role: discord.Role, channel: discord.abc.GuildChannel) -> bool:
    """True si la mención del bot a ese rol en ese canal avisa de verdad a su gente."""
    return role.mentionable or channel.permissions_for(role.guild.me).mention_everyone


def config_card(guild: discord.Guild) -> tarjetas.Card:
    """La configuración, con el menú para elegir los roles de juegos."""
    channel_id = get_channel_id(guild.id)
    channel = guild.get_channel(channel_id) if channel_id else None
    roles = game_roles(guild)
    where = (f"Se usa en {channel.mention}." if channel
             else "Sin canal: elígelo con `/setup-jugar canal:#canal`.")
    card = tarjetas.Card(tarjetas.INFO, timeout=600)
    card.text(f"### 🎮 {tarjetas.cmd('jugar')}\n{where}\n**Juegos:** "
              + (" ".join(role.mention for role in roles) or "ninguno todavía"))
    silent = [role for role in roles if channel and not will_ping(role, channel)]
    if silent:
        card.text("⚠️ La mención **no avisaría** a " + " ".join(role.mention for role in silent)
                  + ": dale al bot el permiso «Mencionar @everyone, @here y todos los roles» en el canal, o activa en "
                    "cada rol «Permitir que cualquiera @mencione este rol».")
    card.separator()
    options = selectable_roles(guild)
    chosen = {role.id for role in roles}
    for start in range(0, len(options), MENU_SIZE):  # Un menú por cada 25 roles
        card.buttons(GameRolesSelect(options[start:start + MENU_SIZE], chosen))
    card.note(("Marca en el menú los roles a los que se puede convocar." if options
               else "No hay ningún rol que se pueda mencionar.")
              + "\n¿Falta alguno? Actívale «Permitir que cualquiera @mencione este rol» en los ajustes del servidor y "
                "repite el comando.")
    return card


class GameRolesSelect(ui.Select):
    """
    Menú con roles que se pueden mencionar, con los de juegos ya marcados: lo que se deje marcado es lo que vale.
    No es el menú de roles de Discord porque ese enseña todos los del servidor y no se puede filtrar.
    """

    def __init__(self, roles: List[discord.Role], chosen: Set[int]):
        super().__init__(
            placeholder=f"Elige los roles de juegos ({roles[0].name[:30]} … {roles[-1].name[:30]})",
            min_values=0, max_values=len(roles),
            options=[discord.SelectOption(label=role.name, value=str(role.id), default=role.id in chosen)
                     for role in roles]
        )

    async def callback(self, interaction: discord.Interaction):
        await tarjetas.run_safely(interaction, self._save)

    async def _save(self, interaction: discord.Interaction):
        shown = {int(option.value) for option in self.options}
        others = [role_id for role_id in get_role_ids(interaction.guild_id) if role_id not in shown]  # De otros menús
        set_role_ids(interaction.guild_id, others + [int(value) for value in self.values])
        await tarjetas.update(interaction, config_card(interaction.guild))


# ==========================================
# COG
# ==========================================

class JugarCog(commands.Cog):
    """/jugar, /setup-jugar y el reloj que avisa a la hora y cierra las votaciones."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        init_db()
        self.bot.add_dynamic_items(VoteButton, CancelButton)
        self.timekeeper.start()

    async def cog_unload(self):
        self.timekeeper.cancel()

    # ---------- Reloj ----------

    async def _close(self, game: Game):
        async with _locks[game.id]:
            if not finish_game(game.id, CLOSED):
                return
            guild = self.bot.get_guild(game.guild_id)
            channel = guild.get_channel(game.channel_id) if guild else None
            if channel is not None and game.message_id is not None:
                try:
                    await channel.get_partial_message(game.message_id).edit(view=game_card(get_game(game.id)),
                                                                            allowed_mentions=role_mentions(game))
                except discord.HTTPException as e:
                    logger.warning(f"Jugar: no pude cerrar la tarjeta de «{game.juego}» en #{channel}: {e}")
        _locks.pop(game.id, None)

    async def _remind(self, game: Game, now: int):
        mark_reminded(game.id)  # Antes de enviar: nunca se avisa dos veces
        guild = self.bot.get_guild(game.guild_id)
        votes = get_votes(game.id)
        people = votes[YES] + votes[MAYBE]
        if guild is None or not people or now - game.inicio > REMIND_GRACE:
            return
        await notify(guild, game, f"🎮 ¡Es la hora de **{escape_markdown(game.juego)}**!", people)

    async def check_games(self, now: int):
        """Cierra las votaciones viejas y avisa de las partidas a las que les toca."""
        for game in games_to_close(now):
            await self._close(game)
        for game in games_to_remind(now):
            await self._remind(game, now)

    @tasks.loop(seconds=15)
    async def timekeeper(self):
        try:
            await self.check_games(int(clock.time()))
        except Exception:
            logger.exception("Jugar: error al repasar las partidas")  # El reloj sigue

    @timekeeper.before_loop
    async def before_timekeeper(self):
        await self.bot.wait_until_ready()

    # ---------- /jugar ----------

    @app_commands.command(name="jugar", description="Convoca a la gente de un juego, con una votación para ver quién va")
    @app_commands.guild_only()
    @app_commands.describe(rol="El juego: se menciona a todos los que tienen ese rol",
                           hora="Hora de España, p. ej. 22:30 (vacío = ahora)")
    async def jugar(self, interaction: discord.Interaction, rol: str, hora: Optional[str] = None):
        guild = interaction.guild

        async def refuse(message: str):
            await interaction.response.send_message(message, ephemeral=True, allowed_mentions=NO_MENTIONS)

        channel_id = get_channel_id(guild.id)
        channel = guild.get_channel(channel_id) if channel_id else None
        if channel is None:
            return await refuse(f"❌ Un admin tiene que elegir antes el canal con {tarjetas.cmd('setup-jugar')}.")
        if interaction.channel_id != channel.id:
            return await refuse(f"❌ Este comando se usa en {channel.mention}.")
        role = self._find_role(guild, rol)
        if role is None:
            return await refuse("❌ Ese rol no es de un juego: elígelo de la lista que sale al escribir. Un admin "
                                f"puede añadirlo con {tarjetas.cmd('setup-jugar')}.")
        local_now = datetime.now(SPAIN_TZ)
        moment = None
        if hora and hora.strip():
            moment = parse_time(hora, local_now)
            if moment is None:
                return await refuse("❌ No entiendo la hora. Escríbela como `22:30`, o déjala vacía si es para ahora.")
        now = int(clock.time())
        wait_until = last_call(guild.id, role.id) + COOLDOWN
        if now < wait_until and not interaction.user.guild_permissions.manage_guild:
            return await refuse(f"⏳ Ya se ha convocado a {role.mention} hace poco. Podrás volver a hacerlo "
                                f"<t:{wait_until}:R>.")

        # Se guarda antes de esperar a Discord: dos /jugar a la vez no pueden mencionar dos veces al rol
        game_id = create_game(guild.id, channel.id, role.id, role.name, interaction.user.id, now,
                              int(moment.timestamp()) if moment else None)
        try:
            await interaction.response.defer(ephemeral=True)
            game = get_game(game_id)
            message = await channel.send(view=game_card(game), allowed_mentions=role_mentions(game))
        except discord.HTTPException as e:
            delete_game(game_id)
            logger.warning(f"Jugar: no pude publicar la convocatoria en #{channel}: {e}")
            if interaction.response.is_done():
                await interaction.followup.send("❌ No he podido publicarla: revisa mis permisos en este canal.",
                                                ephemeral=True)
            return
        set_message(game_id, message.id)

        when = f"para {describe_time(moment, local_now)} (hora de España)" if moment else "para ahora"
        text = f"✅ Convocatoria publicada, {when}. Te he apuntado como Asisto."
        if not will_ping(role, channel):
            text += (f"\n⚠️ Pero la mención a {role.mention} no avisa a nadie: un admin tiene que dejar que el bot lo "
                     f"mencione (mira {tarjetas.cmd('setup-jugar')}).")
        await interaction.followup.send(text, ephemeral=True, allowed_mentions=NO_MENTIONS)

    @staticmethod
    def _find_role(guild: discord.Guild, text: str) -> Optional[discord.Role]:
        """El rol elegido de la lista (su ID) o escrito a mano (@mención o nombre), si es de un juego."""
        text = text.strip()
        digits = re.sub(r"^<@&(\d+)>$", r"\1", text)
        name = text.removeprefix("@").casefold()
        return next((role for role in game_roles(guild) if str(role.id) == digits or role.name.casefold() == name), None)

    @jugar.autocomplete("rol")
    async def _rol_options(self, interaction: discord.Interaction, current: str):
        text = current.strip().removeprefix("@").casefold()
        return [app_commands.Choice(name=role.name, value=str(role.id))
                for role in game_roles(interaction.guild) if text in role.name.casefold()][:25]

    @jugar.autocomplete("hora")
    async def _hora_options(self, interaction: discord.Interaction, current: str):
        """Enseña cómo se ha entendido la hora (si es hoy o mañana) antes de enviarla."""
        now = datetime.now(SPAIN_TZ)
        moment = parse_time(current, now)
        if moment is None:
            return []
        return [app_commands.Choice(name=describe_time(moment, now).capitalize(), value=f"{moment:%H:%M}")]

    # ---------- /setup-jugar ----------

    @app_commands.command(name="setup-jugar", description="Canal y roles de juegos de /jugar (solo admins)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(canal="Canal donde se usa /jugar (vacío = ver la configuración y elegir los roles)",
                           quitar="Desactiva /jugar (los roles elegidos se conservan)")
    async def setup_jugar(self, interaction: discord.Interaction,
                          canal: Optional[Union[discord.TextChannel, discord.VoiceChannel]] = None,
                          quitar: bool = False):
        guild = interaction.guild
        if quitar:
            set_channel_id(guild.id, None)
            return await interaction.response.send_message("✅ /jugar desactivado.", ephemeral=True)
        if canal is not None:
            perms = canal.permissions_for(guild.me)
            if not (perms.view_channel and perms.send_messages and perms.read_message_history):
                return await interaction.response.send_message(
                    f"⚠️ En {canal.mention} necesito **Ver canal**, **Enviar mensajes** y **Leer el historial**. "
                    f"Dame esos permisos y repite `/setup-jugar`.", ephemeral=True
                )
            set_channel_id(guild.id, canal.id)
        await interaction.response.send_message(view=config_card(guild), ephemeral=True, allowed_mentions=NO_MENTIONS)
