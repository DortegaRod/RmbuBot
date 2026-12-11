"""
Music quiz: el bot pone fragmentos de canciones en el canal de voz y hay que adivinarlas escribiendo.

- Se juega en el canal del quiz, que elige un admin con /setup-quiz (no es el de la música).
- /quiz categoria playlist rondas duracion: el bot entra en el canal de voz de quien lo empieza. En cada ronda
  suena un fragmento (30 s, o lo que diga `duracion`); el primero que escribe el título gana un punto, y el
  primero que escribe el artista, otro (vale con una errata pequeña, sin tildes, y dentro de una frase). La
  ronda acaba al acertarse las dos cosas, al acabarse el tiempo o al saltarla, y se enseña la respuesta.
- Sin `rondas`, la partida no tiene límite: sigue hasta que se vacía el canal de voz, alguien la para o pasan
  unas rondas sin que nadie escriba.
- Cada ronda tiene un botón «Saltar»: se salta cuando lo pulsan todos los que han escrito en la partida y
  siguen en el canal de voz (si aún no ha escrito nadie, basta con uno).
- Al acabar sale el podio y los puntos se suman al ranking del quiz del servidor (/quiz-ranking), por
  persona (con sus cuentas vinculadas).
- La voz del bot es una: no se puede empezar un quiz con música sonando, ni poner música durante un quiz.
- /quiz-parar lo para quien lo empezó o un moderador (los puntos de lo jugado cuentan). También se para
  si el canal de voz se queda sin nadie o sacan al bot.
- Sin categoría, una mezcla. Con un enlace a una playlist de Spotify, YouTube o Deezer, sus canciones.
- De dónde salen las canciones y cómo se comprueban las respuestas: quiz_canciones.py (las de una
  playlist, quiz_playlists.py).
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Dict, List, Optional, Set, Tuple, Union

import discord
from discord import app_commands, ui
from discord.ext import commands
from discord.utils import escape_markdown

import cuentas
import db
import music
import quiz_canciones as qc
import quiz_playlists
import tarjetas
from config import DEFAULT_VOLUME
from music import music_manager
from tarjetas import NO_MENTIONS

logger = logging.getLogger(__name__)

# Valores de ajuste (provisionales)
ROUND_SECONDS = 30       # Lo que dura cada ronda por defecto (los fragmentos de Deezer duran 30 s)
MIN_SECONDS = 5          # Lo mínimo que se puede pedir con `duracion`
REVEAL_SECONDS = 6.0     # Pausa tras enseñar la respuesta, antes de la ronda siguiente
START_DELAY = 5.0        # Segundos entre el anuncio y la primera ronda
DEFAULT_ROUNDS = 10
MIN_ROUNDS, MAX_ROUNDS = 3, 20
UNLIMITED = 0            # «rounds» de una partida sin límite
IDLE_ROUNDS = 5          # Sin límite: se para tras estas rondas seguidas sin que nadie escriba
REFILL_ROUNDS = 10       # Sin límite: cuántas rondas más se piden cuando se acaba el montón
MIN_TRACKS = 3           # Canciones mínimas para poder jugar una categoría
TITLE_POINTS = 1
TITLE_START_POINTS = 0.5  # Por el principio del título («Persona» de «Persona 4»); el resto, a quien lo complete
ARTIST_POINTS = 1
RANKING_PAGE_SIZE = 10
SCOREBOARD_SIZE = 5      # Puestos del marcador que salen tras cada ronda
COLOUR = discord.Colour.magenta()
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}
# Cómo se llama cada cosa según lo que se adivina:
# (título, artista, emoji del título, emoji del artista, medio punto, pregunta)
WORDS = {
    qc.SONG: ("título", "artista", "🎯", "🎤", "el principio del **título**",
              "¿Qué canción suena? Escribe el título o el artista."),
    qc.GAME: ("juego", "canción", "🎮", "🎵", "medio **juego** (la saga)",
              "¿De qué juego es y cómo se llama la canción?"),
}
PREVIEW_BEFORE = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"


# ==========================================
# BASE DE DATOS
# ==========================================

def init_db():
    with db.get_db_connection() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS quiz_config (guild_id INTEGER PRIMARY KEY, channel_id INTEGER)")
        conn.execute("""CREATE TABLE IF NOT EXISTS quiz_puntos (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            puntos INTEGER NOT NULL DEFAULT 0,
            partidas INTEGER NOT NULL DEFAULT 0,
            victorias INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )""")


def load_channel(guild_id: int) -> Optional[int]:
    with db.get_db_connection() as conn:
        row = conn.execute("SELECT channel_id FROM quiz_config WHERE guild_id = ?", (guild_id,)).fetchone()
    return row[0] if row else None


def save_channel(guild_id: int, channel_id: Optional[int]):
    with db.get_db_connection() as conn:
        if channel_id is None:
            conn.execute("DELETE FROM quiz_config WHERE guild_id = ?", (guild_id,))
        else:
            conn.execute("INSERT OR REPLACE INTO quiz_config (guild_id, channel_id) VALUES (?, ?)",
                         (guild_id, channel_id))


def points_text(points: float) -> str:
    """10 -> «10», 10.5 -> «10,5»."""
    return f"{points:g}".replace(".", ",")


def save_results(guild_id: int, scores: Dict[int, float], winners: List[int]):
    """Suma una partida: sus puntos a cada uno, y una victoria a los que acabaron primeros."""
    with db.get_db_connection() as conn:
        for user_id, points in scores.items():
            conn.execute("INSERT INTO quiz_puntos (guild_id, user_id, puntos, partidas, victorias) "
                         "VALUES (?, ?, ?, 1, ?) ON CONFLICT (guild_id, user_id) DO UPDATE SET "
                         "puntos = puntos + excluded.puntos, partidas = partidas + 1, "
                         "victorias = victorias + excluded.victorias",
                         (guild_id, user_id, points, 1 if user_id in winners else 0))


def load_ranking(guild_id: int) -> List[Tuple[int, int, int, int]]:
    """(persona, puntos, victorias, partidas), de más a menos puntos."""
    with db.get_db_connection() as conn:
        rows = conn.execute("SELECT user_id, puntos, victorias, partidas FROM quiz_puntos WHERE guild_id = ? "
                            "ORDER BY puntos DESC, victorias DESC, user_id", (guild_id,)).fetchall()
    return [tuple(row) for row in rows]


# ==========================================
# LA PARTIDA
# ==========================================

@dataclass
class Round:
    number: int
    track: qc.QuizTrack
    title_by: Optional[int] = None
    title_start_by: Optional[int] = None  # Quien acertó solo el principio del título (medio punto)
    artist_by: Optional[int] = None
    done: asyncio.Event = field(default_factory=asyncio.Event)
    skip_votes: Set[int] = field(default_factory=set)  # Quienes pulsaron «Saltar»
    skipped: bool = False
    message: Optional[discord.Message] = None  # El mensaje de la ronda (para quitarle el botón al acabar)

    def finished(self) -> bool:
        return self.title_by is not None and (self.artist_by is not None or not self.track.artists)


@dataclass
class Game:
    guild: discord.Guild
    channel: discord.abc.Messageable
    voice: discord.VoiceClient
    category: str
    rounds: int
    starter_id: int
    pool: List[qc.QuizTrack]
    scores: Dict[int, float] = field(default_factory=dict)
    current: Optional[Round] = None
    stopped: Optional[str] = None  # Por qué se paró antes de tiempo
    index: int = 0
    pending: Optional[Tuple[qc.QuizTrack, asyncio.Task]] = None
    task: Optional[asyncio.Task] = None
    playlist_name: Optional[str] = None  # Si se juega con una playlist pegada en /quiz
    # Sin límite: de dónde salen más canciones cuando se acaba el montón
    refill: Optional[Callable[[], Awaitable[List[qc.QuizTrack]]]] = None
    played: Set[str] = field(default_factory=set)  # Las que ya sonaron (para no repetirlas al rellenar)
    last_activity: int = 0  # Última ronda en la que alguien escribió en el canal del quiz
    seconds: float = field(default_factory=lambda: ROUND_SECONDS)  # Lo que suena cada ronda
    players: Set[int] = field(default_factory=set)  # Quienes han escrito en alguna ronda

    def skip_needed(self) -> Set[int]:
        """Quienes tienen que pulsar «Saltar»: los que han escrito en la partida y siguen en el canal de voz."""
        listening = {member.id for member in game_listeners(self)}
        return self.players & listening

    def add_skip_vote(self, user_id: int) -> bool:
        """Cuenta el voto de saltar la ronda en curso. True si con él ya se salta."""
        current = self.current
        current.skip_votes.add(user_id)
        if self.skip_needed() <= current.skip_votes:
            current.skipped = True
            current.done.set()
        return current.skipped

    @property
    def category_name(self) -> str:
        return self.playlist_name or qc.CATEGORIES[self.category][0]

    @property
    def unlimited(self) -> bool:
        return self.rounds == UNLIMITED

    def more_rounds(self, number: int) -> bool:
        return self.unlimited or number < self.rounds

    async def _refill(self) -> bool:
        """Sin límite: añade al montón canciones que aún no han sonado (si ya sonaron todas, vuelven a valer)."""
        try:
            fresh = await self.refill()
        except Exception as e:
            logger.warning(f"🎯 Quiz: no pude pedir más canciones ({e})")
            return False
        unplayed = [track for track in fresh if _key(track) not in self.played]
        if not unplayed:
            self.played.clear()
            unplayed = fresh
        self.pool.extend(unplayed)
        self.queue_next()
        return self.pending is not None

    def queue_next(self):
        """Empieza a preparar la siguiente canción del montón (mientras suena la actual)."""
        self.pending = None
        if self.index < len(self.pool):
            track = self.pool[self.index]
            self.index += 1
            self.pending = (track, asyncio.create_task(qc.prepare(track)))

    async def next_track(self) -> Optional[qc.QuizTrack]:
        """La siguiente canción lista para sonar; las que no cargan se saltan. None si no quedan."""
        while self.pending is not None or (self.refill is not None and await self._refill()):
            track, task = self.pending
            try:
                ready = await task
            except Exception:
                logger.exception(f"🎯 Quiz: no pude preparar «{track.title}»")
                ready = False
            self.queue_next()
            if ready:
                self.played.add(_key(track))
                return track
        return None

    def award(self, user_id: int, points: float):
        self.scores[user_id] = self.scores.get(user_id, 0) + points

    def standings(self) -> List[Tuple[int, float]]:
        return sorted(self.scores.items(), key=lambda item: -item[1])


def game_listeners(game: Game) -> List[discord.Member]:
    channel = game.voice.channel
    return [member for member in (channel.members if channel else []) if not member.bot]


def _key(track: qc.QuizTrack) -> str:
    return qc.normalize(track.title) + "|" + qc.normalize(" ".join(track.artists))


def _ranked(standings: List[Tuple[int, float]]) -> List[str]:
    return [f"{MEDALS.get(n, f'`{n}.`')} <@{user_id}> · **{points_text(points)}**" for n, (user_id, points) in enumerate(standings, 1)]


def rounds_text(game: Game) -> str:
    if game.unlimited:
        return (f"**Rondas sin límite** (hasta que se vacíe el canal de voz, alguien lo pare o pasen "
                f"{IDLE_ROUNDS} rondas sin que nadie escriba),")
    return f"**{game.rounds} rondas**"


def start_card(game: Game) -> tarjetas.Card:
    card = tarjetas.Card(COLOUR)
    if game.category == qc.GAMES:
        what = ("de qué juego es lo que suene y cómo se llama la canción: el primero que acierta cada cosa gana un "
                "punto (la saga, «Zelda» de «Ocarina of Time», da medio, y el nombre entero, el otro medio)")
    else:
        what = ("el título o el artista de lo que suene: el primero que acierta cada cosa gana un punto "
                "(el principio del título, «Persona» de «Persona 4», da medio)")
    card.text(f"## 🎯 Music quiz · {game.category_name}\n"
              f"{rounds_text(game)} de {game.seconds} s en {game.voice.channel.mention}. Escribe aquí {what}.")
    card.note(f"Empieza en {START_DELAY:.0f} segundos · vale sin tildes y con alguna errata · una ronda se salta "
              f"si pulsan «Saltar» todos los que están jugando · se para con {tarjetas.cmd('quiz-parar')}")
    return card


def round_card(game: Game, current: Round, live: bool = True) -> tarjetas.Card:
    card = tarjetas.Card(COLOUR)
    title, artist, title_emoji, artist_emoji, _, question = WORDS[current.track.kind]
    of = "" if game.unlimited else f" de {game.rounds}"
    card.text(f"## 🎵 Ronda {current.number}{of}\n{question}")
    only_title = "" if current.track.artists else f" · en esta solo vale el {title}"
    card.note(f"{game.category_name} · {game.seconds} s · {title_emoji} {title} +{TITLE_POINTS} · {artist_emoji} "
              f"{artist} +{ARTIST_POINTS}{only_title}")
    if live:
        needed = len(game.skip_needed() | current.skip_votes) or 1
        card.buttons(SkipButton(game.guild.id, current.number, len(current.skip_votes), needed))
    elif current.skipped:
        card.note("⏭️ Saltada")
    return card


class SkipButton(ui.DynamicItem[ui.Button], template=r"reimbou:quiz-saltar:(?P<guild>\d+):(?P<round>\d+)"):
    """«Saltar» de una ronda, con cuántos lo han pulsado de cuántos hacen falta."""

    def __init__(self, guild_id: int, number: int, votes: int = 0, needed: int = 1):
        super().__init__(ui.Button(label=f"Saltar ({votes}/{needed})", emoji="⏭️",
                                   style=discord.ButtonStyle.secondary,
                                   custom_id=f"reimbou:quiz-saltar:{guild_id}:{number}"))
        self.guild_id, self.number = guild_id, number

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: ui.Button, match):
        return cls(int(match["guild"]), int(match["round"]))

    async def callback(self, interaction: discord.Interaction):
        await tarjetas.run_safely(interaction, self._vote)

    async def _vote(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("QuizCog")
        game = cog.games.get(self.guild_id) if cog else None
        current = game.current if game else None
        if current is None or current.number != self.number or current.done.is_set():
            return await interaction.response.send_message("⏰ Esa ronda ya acabó.", ephemeral=True)
        user = interaction.user
        if user.id not in {member.id for member in game_listeners(game)} and user.id not in game.players:
            return await interaction.response.send_message(
                f"❌ Para saltar la ronda tienes que estar jugando en {game.voice.channel.mention}.", ephemeral=True)
        if user.id in current.skip_votes:
            return await interaction.response.send_message("Ya habías pulsado «Saltar».", ephemeral=True)
        skipped = game.add_skip_vote(user.id)
        await tarjetas.update(interaction, round_card(game, current, live=not skipped))


def reveal_card(game: Game, current: Round) -> tarjetas.Card:
    track = current.track
    card = tarjetas.Card(COLOUR)
    title_word, artist_word, title_emoji, artist_emoji, _, _ = WORDS[track.kind]
    lines = [f"### Era «{escape_markdown(track.title)}»"]
    if track.artists:
        lines.append(f"{artist_emoji} {escape_markdown(', '.join(track.artists))}")
    if track.credits:
        lines.append(f"🎼 {escape_markdown(track.credits)}")
    title = f"<@{current.title_by}>" if current.title_by else "nadie"
    if current.title_start_by:  # Alguien acertó el principio
        half = f"medio para <@{current.title_start_by}>"
        title = f"{title} ({half})" if current.title_by else half
    lines.append(f"{title_emoji} {title_word.capitalize()}: {title}"
                 + (f" · {artist_emoji} {artist_word.capitalize()}: "
                    f"{f'<@{current.artist_by}>' if current.artist_by else 'nadie'}" if track.artists else ""))
    card.section("\n".join(lines), track.cover, track.title[:200])
    if game.scores:
        card.note("Marcador: " + "  ".join(_ranked(game.standings()[:SCOREBOARD_SIZE])))
    if track.link:
        card.buttons(ui.Button(style=discord.ButtonStyle.link, label="Escuchar entera", emoji="🎧", url=track.link))
    return card


def final_card(game: Game) -> tarjetas.Card:
    card = tarjetas.Card(COLOUR)
    head = f"## 🏁 Fin del quiz · {game.category_name}"
    if game.stopped:
        head += f"\n-# {game.stopped}"
    card.text(head)
    card.text("\n".join(_ranked(game.standings())) or "Nadie ha acertado nada. 🙈")
    card.note(f"Los puntos se suman a {tarjetas.cmd('quiz-ranking')}.")
    return card


def ranking_card(guild: discord.Guild, owner_id: int, page: Union[int, str]) -> tarjetas.Card:
    people = load_ranking(guild.id)
    pages = max(1, -(-len(people) // RANKING_PAGE_SIZE))
    page = tarjetas.clamp_page(page, pages)
    start = (page - 1) * RANKING_PAGE_SIZE
    lines = [f"{MEDALS.get(n, f'`{n}.`')} <@{user_id}> · **{points_text(points)}** puntos · 🏆 {wins} · {games} partidas"
             for n, (user_id, points, wins, games) in enumerate(people[start:start + RANKING_PAGE_SIZE], start + 1)]
    card = tarjetas.Card(COLOUR)
    card.text("## 🎯 Ranking del quiz\n" + ("\n".join(lines) or "Aún no ha jugado nadie."))
    card.buttons(*tarjetas.page_controls("quiz", owner_id, page, pages))
    return card


# ==========================================
# COG
# ==========================================

class QuizCog(commands.Cog):
    """/quiz, /quiz-parar, /quiz-ranking y /setup-quiz."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.games: Dict[int, Game] = {}

    async def cog_load(self):
        init_db()
        self.bot.add_dynamic_items(SkipButton)
        tarjetas.register_pages("quiz", self._render_ranking)

    async def cog_unload(self):
        for game in list(self.games.values()):
            if game.task and not game.task.done():
                game.task.cancel()

    async def _render_ranking(self, interaction: discord.Interaction, owner_id: int, page: Union[int, str]):
        return await asyncio.to_thread(ranking_card, interaction.guild, owner_id, page)

    # ---------- La partida ----------

    def _play(self, game: Game, track: qc.QuizTrack) -> music._StderrTail:
        if track.song is not None:
            before = music._ffmpeg_options(track.song)["before_options"] + f" -ss {track.start:.0f}"
        else:
            before = PREVIEW_BEFORE
        ffmpeg_log = music._StderrTail()
        source = discord.FFmpegPCMAudio(track.audio_url, before_options=before, options=f"-vn -t {game.seconds}",
                                        stderr=ffmpeg_log)
        game.voice.play(discord.PCMVolumeTransformer(source, volume=DEFAULT_VOLUME))
        return ffmpeg_log

    async def _start(self, game: Game, current: Round) -> bool:
        """
        Pone a sonar la ronda. Si FFmpeg se corta nada más empezar (YouTube a veces contesta 403 a la URL
        de audio), se reintenta una vez con una URL nueva, como en la música. False si no llega a sonar.
        """
        track = current.track
        for attempt in range(2):
            ffmpeg_log = self._play(game, track)
            try:
                await asyncio.wait_for(current.done.wait(), music.FAST_FAIL_SECONDS)
                return True  # Ya la acertaron o la saltaron
            except asyncio.TimeoutError:
                pass
            if game.voice.is_playing():
                return True
            logger.warning(f"🎯 Quiz: «{track.title}» se cortó nada más empezar. "
                           f"FFmpeg: {ffmpeg_log.text() or '(sin mensajes)'}")
            if attempt or track.song is None:
                return False
            track.song.stream_url = None
            error = await music._prepare_stream(track.song)
            if error:
                logger.warning(f"🎯 Quiz: no pude volver a sacar el audio de «{track.title}» ({error})")
                return False
            await music._wait_until_available(track.song)
        return False

    async def run(self, game: Game):
        try:
            game.queue_next()
            await asyncio.sleep(START_DELAY)
            number = 0
            while game.more_rounds(number) and not game.stopped:
                track = await game.next_track()
                if track is None:
                    game.stopped = game.stopped or "No quedaban más canciones que se pudieran poner."
                    break
                if not game.voice.is_connected():
                    game.stopped = "Me sacaron del canal de voz."
                    break
                if not any(not member.bot for member in game.voice.channel.members):
                    game.stopped = "El canal de voz se quedó vacío."
                    break
                if game.unlimited and number - game.last_activity >= IDLE_ROUNDS:
                    game.stopped = f"Nadie escribió en {IDLE_ROUNDS} rondas seguidas."
                    break
                number += 1
                current = Round(number, track)
                if track.song is not None:
                    await music._wait_until_available(track.song)
                current.message = await game.channel.send(view=round_card(game, current), allowed_mentions=NO_MENTIONS)
                game.current = current
                started_at = asyncio.get_running_loop().time()
                try:
                    playing = await self._start(game, current)
                except Exception as e:
                    logger.warning(f"🎯 Quiz: no pude poner «{track.title}»: {e}")
                    playing = False
                if not playing:  # Esta no cuenta: se quita su mensaje y se pasa a la siguiente
                    game.current = None
                    if game.voice.is_playing():
                        game.voice.stop()
                    try:
                        await current.message.delete()
                    except discord.HTTPException:
                        pass
                    number -= 1
                    continue
                left = game.seconds - (asyncio.get_running_loop().time() - started_at)
                try:
                    await asyncio.wait_for(current.done.wait(), max(left, 0))
                except asyncio.TimeoutError:
                    pass
                current.done.set()
                game.current = None
                if game.voice.is_playing():
                    game.voice.stop()
                await self._close_round(game, current)
                await game.channel.send(view=reveal_card(game, current), allowed_mentions=NO_MENTIONS)
                if game.more_rounds(number) and not game.stopped:
                    await asyncio.sleep(REVEAL_SECONDS)
        except asyncio.CancelledError:
            game.stopped = game.stopped or "Se reinició el bot."
            raise
        except Exception:
            logger.exception("🎯 Quiz: error en la partida")
            game.stopped = game.stopped or "Algo falló (está en el log del bot)."
        finally:
            await self._finish(game)

    async def _close_round(self, game: Game, current: Round):
        """Quita el botón «Saltar» del mensaje de la ronda que acaba."""
        if current.message is None:
            return
        try:
            await current.message.edit(view=round_card(game, current, live=False), allowed_mentions=NO_MENTIONS)
        except discord.HTTPException:
            pass

    async def _finish(self, game: Game):
        self.games.pop(game.guild.id, None)
        music_manager.quiz_guilds.discard(game.guild.id)
        if game.pending is not None and not game.pending[1].done():
            game.pending[1].cancel()
        try:
            if game.voice.is_connected():
                await game.voice.disconnect(force=True)
        except Exception as e:
            logger.warning(f"🎯 Quiz: error al salir del canal de voz: {e}")
        scores: Dict[int, float] = {}
        for user_id, points in game.scores.items():  # Por persona, con sus cuentas vinculadas
            person = cuentas.principal_of(game.guild.id, user_id)
            scores[person] = scores.get(person, 0) + points
        best = max(scores.values(), default=0)
        winners = [person for person, points in scores.items() if points == best and best > 0]
        if scores:
            await asyncio.to_thread(save_results, game.guild.id, scores, winners)
        try:
            await game.channel.send(view=final_card(game), allowed_mentions=NO_MENTIONS)
        except discord.HTTPException as e:
            logger.warning(f"🎯 Quiz: no pude publicar el final: {e}")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        game = self.games.get(message.guild.id) if message.guild else None
        if game is None or message.author.bot or message.channel.id != game.channel.id:
            return
        current = game.current
        if current is None or current.finished():
            return
        game.last_activity = current.number
        game.players.add(message.author.id)
        got = []
        title_word, artist_word, _, _, half_word, _ = WORDS[current.track.kind]
        if current.title_by is None and qc.title_ok(message.content, current.track):
            current.title_by = message.author.id
            points = TITLE_POINTS - (TITLE_START_POINTS if current.title_start_by else 0)
            game.award(message.author.id, points)
            got.append((f"el **{title_word}**", points))
        elif (current.title_by is None and current.title_start_by is None
              and qc.title_start_ok(message.content, current.track)):
            current.title_start_by = message.author.id
            game.award(message.author.id, TITLE_START_POINTS)
            got.append((half_word, TITLE_START_POINTS))
        if current.track.artists and current.artist_by is None and qc.artist_ok(message.content, current.track):
            current.artist_by = message.author.id
            game.award(message.author.id, ARTIST_POINTS)
            got.append((f"el **{artist_word}**", ARTIST_POINTS))
        if not got:
            return
        if current.finished():
            current.done.set()
        what = " y ".join(name for name, _ in got)
        try:
            await message.reply(f"🎯 {message.author.mention} acierta {what} (+{points_text(sum(p for _, p in got))})",
                                allowed_mentions=NO_MENTIONS, mention_author=False)
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState,
                                    after: discord.VoiceState):
        game = self.games.get(member.guild.id)
        if game is not None and member.id == self.bot.user.id and after.channel is None:
            self.stop(game, "Me sacaron del canal de voz.")

    def stop(self, game: Game, reason: str):
        game.stopped = game.stopped or reason
        if game.current is not None:
            game.current.done.set()

    # ---------- Comandos ----------

    @app_commands.command(name="quiz", description="Music quiz: adivina las canciones que suenan en el canal de voz")
    @app_commands.guild_only()
    @app_commands.describe(categoria="De dónde salen las canciones (por defecto, una mezcla)",
                           playlist="O un enlace a una playlist de Spotify, YouTube o Deezer (manda sobre la categoría)",
                           rondas="Cuántas canciones (si no lo pones, sin límite: hasta que se vacíe el canal de voz "
                                  "o alguien lo pare)",
                           duracion=f"Segundos que suena cada canción (por defecto {ROUND_SECONDS})")
    @app_commands.choices(categoria=[app_commands.Choice(name=name, value=key)
                                     for key, (name, _) in qc.CATEGORIES.items()])
    async def quiz(self, interaction: discord.Interaction, categoria: Optional[app_commands.Choice[str]] = None,
                   playlist: Optional[str] = None,
                   rondas: Optional[app_commands.Range[int, MIN_ROUNDS, MAX_ROUNDS]] = None,
                   duracion: Optional[app_commands.Range[int, MIN_SECONDS, ROUND_SECONDS]] = None):
        guild = interaction.guild
        channel_id = await asyncio.to_thread(load_channel, guild.id)
        if channel_id is None:
            return await interaction.response.send_message(
                f"❌ Aún no hay canal del quiz: un admin tiene que elegirlo con {tarjetas.cmd('setup-quiz')}.",
                ephemeral=True)
        if interaction.channel_id != channel_id:
            return await interaction.response.send_message(f"❌ El quiz se juega en <#{channel_id}>.", ephemeral=True)
        if guild.id in self.games:
            return await interaction.response.send_message("❌ Ya hay un quiz en marcha.", ephemeral=True)
        voice_state = interaction.user.voice
        if voice_state is None or voice_state.channel is None:
            return await interaction.response.send_message("❌ Entra a un canal de voz primero.", ephemeral=True)
        player = music_manager.peek(guild.id)
        voice_client = guild.voice_client
        if (player is not None and (player.current or player.queue)) or (voice_client and voice_client.is_playing()):
            return await interaction.response.send_message(
                f"❌ Está sonando música: párala con {tarjetas.cmd('stop')} antes de empezar el quiz.", ephemeral=True)
        perms = voice_state.channel.permissions_for(guild.me)
        if not (perms.connect and perms.speak):
            return await interaction.response.send_message(
                f"❌ No tengo permiso para conectarme y hablar en {voice_state.channel.mention}.", ephemeral=True)

        category = categoria.value if categoria else qc.MIX
        playlist_name = None
        music_manager.quiz_guilds.add(guild.id)  # Desde ya, nadie puede poner música
        await interaction.response.defer()
        try:
            if playlist:
                playlist_name, pool = await quiz_playlists.build_pool(playlist, rondas or REFILL_ROUNDS)
            else:
                pool = await qc.build_pool(category, guild.id, rondas or REFILL_ROUNDS)
            if len(pool) < MIN_TRACKS:
                raise RuntimeError("esa playlist tiene muy pocas canciones" if playlist else
                                   "esa categoría no tiene bastantes canciones"
                                   + (" (aún han sonado pocas con el bot)" if category == qc.OURS else ""))
            if voice_client is not None:
                await music.disconnect_player(guild)  # El bot se había quedado en la llamada tras la música
            voice = await voice_state.channel.connect(self_deaf=True, timeout=20)
        except Exception as e:
            music_manager.quiz_guilds.discard(guild.id)
            reason = str(e) if isinstance(e, RuntimeError) else "no pude conectarme al canal de voz"
            logger.warning(f"🎯 Quiz: no pude empezar ({e})")
            return await interaction.followup.send(f"❌ No pude empezar el quiz: {reason}.")
        game = Game(guild, interaction.channel, voice, category, rondas or UNLIMITED,
                    interaction.user.id, pool, playlist_name=playlist_name, seconds=duracion or ROUND_SECONDS)
        if rondas is None:
            async def refill() -> List[qc.QuizTrack]:
                if playlist:
                    return (await quiz_playlists.build_pool(playlist, REFILL_ROUNDS))[1]
                return await qc.build_pool(category, guild.id, REFILL_ROUNDS)
            game.refill = refill
        self.games[guild.id] = game
        await interaction.followup.send(view=start_card(game), allowed_mentions=NO_MENTIONS)
        game.task = asyncio.create_task(self.run(game))

    @app_commands.command(name="quiz-parar", description="Para el music quiz en marcha")
    @app_commands.guild_only()
    async def quiz_parar(self, interaction: discord.Interaction):
        game = self.games.get(interaction.guild_id)
        if game is None:
            return await interaction.response.send_message("❌ No hay ningún quiz en marcha.", ephemeral=True)
        member = interaction.user
        if member.id != game.starter_id and not game.channel.permissions_for(member).manage_messages:
            return await interaction.response.send_message(
                "❌ Solo puede pararlo quien lo empezó o un moderador.", ephemeral=True)
        self.stop(game, f"Lo paró {member.display_name}.")
        await interaction.response.send_message("⏹️ Parando el quiz…", ephemeral=True)

    @app_commands.command(name="quiz-ranking", description="Ranking del music quiz del servidor")
    @app_commands.guild_only()
    @app_commands.describe(pagina="Página del ranking (10 por página)")
    async def quiz_ranking(self, interaction: discord.Interaction, pagina: app_commands.Range[int, 1, 1000] = 1):
        card = await asyncio.to_thread(ranking_card, interaction.guild, interaction.user.id, pagina)
        await interaction.response.send_message(view=card, allowed_mentions=NO_MENTIONS)

    @app_commands.command(name="setup-quiz", description="Canal donde se juega el music quiz (solo admins)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(canal="Canal del quiz (vacío = ver cuál es)", quitar="Quitar el canal del quiz")
    async def setup_quiz(self, interaction: discord.Interaction,
                         canal: Optional[Union[discord.TextChannel, discord.VoiceChannel]] = None, quitar: bool = False):
        guild = interaction.guild
        if quitar:
            await asyncio.to_thread(save_channel, guild.id, None)
            return await interaction.response.send_message("✅ Ya no hay canal del quiz.", ephemeral=True)
        if canal is None:
            channel_id = await asyncio.to_thread(load_channel, guild.id)
            text = (f"🎯 El quiz se juega en <#{channel_id}>." if channel_id
                    else f"🎯 Aún no hay canal del quiz. Elígelo con {tarjetas.cmd('setup-quiz')} canal:#canal.")
            return await interaction.response.send_message(text, ephemeral=True)
        perms = canal.permissions_for(guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links and perms.read_message_history):
            return await interaction.response.send_message(
                f"❌ En {canal.mention} necesito **Ver canal**, **Enviar mensajes**, **Insertar enlaces** y "
                f"**Leer el historial**.", ephemeral=True)
        await asyncio.to_thread(save_channel, guild.id, canal.id)
        await interaction.response.send_message(
            f"✅ El quiz se juega ahora en {canal.mention}: ahí se empieza con {tarjetas.cmd('quiz')} y se "
            f"escriben las respuestas.", ephemeral=True)
