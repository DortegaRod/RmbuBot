"""
Palabra del día: el Wordle en español del server.

- Una palabra de 5 letras al día, la misma en todos los servidores; cambia a medianoche (hora de España).
- Cada persona juega en privado con /palabra: 6 intentos, las tildes no cuentan (la ñ sí).
- Al terminar, el bot publica sus cuadritos (sin letras) en el canal del juego. La primera fila
  va tapada: casi todos abren con la misma palabra y sus colores serían un intento gratis.
- A la hora configurada con /setup-palabra, el bot anuncia la nueva palabra con un botón «Jugar» (mencionando al rol
  elegido, si hay uno) y revela la de ayer.

Diccionario: lista de palabras de Letterpress (github.com/lorenbrichter/Words, dominio público CC0).
"""

import asyncio
import logging
import random
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import discord
from discord import app_commands
from discord.ext import commands, tasks
from discord.utils import escape_markdown

import db
import tarjetas
from tarjetas import NO_MENTIONS

logger = logging.getLogger(__name__)

try:
    from zoneinfo import ZoneInfo
    SPAIN_TZ = ZoneInfo("Europe/Madrid")
except Exception:  # Sistema sin zonas horarias y sin el paquete tzdata
    SPAIN_TZ = timezone.utc

WORD_LENGTH = 5
MAX_ATTEMPTS = 6
DEFAULT_HOUR = 10
DATA_DIR = Path(__file__).parent / "datos"

GREEN, YELLOW, GRAY, EMPTY = "🟩", "🟨", "⬛", "⬜"
HIDDEN = EMPTY  # Primera fila de los resultados publicados (tapada, como las filas vacías del tablero)

VALID_WORDS: set = set()  # Palabras aceptadas como intento (normalizadas: sin tildes)
ANSWERS: List[str] = []   # Posibles palabras del día, escritas con sus tildes

ALPHABET = "abcdefghijklmnñopqrstuvwxyz"
_ACCENTS = str.maketrans("áéíóúüàèìòùâêîôû", "aeiouuaeiouaeiou")


# ==========================================
# PALABRAS
# ==========================================

def normalize(word: str) -> str:
    """Minúsculas y sin tildes (la ñ se mantiene). Devuelve '' si no son 5 letras."""
    word = word.strip().lower().translate(_ACCENTS)
    return word if re.fullmatch(r"[a-zñ]{5}", word) else ""


def _read_word_file(name: str) -> List[str]:
    lines = (DATA_DIR / name).read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")]


def load_words() -> bool:
    """Carga el diccionario y las respuestas. Devuelve False si faltan los archivos."""
    try:
        valid = _read_word_file("palabras_validas.txt")
        answers = [word for word in _read_word_file("palabras_respuestas.txt") if normalize(word)]
    except OSError as e:
        logger.error(f"❌ Palabra del día desactivada: faltan las listas de palabras en {DATA_DIR} ({e})")
        return False

    VALID_WORDS.clear()
    VALID_WORDS.update(filter(None, map(normalize, valid)))
    VALID_WORDS.update(map(normalize, answers))  # Las respuestas siempre se pueden escribir
    ANSWERS[:] = answers
    if SPAIN_TZ is timezone.utc:
        logger.warning("⚠️ Sin zona horaria de España: la palabra cambiará a medianoche UTC (pip install tzdata)")
    logger.info(f"📊 Palabra del día: {len(ANSWERS)} respuestas posibles y {len(VALID_WORDS)} palabras válidas")
    return bool(ANSWERS)


def score(guess: str, answer: str) -> List[str]:
    """Colores de un intento, como en Wordle (resolviendo bien las letras repetidas)."""
    result = [GRAY] * WORD_LENGTH
    pending = Counter()
    for i, (g, a) in enumerate(zip(guess, answer)):
        if g == a:
            result[i] = GREEN
        else:
            pending[a] += 1
    for i, g in enumerate(guess):
        if result[i] != GREEN and pending[g] > 0:
            result[i] = YELLOW
            pending[g] -= 1
    return result


def today() -> date:
    """Fecha actual en España (el día de la palabra)."""
    return datetime.now(SPAIN_TZ).date()


# ==========================================
# BASE DE DATOS
# ==========================================

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS palabra_dia (
        fecha TEXT PRIMARY KEY,
        numero INTEGER NOT NULL,
        palabra TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS palabra_partidas (
        fecha TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        guild_id INTEGER,
        intentos TEXT NOT NULL DEFAULT '',
        terminada INTEGER NOT NULL DEFAULT 0,
        acertada INTEGER NOT NULL DEFAULT 0,
        actualizada TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (fecha, user_id)
    )""",
    """CREATE TABLE IF NOT EXISTS palabra_config (
        guild_id INTEGER PRIMARY KEY,
        channel_id INTEGER NOT NULL,
        hora INTEGER NOT NULL DEFAULT 10,
        ultimo_anuncio TEXT,
        role_id INTEGER
    )""",
)


def init_db():
    with db.get_db_connection() as conn:
        for sql in _SCHEMA:
            conn.execute(sql)
        # Bases de datos creadas antes de que existiera el rol del anuncio
        columns = {row[1] for row in conn.execute("PRAGMA table_info(palabra_config)")}
        if "role_id" not in columns:
            conn.execute("ALTER TABLE palabra_config ADD COLUMN role_id INTEGER")


@dataclass
class Game:
    """Partida de una persona en un día."""
    fecha: str
    user_id: int
    guild_id: Optional[int] = None
    guesses: List[str] = field(default_factory=list)
    finished: bool = False
    won: bool = False
    updated_at: str = ""


@dataclass
class GameConfig:
    guild_id: int
    channel_id: int
    hora: int
    ultimo_anuncio: Optional[str]
    role_id: Optional[int] = None  # Rol al que se menciona en el anuncio diario


def find_word(day: date) -> Optional[Tuple[int, str]]:
    """(número, palabra) de un día, si ya se eligió."""
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT numero, palabra FROM palabra_dia WHERE fecha = ?", (day.isoformat(),)).fetchone()
    return (row["numero"], row["palabra"]) if row else None


def get_word(day: date) -> Tuple[int, str]:
    """(número, palabra) del día. La primera vez se elige al azar, sin repetir las usadas antes."""
    fecha = day.isoformat()
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT numero, palabra FROM palabra_dia WHERE fecha = ?", (fecha,)).fetchone()
        if row:
            return row["numero"], row["palabra"]
        recent = conn.execute("SELECT palabra FROM palabra_dia ORDER BY fecha DESC LIMIT ?", (len(ANSWERS) - 1,))
        used = {normalize(r["palabra"]) for r in recent}
        word = random.choice([w for w in ANSWERS if normalize(w) not in used] or ANSWERS)
        numero = conn.execute("SELECT COALESCE(MAX(numero), 0) + 1 FROM palabra_dia").fetchone()[0]
        conn.execute("INSERT OR IGNORE INTO palabra_dia (fecha, numero, palabra) VALUES (?, ?, ?)",
                     (fecha, numero, word))
        row = conn.execute("SELECT numero, palabra FROM palabra_dia WHERE fecha = ?", (fecha,)).fetchone()
    return row["numero"], row["palabra"]


def _row_to_game(row) -> Game:
    return Game(row["fecha"], row["user_id"], row["guild_id"], [g for g in row["intentos"].split(",") if g],
                bool(row["terminada"]), bool(row["acertada"]), row["actualizada"] or "")


def load_game(day: date, user_id: int) -> Game:
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT * FROM palabra_partidas WHERE fecha = ? AND user_id = ?",
                           (day.isoformat(), user_id)).fetchone()
    return _row_to_game(row) if row else Game(day.isoformat(), user_id)


def save_game(game: Game):
    with db.get_db_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO palabra_partidas "
            "(fecha, user_id, guild_id, intentos, terminada, acertada, actualizada) "
            "VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
            (game.fecha, game.user_id, game.guild_id, ",".join(game.guesses), int(game.finished), int(game.won))
        )


def finished_games_on(day: date, guild_id: int) -> List[Game]:
    """Partidas terminadas un día en un servidor: primero los aciertos con menos intentos."""
    with db.get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM palabra_partidas WHERE fecha = ? AND guild_id = ? AND terminada = 1",
                            (day.isoformat(), guild_id)).fetchall()
    return sorted(map(_row_to_game, rows), key=lambda g: (not g.won, len(g.guesses), g.updated_at))


def user_results(user_id: int) -> Dict[date, Tuple[bool, int]]:
    """fecha -> (acertada, nº de intentos) de todas las partidas terminadas de alguien."""
    with db.get_db_connection() as conn:
        rows = conn.execute("SELECT fecha, acertada, intentos FROM palabra_partidas "
                            "WHERE user_id = ? AND terminada = 1", (user_id,)).fetchall()
    return {date.fromisoformat(r["fecha"]): (bool(r["acertada"]), len([g for g in r["intentos"].split(",") if g]))
            for r in rows}


def _row_to_config(row) -> GameConfig:
    return GameConfig(row["guild_id"], row["channel_id"], row["hora"], row["ultimo_anuncio"], row["role_id"])


def get_config(guild_id: int) -> Optional[GameConfig]:
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT * FROM palabra_config WHERE guild_id = ?", (guild_id,)).fetchone()
    return _row_to_config(row) if row else None


def all_configs() -> List[GameConfig]:
    with db.get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM palabra_config").fetchall()
    return [_row_to_config(r) for r in rows]


def set_config(guild_id: int, channel_id: int, hora: int):
    with db.get_db_connection() as conn:
        conn.execute(
            "INSERT INTO palabra_config (guild_id, channel_id, hora) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, hora = excluded.hora",
            (guild_id, channel_id, hora)
        )


def set_role(guild_id: int, role_id: Optional[int]):
    """Rol al que mencionar en el anuncio diario (None = no mencionar a nadie)."""
    with db.get_db_connection() as conn:
        conn.execute("UPDATE palabra_config SET role_id = ? WHERE guild_id = ?", (role_id, guild_id))


def clear_config(guild_id: int):
    with db.get_db_connection() as conn:
        conn.execute("DELETE FROM palabra_config WHERE guild_id = ?", (guild_id,))


def mark_announced(guild_id: int, fecha: str):
    with db.get_db_connection() as conn:
        conn.execute("UPDATE palabra_config SET ultimo_anuncio = ? WHERE guild_id = ?", (fecha, guild_id))


# ==========================================
# ESTADÍSTICAS
# ==========================================

@dataclass
class Stats:
    played: int
    wins: int
    current_streak: int
    best_streak: int
    distribution: Counter


def compute_stats(results: Dict[date, Tuple[bool, int]], day: date) -> Stats:
    """Estadísticas y rachas (días seguidos acertando). Una racha sigue viva hasta que acaba el día."""
    day_to_check = day if day in results else day - timedelta(days=1)
    current = 0
    while results.get(day_to_check, (False, 0))[0]:
        current += 1
        day_to_check -= timedelta(days=1)

    best = run = 0
    previous_win: Optional[date] = None
    for d in sorted(results):
        if results[d][0]:
            run = run + 1 if previous_win == d - timedelta(days=1) else 1
            previous_win = d
            best = max(best, run)
        else:
            run, previous_win = 0, None

    wins = [attempts for won, attempts in results.values() if won]
    return Stats(len(results), len(wins), current, best, Counter(wins))


# ==========================================
# MENSAJES
# ==========================================

def _public_grid(game: Game, answer: str) -> str:
    """
    Cuadritos que se publican, con la primera fila tapada: casi todos abren con la misma palabra,
    y ver sus colores le daría a quien aún no ha jugado un intento gratis.
    """
    rows = [HIDDEN * WORD_LENGTH] + ["".join(score(guess, answer)) for guess in game.guesses[1:]]
    return "\n".join(rows)


def _next_word_at() -> int:
    """Cuándo sale la palabra siguiente (medianoche en España), como marca de tiempo para Discord."""
    now = datetime.now(SPAIN_TZ)
    midnight = datetime.combine(now.date() + timedelta(days=1), time(0), tzinfo=SPAIN_TZ)
    return int(midnight.timestamp())


def _letters_summary(guesses: List[str], answer: str) -> str:
    """Qué letras están, cuáles están descartadas y cuáles faltan por probar (lo que en Wordle es el teclado de colores)."""
    rank = {GRAY: 0, YELLOW: 1, GREEN: 2}
    best: Dict[str, str] = {}
    for guess in guesses:
        for letter, color in zip(guess, score(guess, answer)):
            if rank[color] > rank.get(best.get(letter), -1):
                best[letter] = color
    present = " ".join(sorted(letter.upper() for letter, color in best.items() if color != GRAY))
    absent = " ".join(sorted(letter.upper() for letter, color in best.items() if color == GRAY))
    lines = []
    if present:
        lines.append(f"✅ Están: **{present}**")
    if absent:
        lines.append(f"❌ No están: {absent}")
    if best:
        untried = " ".join(letter.upper() for letter in ALPHABET if letter not in best)
        lines.append(f"❔ Sin probar: {untried}")
    return "\n".join(lines)


def board_card(numero: int, answer_display: str, game: Game, fecha: str, notice: Optional[str] = None,
               published_in: Optional[str] = None) -> tarjetas.Card:
    """Tablero privado de quien juega, con el botón para escribir la siguiente palabra."""
    answer = normalize(answer_display)
    rows = [f"{''.join(score(guess, answer))}  `{' '.join(guess.upper())}`" for guess in game.guesses]
    if not game.finished:
        rows += [EMPTY * WORD_LENGTH] * (MAX_ATTEMPTS - len(game.guesses))

    colour = discord.Colour.green() if game.won else discord.Colour.red() if game.finished else tarjetas.INFO
    card = tarjetas.Card(colour)
    card.text(f"## 📊 Palabra del día #{numero}")
    if notice:
        card.text(f"⚠️ {notice}")
    if not game.guesses:
        card.text(f"Adivina la palabra de **{WORD_LENGTH} letras** en **{MAX_ATTEMPTS} intentos**.\n"
                  f"{GREEN} en su sitio · {YELLOW} está en otro sitio · {GRAY} no está")
        card.note("Las tildes no cuentan (la Ñ sí).")
    card.text("\n".join(rows))

    if game.won:
        status = f"🎉 **¡Acertaste en {len(game.guesses)}/{MAX_ATTEMPTS}!**"
    elif game.finished:
        status = f"💀 Se acabaron los intentos. La palabra era **{answer_display.upper()}**."
    else:
        left = MAX_ATTEMPTS - len(game.guesses)
        status = "Te queda **1** intento." if left == 1 else f"Te quedan **{left}** intentos."
    card.text(status)

    if game.finished:
        notes = ([f"Tu resultado se ha publicado en {published_in}, con la primera fila tapada para no dar pistas."]
                 if published_in else [])
        notes.append(f"⏳ Nueva palabra <t:{_next_word_at()}:R>")
        card.note("\n".join(notes))
    else:
        letters = _letters_summary(game.guesses, answer)
        if letters:
            card.separator()
            card.text(letters)
        card.buttons(GuessButton(fecha))
    return card


def stats_card(member: discord.abc.User, stats: Stats) -> tarjetas.Card:
    win_rate = f"{round(100 * stats.wins / stats.played)} %" if stats.played else "—"
    card = tarjetas.Card(tarjetas.WORDLE)
    card.section(f"## 📊 {escape_markdown(member.display_name)}\n"
                 f"**{stats.played}** jugadas · **{win_rate}** de aciertos\n"
                 f"🔥 Racha de **{stats.current_streak}** · la mejor, **{stats.best_streak}**",
                 member.display_avatar.url, f"Avatar de {member.display_name}")
    card.separator()
    peak = max(stats.distribution.values(), default=0)
    bars = []
    for attempts in range(1, MAX_ATTEMPTS + 1):
        count = stats.distribution.get(attempts, 0)
        bar = "█" * max(1 if count else 0, round(12 * count / peak) if peak else 0)
        bars.append(f"`{attempts}` {bar} {count}")
    card.text("**Aciertos por número de intentos**\n" + "\n".join(bars))
    return card


def announcement_card(guild: discord.Guild, day: date, role: Optional[discord.Role] = None) -> tarjetas.Card:
    """Anuncio diario: la palabra nueva, los resultados de la de ayer en este servidor y el botón para jugar."""
    numero, _ = get_word(day)
    card = tarjetas.Card(tarjetas.WORDLE)
    # La mención va dentro de la tarjeta: avisa igual que en un mensaje normal
    mention = f"{role.mention}\n" if role else ""
    card.text(f"{mention}## 📊 Palabra del día #{numero}\n"
              f"¡Nueva palabra! Pulsa **Jugar** o usa {tarjetas.cmd('palabra')}: tus letras solo las ves tú.")
    yesterday = day - timedelta(days=1)
    previous = find_word(yesterday)
    if previous:
        prev_numero, prev_word = previous
        games = finished_games_on(yesterday, guild.id)
        winners = [g for g in games if g.won]
        lines = [f"### Ayer (#{prev_numero})", f"Era **{prev_word.upper()}**"]
        if games:
            lines.append(f"👥 {len(games)} {'jugó' if len(games) == 1 else 'jugaron'} · "
                         f"✅ {len(winners)} la {'sacó' if len(winners) == 1 else 'sacaron'}")
            podium = [f"{medal} <@{g.user_id}> {len(g.guesses)}/{MAX_ATTEMPTS}" for medal, g in zip("🥇🥈🥉", winners)]
            if podium:
                lines.append(" · ".join(podium))
        else:
            lines.append("Nadie la jugó 😢")
        card.separator()
        card.text("\n".join(lines))
    card.note("Nueva palabra cada día a medianoche (hora de España)")
    card.buttons(PlayButton())
    return card


# ==========================================
# INTERACCIÓN: BOTÓN, VENTANA Y PUBLICACIÓN
# ==========================================

_locks: Dict[int, asyncio.Lock] = {}


def _results_channel(interaction: discord.Interaction) -> Optional[discord.abc.Messageable]:
    """Canal del juego; si no hay, el canal de comandos de /setup; si no, donde se jugó."""
    guild = interaction.guild
    candidates = []
    config = get_config(guild.id)
    if config:
        candidates.append(guild.get_channel(config.channel_id))
    command_channel = db.get_music_channel(guild.id)
    if command_channel:
        candidates.append(guild.get_channel(command_channel))
    candidates.append(interaction.channel)
    for channel in candidates:
        permissions_for = getattr(channel, "permissions_for", None)
        if permissions_for and permissions_for(guild.me).send_messages:
            return channel
    return None


async def _publish_result(interaction: discord.Interaction, channel, numero: int, answer: str, game: Game):
    streak = compute_stats(user_results(game.user_id), today()).current_streak
    if game.won:
        head = f"{interaction.user.mention} ha resuelto la palabra **#{numero}** en **{len(game.guesses)}/{MAX_ATTEMPTS}**"
    else:
        head = f"{interaction.user.mention} no ha sacado la palabra **#{numero}** (X/{MAX_ATTEMPTS}) 💀"
    if streak >= 2:
        head += f"  🔥 racha {streak}"
    try:
        await channel.send(f"{head}\n{_public_grid(game, answer)}", allowed_mentions=NO_MENTIONS)
    except discord.HTTPException as e:
        logger.warning(f"No pude publicar el resultado de la palabra del día: {e}")


async def open_board(interaction: discord.Interaction):
    """Abre el tablero de hoy de quien lo pide, solo para esa persona (/palabra y botón «Jugar»)."""
    if not ANSWERS:
        return await interaction.response.send_message(
            "⚠️ La palabra del día no está disponible: faltan las listas de palabras (carpeta datos/).",
            ephemeral=True
        )
    day = today()
    numero, answer_display = get_word(day)
    game = load_game(day, interaction.user.id)
    await interaction.response.send_message(view=board_card(numero, answer_display, game, day.isoformat()),
                                            ephemeral=True, allowed_mentions=NO_MENTIONS)


async def submit_guess(interaction: discord.Interaction, fecha: str, raw: str):
    """Procesa un intento escrito en la ventana y actualiza el tablero privado."""
    day = today()
    if fecha != day.isoformat():
        return await interaction.response.send_message(
            f"⏰ Ha cambiado el día mientras jugabas. Usa {tarjetas.cmd('palabra')} para la palabra nueva.",
            ephemeral=True
        )

    async with _locks.setdefault(interaction.user.id, asyncio.Lock()):
        numero, answer_display = get_word(day)
        answer = normalize(answer_display)
        game = load_game(day, interaction.user.id)
        notice = None
        just_finished = False
        if game.finished:
            notice = "Ya has terminado la palabra de hoy."
        else:
            guess = normalize(raw)
            if not guess:
                notice = "Escribe una palabra de 5 letras (sin números ni símbolos)."
            elif guess != answer and guess not in VALID_WORDS:
                notice = f"**{escape_markdown(raw.strip().upper())}** no está en el diccionario."
            elif guess in game.guesses:
                notice = f"Ya has probado **{guess.upper()}**."
            else:
                game.guesses.append(guess)
                game.guild_id = interaction.guild_id
                game.won = guess == answer
                game.finished = game.won or len(game.guesses) >= MAX_ATTEMPTS
                just_finished = game.finished
                save_game(game)

        channel = _results_channel(interaction) if just_finished else None
        await tarjetas.update(
            interaction, board_card(numero, answer_display, game, fecha, notice, channel.mention if channel else None)
        )
        if channel is not None:
            await _publish_result(interaction, channel, numero, answer, game)


class GuessModal(discord.ui.Modal, title="📊 Palabra del día"):
    guess = discord.ui.TextInput(label="Tu palabra de 5 letras", min_length=5, max_length=5,
                                 placeholder="Ej.: perro (las tildes no cuentan)")

    def __init__(self, fecha: str):
        super().__init__()
        self.fecha = fecha

    async def on_submit(self, interaction: discord.Interaction):
        await submit_guess(interaction, self.fecha, self.guess.value)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        logger.error("Error en la palabra del día", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("❌ Algo ha fallado. Prueba otra vez con /palabra.", ephemeral=True)


class GuessButton(discord.ui.DynamicItem[discord.ui.Button], template=r"reimbou:palabra:(?P<fecha>\d{4}-\d{2}-\d{2})"):
    """Botón que abre la ventana para escribir. Funciona aunque el bot se haya reiniciado."""

    def __init__(self, fecha: str):
        super().__init__(discord.ui.Button(label="Escribir palabra", emoji="✏️", style=discord.ButtonStyle.success,
                                           custom_id=f"reimbou:palabra:{fecha}"))
        self.fecha = fecha

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(match["fecha"])

    async def callback(self, interaction: discord.Interaction):
        await tarjetas.run_safely(interaction, self._open_modal)

    async def _open_modal(self, interaction: discord.Interaction):
        day = today()
        if self.fecha != day.isoformat():
            return await interaction.response.send_message(
                f"⏰ Esa palabra ya no está en juego. Usa {tarjetas.cmd('palabra')} para la de hoy.", ephemeral=True
            )
        game = load_game(day, interaction.user.id)
        if game.finished:
            numero, answer_display = get_word(day)
            return await tarjetas.update(interaction, board_card(numero, answer_display, game, self.fecha))
        await interaction.response.send_modal(GuessModal(self.fecha))


class PlayButton(discord.ui.DynamicItem[discord.ui.Button], template=r"reimbou:palabra:jugar"):
    """Botón «Jugar» del anuncio diario: abre el tablero de hoy de quien lo pulsa (como /palabra)."""

    def __init__(self):
        super().__init__(discord.ui.Button(label="Jugar", emoji="📊", style=discord.ButtonStyle.success,
                                           custom_id="reimbou:palabra:jugar"))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        await tarjetas.run_safely(interaction, open_board)


# ==========================================
# COMANDOS Y ANUNCIO DIARIO
# ==========================================

class PalabraCog(commands.Cog):
    """Comandos /palabra, /palabra-stats y /setup-palabra, y el anuncio diario."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        init_db()
        load_words()
        self.bot.add_dynamic_items(GuessButton, PlayButton)
        self.announcer.start()

    async def cog_unload(self):
        self.announcer.cancel()

    @app_commands.command(name="palabra", description="Juega a la palabra del día (Wordle en español)")
    @app_commands.guild_only()
    async def palabra(self, interaction: discord.Interaction):
        await open_board(interaction)

    @app_commands.command(name="palabra-stats", description="Estadísticas y rachas de la palabra del día")
    @app_commands.guild_only()
    @app_commands.describe(usuario="De quién ver las estadísticas (por defecto, las tuyas)")
    async def palabra_stats(self, interaction: discord.Interaction, usuario: Optional[discord.Member] = None):
        member = usuario or interaction.user
        stats = compute_stats(user_results(member.id), today())
        if stats.played == 0:
            who = "Aún no has" if member == interaction.user else f"{member.display_name} aún no ha"
            return await interaction.response.send_message(
                f"📊 {who} terminado ninguna palabra del día. ¡Prueba con {tarjetas.cmd('palabra')}!", ephemeral=True
            )
        await interaction.response.send_message(view=stats_card(member, stats), allowed_mentions=NO_MENTIONS)

    @app_commands.command(name="setup-palabra", description="Canal, hora y rol del anuncio diario de la palabra (solo admins)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(
        canal="Canal del juego: anuncio diario y resultados (vacío = ver la configuración)",
        hora="Hora del anuncio diario, de 0 a 23 (hora de España). Por defecto, las 10",
        rol="Rol al que avisar (mencionar) en cada anuncio diario",
        quitar_rol="Deja de mencionar a un rol en el anuncio",
        quitar="Desactiva el anuncio diario (/palabra sigue funcionando)",
    )
    async def setup_palabra(
            self,
            interaction: discord.Interaction,
            canal: Optional[Union[discord.TextChannel, discord.VoiceChannel]] = None,
            hora: Optional[app_commands.Range[int, 0, 23]] = None,
            rol: Optional[discord.Role] = None,
            quitar_rol: bool = False,
            quitar: bool = False
    ):
        if quitar:
            clear_config(interaction.guild_id)
            return await interaction.response.send_message(
                "✅ Anuncio diario desactivado. **/palabra** sigue funcionando."
            )

        config = get_config(interaction.guild_id)
        if canal is None and hora is None and rol is None and not quitar_rol:
            if config:
                aviso = f", avisando a <@&{config.role_id}>" if config.role_id else ", sin avisar a ningún rol"
                status = f"Se anuncia a las **{config.hora:02d}:00** en <#{config.channel_id}>{aviso}."
            else:
                status = "No hay anuncio diario configurado."
            card = tarjetas.Card(tarjetas.WORDLE).text(f"### ⚙️ Palabra del día\n{status}")
            card.note("Cámbialo con /setup-palabra canal:#canal hora:10 rol:@rol · quitar_rol:True para no avisar "
                      "a nadie · quitar:True para desactivarlo.")
            return await interaction.response.send_message(view=card, ephemeral=True, allowed_mentions=NO_MENTIONS)

        channel = canal or (interaction.guild.get_channel(config.channel_id) if config else None)
        if channel is None:
            return await interaction.response.send_message(
                "❌ Indica el canal del juego: `/setup-palabra canal:#canal`.", ephemeral=True
            )
        if rol is not None and (rol.is_default() or rol.managed):
            return await interaction.response.send_message(
                "❌ Elige un rol normal: ni @everyone ni el rol propio de un bot.", ephemeral=True
            )
        perms = channel.permissions_for(interaction.guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            return await interaction.response.send_message(
                f"⚠️ No puedo escribir bien en {channel.mention}: necesito **Ver canal**, **Enviar mensajes** "
                f"e **Insertar enlaces** ahí. Dame esos permisos y repite `/setup-palabra`.", ephemeral=True
            )

        new_hour = hora if hora is not None else (config.hora if config else DEFAULT_HOUR)
        set_config(interaction.guild_id, channel.id, new_hour)
        if rol is not None:
            set_role(interaction.guild_id, rol.id)
        elif quitar_rol:
            set_role(interaction.guild_id, None)
        role_id = get_config(interaction.guild_id).role_id
        role = interaction.guild.get_role(role_id) if role_id else None

        message = f"✅ La palabra del día se anunciará cada día a las **{new_hour:02d}:00** en {channel.mention}"
        message += f", avisando a {role.mention}." if role else "."
        message += "\nLos resultados de cada uno también se publicarán ahí."
        if role and not (role.mentionable or perms.mention_everyone):
            message += (f"\n⚠️ Ahora mismo la mención **no avisaría**: en Ajustes del servidor → Roles → "
                        f"**{escape_markdown(role.name)}**, activa «Permitir que cualquiera @mencione este rol» "
                        f"(o dale al bot el permiso «Mencionar @everyone, @here y todos los roles»).")
        # Sin avisar a nadie al configurarlo: la mención de verdad solo sale en el anuncio diario
        await interaction.response.send_message(message, allowed_mentions=NO_MENTIONS)

    @tasks.loop(minutes=1)
    async def announcer(self):
        """Publica el anuncio diario en cada servidor configurado (una vez al día, a partir de su hora)."""
        if not ANSWERS:
            return
        try:
            now = datetime.now(SPAIN_TZ)
            fecha = now.date().isoformat()
            for config in all_configs():
                if config.ultimo_anuncio == fecha or now.hour < config.hora:
                    continue
                mark_announced(config.guild_id, fecha)  # Antes de enviar: nunca se publica dos veces
                guild = self.bot.get_guild(config.guild_id)
                channel = guild.get_channel(config.channel_id) if guild else None
                if channel is None:
                    logger.warning(f"Palabra del día: no encuentro el canal {config.channel_id} del servidor {config.guild_id}")
                    continue
                role = guild.get_role(config.role_id) if config.role_id else None
                if config.role_id and role is None:
                    logger.warning(f"Palabra del día: el rol {config.role_id} ya no existe en el servidor {config.guild_id}")
                try:
                    await channel.send(
                        view=announcement_card(guild, now.date(), role),
                        allowed_mentions=(discord.AllowedMentions(everyone=False, users=False, roles=[role])
                                          if role else NO_MENTIONS),
                    )
                except discord.HTTPException as e:
                    logger.warning(f"No pude publicar el anuncio de la palabra del día en #{channel}: {e}")
        except Exception:
            logger.exception("Error en el anuncio diario de la palabra del día")  # El bucle sigue funcionando

    @announcer.before_loop
    async def before_announcer(self):
        await self.bot.wait_until_ready()
