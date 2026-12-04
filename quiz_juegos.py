"""
La categoría «🎮 Videojuegos» del music quiz: hay que adivinar de qué juego es lo que suena.

- Los juegos están en quiz_juegos_catalogo.py. Para cada partida se eligen sagas distintas y de cada una un
  juego al azar. Cada saga pesa la raíz de cuántos juegos tiene: una de 4 juegos sale el doble que una de 1, no
  el cuádruple (así tener muchos juegos se nota, pero ninguna saga acapara la partida).
- Si el juego tiene su disco en Deezer, suena una de sus pistas más escuchadas (su fragmento de 30 s). Si no,
  se busca en YouTube una de sus pistas conocidas, descartando versiones (piano, remix, «10 horas»...).
- Respuestas: el nombre del juego (o uno de sus otros nombres) da el punto del juego; el de la saga, medio, y
  quien complete el nombre se lleva el otro medio. El otro punto es el nombre de la pista que suena (si es largo,
  vale un buen trozo seguido). El compositor no cuenta: solo se enseña al revelar.
- La pista se elige justo antes de sonar (mientras suena la anterior), así la partida empieza enseguida.
"""

import asyncio
import logging
import math
import random
import re
from functools import partial
from typing import Dict, List, Optional

import aiohttp
import yt_dlp

import music
import quiz_canciones as qc
from music import Song
from quiz_juegos_catalogo import GAMES, UNNAMED_SERIES, Game

logger = logging.getLogger(__name__)

TOP_TRACKS = 12        # De cada disco de Deezer, entre cuántas de sus pistas más escuchadas se elige
ALBUM_LIMIT = 300      # Pistas que se piden de cada disco
YOUTUBE_RESULTS = 6    # Resultados de YouTube que se miran para cada pista
MIN_SECONDS = 30       # Las pistas más cortas son efectos y jingles
MAX_SECONDS = 600     # Los vídeos más largos no son la pista (recopilaciones, «1 hora de...»)
COVER_URL = "https://cdn-images.dzcdn.net/images/cover/{}/250x250-000000-80-0-0.jpg"

# Vídeos que no son la pista original
NOT_ORIGINAL = re.compile(r"\b(remix|piano|orchestra\w*|cover|a ?cappella|lo-?fi|extended|hours?|horas?|reaction|"
                          r"guitar|rap|mashup|arrange\w*|8.?bit|remake|recreat\w*|fan.?made|loop|slowed|"
                          r"nightcore|tutorial|remaster\w*|vs\.?)\b", re.IGNORECASE)
# Palabras del nombre de un juego que no bastan para reconocerlo en el título de un vídeo
WEAK_WORDS = {"the", "and", "del", "los", "las", "for", "super", "legend", "country", "channel", "canal", "dream",
              "land", "rojo", "azul", "oro", "plata", "rubi", "zafiro", "diamante", "perla", "bros"}
# Sagas cuyos juegos comparten nombres de pistas («Route 1», «Battle Vs Gym Leader»): ahí el nombre de la saga
# en el vídeo no basta, porque podría ser de otro juego suyo
STRICT_SERIES = {"Pokémon"}
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10",
         "xi": "11", "xii": "12", "xiii": "13", "xiv": "14", "xv": "15", "xvi": "16"}


def with_numbers(name: str) -> str:
    """«Final Fantasy VII» -> «Final Fantasy 7» (para que valga escrito de las dos formas)."""
    return " ".join(ROMAN.get(word.lower(), word) for word in name.split())


def _set_piece(track: qc.QuizTrack, piece: str):
    """La pista que va a sonar: su nombre es la segunda respuesta (va donde en las canciones va el artista)."""
    track.piece = piece
    track.artists = [piece] if qc.normalize(piece) else []


# ==========================================
# DEEZER
# ==========================================

async def _from_deezer(game: Game, track: qc.QuizTrack) -> bool:
    """Elige una de las pistas más escuchadas del disco del juego."""
    async with aiohttp.ClientSession(timeout=qc.TIMEOUT) as session:
        data = await qc._get(session, f"album/{game.deezer}/tracks", limit=ALBUM_LIMIT)
    items = [item for item in data.get("data") or [] if item.get("preview") and item.get("readable", True)
             and (item.get("duration") or MIN_SECONDS) >= MIN_SECONDS]  # Sin jingles («Game Over»)
    if not items:
        logger.info(f"🎯 Quiz: el disco de «{game.name}» no tiene fragmentos")
        return False
    items.sort(key=lambda item: -(item.get("rank") or 0))
    item = random.choice(items[:TOP_TRACKS])
    _set_piece(track, item.get("title_short") or item.get("title") or "")
    track.preview, track.deezer_id, track.link = item["preview"], item.get("id"), item.get("link", "")
    track.cover = COVER_URL.format(item["md5_image"]) if item.get("md5_image") else ""
    return True


# ==========================================
# YOUTUBE
# ==========================================

def _keywords(game: Game) -> List[str]:
    """
    Palabras que tienen que salir en el título del vídeo para que sea de ese juego. En las sagas de
    STRICT_SERIES no vale el nombre de la saga, solo las palabras propias del juego («HeartGold»).
    """
    def useful(text: str) -> List[str]:
        words = qc.normalize(text).split()
        return [word for word in dict.fromkeys(words) if len(word) >= 3 and word not in WEAK_WORDS and not word.isdigit()]
    if game.series in STRICT_SERIES:
        series = set(useful(game.series))
        own = [word for word in useful(" ".join([game.name, *game.aliases])) if word not in series]
        if own:
            return own
    return useful(" ".join([game.name, game.series, *game.aliases]))


def _search(query: str) -> List[Song]:
    options = dict(music.YDL_SEARCH_OPTIONS, playlist_items=f"1-{YOUTUBE_RESULTS}")
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(f"ytsearch{YOUTUBE_RESULTS}:{query}", download=False)
    entries = [entry for entry in (info or {}).get("entries") or [] if entry]
    return [song for song in map(music._entry_to_song, entries) if song]


def pick_video(songs: List[Song], game: Game) -> Optional[Song]:
    """El primer vídeo que es del juego, no es una versión y dura lo que una pista."""
    keywords = _keywords(game)
    for song in songs:
        title = qc.normalize(re.sub(r"[()\[\]{}]", " ", song.title))  # El juego suele ir entre corchetes
        other_game = "smash" in title.split() and game.series != "Smash Bros"  # Versiones de Smash de otros juegos
        if (not NOT_ORIGINAL.search(song.title) and not other_game
                and (not song.duration or song.duration <= MAX_SECONDS) and any(word in title.split() for word in keywords)):
            return song
    return None


async def _from_youtube(game: Game, track: qc.QuizTrack) -> bool:
    """Busca en YouTube una de las pistas conocidas del juego."""
    piece = random.choice(game.youtube)
    try:
        found = pick_video(await asyncio.to_thread(_search, f"{game.name} {piece} OST"), game)
    except Exception as e:
        logger.info(f"🎯 Quiz: no pude buscar «{game.name} - {piece}» en YouTube ({e})")
        return False
    if found is None:
        logger.info(f"🎯 Quiz: no encontré «{game.name} - {piece}» en YouTube")
        return False
    _set_piece(track, piece)
    track.song = Song(title=f"{game.name} - {piece}", webpage_url=found.webpage_url, thumbnail=found.thumbnail,
                      duration=found.duration)
    track.link, track.cover = found.webpage_url, found.thumbnail
    return True


# ==========================================
# LO QUE USA EL QUIZ
# ==========================================

def _track_for(game: Game) -> qc.QuizTrack:
    """La ronda de un juego, aún sin pista (se elige en `before_play`, justo antes de sonar)."""
    names = [*game.aliases, *(with_numbers(name) for name in (game.name, *game.aliases))]
    extra = [name for name in dict.fromkeys(names) if qc.normalize(name) != qc.normalize(game.name)]
    series = ([game.series] if qc.normalize(game.series) != qc.normalize(game.name)
              and game.series not in UNNAMED_SERIES else [])
    source = _from_deezer if game.deezer else _from_youtube
    return qc.QuizTrack(title=game.name, artists=[], link="", kind=qc.GAME, extra_titles=extra, half_titles=series,
                        credits=", ".join(game.composers), before_play=partial(source, game))


def series_map() -> Dict[str, List[Game]]:
    by_series: Dict[str, List[Game]] = {}
    for game in GAMES:
        by_series.setdefault(game.series, []).append(game)
    return by_series


async def build_pool(rounds: int) -> List[qc.QuizTrack]:
    """Juegos de sagas distintas, unos cuantos más que rondas por si alguno no carga."""
    by_series = series_map()
    chosen = weighted_sample(by_series, min(len(by_series), rounds * 2))
    return [_track_for(random.choice(by_series[series])) for series in chosen]


def weighted_sample(by_series: Dict[str, List[Game]], count: int) -> List[str]:
    """`count` sagas distintas; cada una pesa la raíz de cuántos juegos tiene (muestreo sin repetición por pesos)."""
    keys = {series: random.random() ** (1 / math.sqrt(len(games))) for series, games in by_series.items()}
    return sorted(keys, key=keys.get, reverse=True)[:count]
