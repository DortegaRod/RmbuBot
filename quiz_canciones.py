"""
Las canciones del music quiz (quiz.py): de dónde salen, por categorías, y cómo se comprueba una respuesta.

- Casi todas las categorías salen de Deezer, cuya API pública no pide clave: los éxitos de un género
  (/chart/{género}) o una lista de sus editores (/playlist/{id}). Cada canción trae un fragmento de 30 s
  (MP3) que es lo que suena en el quiz, y Deezer da su título limpio y todos sus artistas.
- «🎧 Las nuestras» son las que más han sonado con el bot en el servidor (canciones.py). Suenan desde
  YouTube, como sonaron, empezando hacia la mitad. Para las respuestas se busca la canción en Deezer
  (título y artistas limpios); si no se encuentra con seguridad, se sacan del título del vídeo.
- Una respuesta vale si coincide sin contar tildes, mayúsculas, signos ni lo que va entre paréntesis
  («feat.», «Remastered»...), o si se parece mucho (una errata pequeña).
"""

import asyncio
import logging
import random
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Awaitable, Callable, Dict, List, Optional, Tuple

import aiohttp

import canciones
from music import Song, _prepare_stream

logger = logging.getLogger(__name__)

API = "https://api.deezer.com"
TIMEOUT = aiohttp.ClientTimeout(total=10)
POOL_SIZE = 100            # Canciones que se piden a Deezer por categoría
OURS_POOL = 60             # De las que más han sonado en el servidor, cuántas entran en «Las nuestras»
SIMILARITY = 0.82          # Parecido mínimo para dar por buena una respuesta con erratas
OURS_START = 0.35          # En «Las nuestras», el fragmento empieza a este punto de la canción (0-1)
OURS_START_DEFAULT = 45.0  # ... o a estos segundos, si no se sabe cuánto dura
MIN_START = 4              # Letras mínimas del principio de un título para medio punto («Persona» de «Persona 4»)
START_SHARE = 0.5          # ... y qué parte del título tiene que ser, como poco
PART_SHARE = 0.4           # Juegos: qué parte del nombre de la pista basta escribir («green hill zone»)
MIN_PART = 4              # Letras mínimas de un trozo de título («Juego: Tema») para que valga solo

OURS = "nuestras"
MIX = "mezcla"
GAMES = "videojuegos"
SONG, GAME = "cancion", "juego"  # Qué se adivina en una ronda: una canción (título y artista) o un juego
# Clave -> (nombre, de dónde sale en Deezer: una o varias fuentes ("chart", género) o ("playlist", id)).
# Valores provisionales.
Source = Tuple[str, int]
CATEGORIES: Dict[str, Tuple[str, List[Source]]] = {
    MIX: ("🎲 Mezcla", []),
    OURS: ("🎧 Las nuestras", []),
    "espana": ("🇪🇸 Top España", [("playlist", 1116190041)]),
    "pop": ("🎤 Pop", [("chart", 132)]),
    "rap": ("🎙️ Rap / Hip Hop", [("chart", 116)]),
    "reggaeton": ("🔥 Reggaeton", [("chart", 122)]),
    "reggaeton-clasico": ("📼 Reggaeton clásico", [("playlist", 789123393)]),
    "latino": ("💃 Latino", [("chart", 197)]),
    "rock": ("🎸 Rock", [("chart", 152)]),
    "rock-espanol": ("🤘 Rock en español", [("playlist", 1711617923)]),
    "metal": ("⚙️ Metal", [("chart", 464)]),
    "electro": ("⚡ Electrónica", [("chart", 106)]),
    "pop-espanol-00": ("🎶 Pop en español (2000s)", [("playlist", 810078523)]),
    "70s": ("🕺 Años 70", [("playlist", 1470022445)]),
    "80s": ("📻 Años 80", [("playlist", 867825522)]),
    "90s": ("💿 Años 90", [("playlist", 878989033)]),
    "00s": ("📀 Años 2000", [("playlist", 248297032)]),
    "10s": ("📱 Años 2010", [("playlist", 14917741483)]),
    "peliculas": ("🎬 Películas", [("playlist", 754776991), ("playlist", 1351825185)]),
    GAMES: ("🎮 Videojuegos", []),  # Sale de su propio catálogo (quiz_juegos.py): se adivina el juego
    "anime": ("🍥 Anime", [("playlist", 5206929684)]),
}
MIX_FROM = 4  # Categorías de Deezer, al azar, de las que sale una mezcla
# En las categorías no suenan versiones: se miran el artista y el disco
COVERS = re.compile(r"\b(covers?|tribute|karaoke|lullab(y|ies)|in the style of|8.?bit)\b|video games live|"
                    r"greatest bits|andrew skeet|tina guo|arcade player|player piano|vg cover", re.IGNORECASE)


@dataclass
class QuizTrack:
    title: str                      # La respuesta del título (limpio)
    artists: List[str]              # Respuestas que valen para el artista (vacío: no hay punto de artista)
    link: str                       # Dónde escucharla entera
    cover: str = ""
    preview: Optional[str] = None   # MP3 de 30 s de Deezer
    deezer_id: Optional[int] = None
    song: Optional[Song] = None     # «Las nuestras»: la canción de YouTube que suena
    extra_titles: List[str] = field(default_factory=list)  # Otras formas del título que también valen
    kind: str = SONG
    piece: str = ""                 # Juegos: la pista que suena (el título es el juego)
    half_titles: List[str] = field(default_factory=list)  # Respuestas que dan medio punto (la saga de un juego)
    credits: str = ""               # Juegos: los compositores (no son respuesta, se enseñan al revelar)
    # Lo que hay que hacer antes de que suene (juegos: elegir la pista)
    before_play: Optional[Callable[["QuizTrack"], Awaitable[bool]]] = None

    @property
    def audio_url(self) -> Optional[str]:
        return self.song.stream_url if self.song else self.preview

    @property
    def start(self) -> float:
        """Segundo en el que empieza a sonar (los fragmentos de Deezer, desde el principio)."""
        if self.song is None:
            return 0.0
        return self.song.duration * OURS_START if self.song.duration else OURS_START_DEFAULT


# ==========================================
# RESPUESTAS
# ==========================================

_BRACKETS = re.compile(r"[(\[{].*?[)\]}]")
_NUMBERS = re.compile(r"\b(\d+|ii|iii|iv|v|vi|vii|viii|ix|x|xi|xii|xiii|xiv|xv|xvi)\b")  # También romanos
_FEAT = re.compile(r"\b(feat|ft|featuring|with|prod)\b.*$")
_VIDEO_WORDS = re.compile(r"\b(official|oficial|video|videoclip|clip|lyrics?|letra|audio|visualizer|hd|4k|mv)\b",
                          re.IGNORECASE)


def normalize(text: str) -> str:
    """Minúsculas, sin tildes, sin lo de entre paréntesis ni «feat.», sin signos y con espacios simples."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = _BRACKETS.sub(" ", text).replace("&", " y ")
    text = re.sub(r"[^\w\s]", " ", text)
    text = _FEAT.sub(" ", text)
    return " ".join(text.split())


def _similar(a: str, b: str) -> bool:
    """Se parecen mucho, y los números son los mismos («persona 5» no es una errata de «persona 4»)."""
    return _NUMBERS.findall(a) == _NUMBERS.findall(b) and SequenceMatcher(None, a, b).ratio() >= SIMILARITY


def matches(guess: str, answer: str) -> bool:
    """¿La respuesta escrita acierta `answer`? Vale exacta, dentro de una frase o con una errata pequeña."""
    g, a = normalize(guess), normalize(answer)
    if not g or not a:
        return False
    if g == a or (len(a) >= 2 and f" {a} " in f" {g} "):
        return True
    if len(a) < 4:
        return False  # Las respuestas muy cortas, solo exactas
    if _similar(g, a):
        return True
    # La respuesta con una errata dentro de una frase: se compara con cada trozo de su mismo número de palabras
    words, size = g.split(), len(a.split())
    return any(_similar(" ".join(words[i:i + size]), a) for i in range(max(0, len(words) - size) + 1))


def title_ok(guess: str, track: QuizTrack) -> bool:
    return any(matches(guess, title) for title in [track.title, *track.extra_titles])


def title_start_ok(guess: str, track: QuizTrack) -> bool:
    """
    ¿Acierta el principio del título, por palabras enteras («persona» de «Persona 4»)? Da medio punto. El
    principio tiene que ser al menos la mitad del título, para que «final» no valga por «Final Fantasy VII».
    En los juegos, también el nombre de la saga.
    """
    if any(matches(guess, half) for half in track.half_titles):
        return True
    for title in [track.title, *track.extra_titles]:
        words = normalize(title).split()
        letters = len("".join(words))
        for size in range(1, len(words)):
            start = " ".join(words[:size])
            length = len(start.replace(" ", ""))
            if length >= MIN_START and length >= letters * START_SHARE and matches(guess, start):
                return True
    return False


def part_ok(guess: str, answer: str) -> bool:
    """
    Un buen trozo seguido de una respuesta larga, por palabras enteras: «green hill zone» de
    «Sth1 Green Hill Zone Mega Drive». Para los nombres de pista de los juegos, que suelen llevar coletillas.
    """
    g, a = normalize(guess), normalize(answer)
    return (len(g.replace(" ", "")) >= MIN_START and f" {g} " in f" {a} "
            and len(g.replace(" ", "")) >= len(a.replace(" ", "")) * PART_SHARE)


def artist_ok(guess: str, track: QuizTrack) -> bool:
    """El segundo punto: el artista de una canción, o el nombre de la pista de un juego."""
    return any(matches(guess, answer) or (track.kind == GAME and part_ok(guess, answer)) for answer in track.artists)


# ==========================================
# DEEZER
# ==========================================

async def _get(session: aiohttp.ClientSession, path: str, **params) -> dict:
    async with session.get(f"{API}/{path}", params=params) as response:
        data = await response.json(content_type=None)
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(f"Deezer: {data['error']}")
    return data


def _track_from(item: dict) -> Optional[QuizTrack]:
    if not item.get("preview") or not item.get("readable", True):
        return None
    album = item.get("album") or {}
    title = item.get("title_short") or item.get("title") or ""
    extra = [item["title"]] if item.get("title") and item["title"] != title else []
    # En bandas sonoras («Fallout 3: Theme», «Skyrim - Dragonborn»), vale también solo el juego o la película
    first = re.split(r":| - ", title)[0].strip()
    if first != title and len(normalize(first)) >= MIN_PART:
        extra.append(first)
    return QuizTrack(title=title, artists=[(item.get("artist") or {}).get("name", "")],
                     link=item.get("link", ""), cover=album.get("cover_medium") or "",
                     preview=item["preview"], deezer_id=item.get("id"), extra_titles=list(dict.fromkeys(extra)))


def is_cover(item: dict) -> bool:
    return bool(COVERS.search(f"{(item.get('artist') or {}).get('name', '')} {(item.get('album') or {}).get('title', '')}"))


async def _deezer_pool(session: aiohttp.ClientSession, source: Source, covers: bool = False) -> List[QuizTrack]:
    """Las canciones de una fuente de Deezer; sin versiones, salvo con `covers` (playlists de la gente)."""
    kind, number = source
    data = await _get(session, f"{kind}/{number}/tracks", limit=POOL_SIZE)
    items = [item for item in data.get("data") or [] if covers or not is_cover(item)]
    return [track for track in map(_track_from, items) if track]


async def _add_contributors(session: aiohttp.ClientSession, track: QuizTrack):
    """Todos los artistas de la canción (los «feat.» también valen como respuesta)."""
    if not track.deezer_id:
        return
    try:
        data = await _get(session, f"track/{track.deezer_id}")
    except Exception as e:
        logger.info(f"🎯 Quiz: no pude leer los artistas de «{track.title}» ({e})")
        return
    names = [c.get("name") for c in data.get("contributors") or [] if c.get("name")]
    track.artists = list(dict.fromkeys([*track.artists, *names]))


# ==========================================
# «LAS NUESTRAS»
# ==========================================

def clean_video_title(title: str) -> str:
    """El título de un vídeo sin «(Official Video)», «[Lyrics]», «| Lo que sea»..."""
    title = _BRACKETS.sub(" ", title).split("|")[0]
    title = _VIDEO_WORDS.sub(" ", title)
    return " ".join(title.replace("//", " ").split()).strip(" -–")


async def _answers_for(session: aiohttp.ClientSession, video_title: str) -> Tuple[str, List[str], str]:
    """
    (título, artistas, carátula) de una canción de YouTube. Se busca en Deezer y se acepta el resultado si su
    artista sale en el título del vídeo y el título se parece; si no, se parte «Artista - Título».
    """
    cleaned = clean_video_title(video_title)
    artist_part, _, title_part = cleaned.partition(" - ")
    if not title_part:
        artist_part, title_part = "", cleaned
    try:
        data = await _get(session, "search", q=cleaned, limit=5)
        for item in data.get("data") or []:
            artist = (item.get("artist") or {}).get("name", "")
            title = item.get("title_short") or item.get("title") or ""
            if (normalize(artist) and normalize(artist) in normalize(video_title)
                    and (matches(title_part, title) or matches(cleaned, title))):
                return title, [artist], (item.get("album") or {}).get("cover_medium") or ""
    except Exception as e:
        logger.info(f"🎯 Quiz: no pude buscar «{cleaned}» en Deezer ({e})")
    return title_part.strip(), [artist_part.strip()] if artist_part.strip() else [], ""


async def _ours_pool(guild_id: int) -> List[QuizTrack]:
    songs = await asyncio.to_thread(canciones.top_songs, guild_id, 1, None, OURS_POOL)
    return [QuizTrack(title=s.title, artists=[], link=s.url, song=Song(title=s.title, webpage_url=s.url))
            for s in songs]


# ==========================================
# LO QUE USA EL QUIZ
# ==========================================

async def build_pool(category: str, guild_id: int, rounds: int) -> List[QuizTrack]:
    """
    Las canciones de una partida, barajadas: unas cuantas más que rondas, por si alguna no carga.
    Lanza RuntimeError si la categoría no tiene bastantes.
    """
    if category == GAMES:
        import quiz_juegos  # Aquí y no arriba: quiz_juegos usa este módulo
        return await quiz_juegos.build_pool(rounds)
    if category == OURS:
        pool = await _ours_pool(guild_id)
    else:
        keys = (random.sample([key for key, (_, sources) in CATEGORIES.items() if sources], MIX_FROM)
                if category == MIX else [category])
        sources = [source for key in keys for source in CATEGORIES[key][1]]
        async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
            results = await asyncio.gather(*(_deezer_pool(session, source) for source in sources),
                                           return_exceptions=True)
        pool = [track for result in results if isinstance(result, list) for track in result]
        if not pool and results and isinstance(results[0], Exception):
            raise RuntimeError(f"no pude leer las canciones de Deezer ({results[0]})")
    return pick(pool, rounds)


def pick(pool: List[QuizTrack], rounds: int) -> List[QuizTrack]:
    """Las de una partida: sin repetidas, barajadas y unas cuantas más que rondas, por si alguna no carga."""
    unique = list({normalize(t.title) + "|" + normalize(" ".join(t.artists)): t for t in pool}.values())
    random.shuffle(unique)
    return unique[:rounds * 2]


async def prepare(track: QuizTrack) -> bool:
    """Deja una canción lista para sonar (artistas, y en «Las nuestras», su audio y respuestas). False si no."""
    if track.before_play is not None:
        try:
            if not await track.before_play(track):
                return False
        except Exception as e:
            logger.info(f"🎯 Quiz: «{track.title}» no se pudo preparar ({e})")
            return False
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        if track.song is None:
            if track.kind == SONG:  # En los juegos, los artistas de Deezer suelen ser la discográfica
                await _add_contributors(session, track)
            return bool(track.preview)
        if track.artists or track.kind == GAME:  # Ya se saben (Spotify que no está en Deezer, juegos)
            title, artists, cover = track.title, track.artists, track.cover
        else:
            title, artists, cover = await _answers_for(session, track.song.title)
    error = await _prepare_stream(track.song)
    if error:
        logger.info(f"🎯 Quiz: «{track.song.title}» no se puede poner ({error})")
        return False
    video = canciones.song_key(track.song.webpage_url).partition("watch?v=")[2]
    youtube_cover = f"https://i.ytimg.com/vi/{video}/hqdefault.jpg" if video else ""
    track.title, track.artists = title or track.song.title, artists
    track.cover = cover or track.song.thumbnail or youtube_cover
    return bool(track.song.stream_url and track.title)
