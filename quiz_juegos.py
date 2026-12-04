"""
La categoría «🎮 Videojuegos» del music quiz: hay que adivinar de qué juego es lo que suena.

- Los juegos están en quiz_juegos_catalogo.py. Para cada partida se eligen sagas distintas, todas con la misma
  probabilidad, y de cada una un juego al azar.
- Si el juego tiene su disco en Deezer, suena una de sus pistas más escuchadas (su fragmento de 30 s). Si no,
  se busca en YouTube una de sus pistas conocidas, descartando versiones (piano, remix, «10 horas»...).
- Respuestas: el nombre del juego (o uno de sus otros nombres, o la pista que suena) da el punto del título;
  el de la saga, medio. El compositor da el del artista.
- La pista se elige justo antes de sonar (mientras suena la anterior), así la partida empieza enseguida.
"""

import asyncio
import logging
import random
import re
from functools import partial
from typing import Dict, List, Optional

import aiohttp
import yt_dlp

import music
import quiz_canciones as qc
from music import Song
from quiz_juegos_catalogo import GAMES, Game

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
                          r"nightcore|tutorial|vs\.?)\b", re.IGNORECASE)
# Artistas de Deezer que no son una persona (no valen como compositor)
LABELS = re.compile(r"music|sound|team|varios|various|\bv\.? ?a\b|game|soundtrack|records|entertainment|studio|"
                    r"audio|production|project|series|aperture|valve|re-logic|capcom|sega|namco|square",
                    re.IGNORECASE)
# Nombres de pista que no dicen nada del juego (no valen como respuesta)
GENERIC_PIECES = {"main theme", "main title", "theme", "title", "title theme", "title screen", "opening", "overture",
                  "prologue", "credits", "ending", "battle", "boss", "intro", "menu", "menu 1"}
# Palabras del nombre de un juego que no bastan para reconocerlo en el título de un vídeo
WEAK_WORDS = {"the", "and", "del", "los", "las", "for", "super", "legend", "country", "channel", "canal", "dream",
              "land", "rojo", "azul", "oro", "plata", "rubi", "zafiro", "diamante", "perla", "bros"}
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10",
         "xi": "11", "xii": "12", "xiii": "13", "xiv": "14", "xv": "15", "xvi": "16"}


def with_numbers(name: str) -> str:
    """«Final Fantasy VII» -> «Final Fantasy 7» (para que valga escrito de las dos formas)."""
    return " ".join(ROMAN.get(word.lower(), word) for word in name.split())


def _useful_piece(piece: str, game: Game) -> bool:
    """¿El nombre de la pista sirve como respuesta? No si es genérico («Main Theme») o muy corto."""
    text = qc.normalize(piece)
    return len(text) >= 4 and text not in GENERIC_PIECES and text != qc.normalize(game.name)


def _set_piece(track: qc.QuizTrack, game: Game, piece: str):
    track.piece = piece
    if _useful_piece(piece, game):
        track.extra_titles.append(piece)


# ==========================================
# DEEZER
# ==========================================

def _person(artist: str, game: Game) -> bool:
    """¿El artista de Deezer es una persona (y no la discográfica, ni «Halo» en los discos de Halo)?"""
    name = qc.normalize(artist)
    return bool(name) and not LABELS.search(artist) and name not in qc.normalize(f"{game.name} {game.series}")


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
    _set_piece(track, game, item.get("title_short") or item.get("title") or "")
    track.preview, track.deezer_id, track.link = item["preview"], item.get("id"), item.get("link", "")
    track.cover = COVER_URL.format(item["md5_image"]) if item.get("md5_image") else ""
    artist = (item.get("artist") or {}).get("name", "")
    if _person(artist, game):
        track.artists = list(dict.fromkeys([*track.artists, artist]))
    return True


# ==========================================
# YOUTUBE
# ==========================================

def _keywords(game: Game) -> List[str]:
    """Palabras que tienen que salir en el título del vídeo para que sea de ese juego."""
    words = qc.normalize(" ".join([game.name, game.series, *game.aliases])).split()
    return [word for word in dict.fromkeys(words) if len(word) >= 3 and word not in WEAK_WORDS and not word.isdigit()]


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
        title = qc.normalize(song.title)
        if (not NOT_ORIGINAL.search(song.title) and (not song.duration or song.duration <= MAX_SECONDS)
                and any(word in title.split() for word in keywords)):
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
    _set_piece(track, game, piece)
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
    series = [game.series] if qc.normalize(game.series) != qc.normalize(game.name) else []
    source = _from_deezer if game.deezer else _from_youtube
    return qc.QuizTrack(title=game.name, artists=list(game.composers), link="", kind=qc.GAME, extra_titles=extra,
                        half_titles=series, before_play=partial(source, game))


def series_map() -> Dict[str, List[Game]]:
    by_series: Dict[str, List[Game]] = {}
    for game in GAMES:
        by_series.setdefault(game.series, []).append(game)
    return by_series


async def build_pool(rounds: int) -> List[qc.QuizTrack]:
    """Juegos de sagas distintas (todas igual de probables), unos cuantos más que rondas por si alguno no carga."""
    by_series = series_map()
    chosen = random.sample(list(by_series), min(len(by_series), rounds * 2))
    return [_track_for(random.choice(by_series[series])) for series in chosen]
