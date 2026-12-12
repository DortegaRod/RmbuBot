"""
La categoría «🎮 Videojuegos» del music quiz: hay que adivinar de qué juego es lo que suena.

- Los juegos están en quiz_juegos_catalogo.py. Todas las canciones tienen la misma
  probabilidad de salir: un juego con 6 sale el doble que uno con 3. En una partida no se repite juego.
- De cada juego suena la pista que haga más tiempo que no sale (se recuerda hasta que se reinicia el bot).
- Si el juego tiene su disco en Deezer, suena una de sus pistas más escuchadas (su fragmento de 30 s). Si no,
  suena uno de sus vídeos de YouTube del catálogo; si ya no existe, se busca otro de la misma pista.
- Respuestas: el nombre del juego (o uno de sus otros nombres) da el punto del juego; el de la saga, medio, y
  quien complete el nombre se lleva el otro medio. El otro punto es el nombre de la pista que suena (si es largo,
  vale un buen trozo seguido). El compositor no cuenta: solo se enseña al revelar.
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
from quiz_juegos_catalogo import GAMES, UNNAMED_SERIES, Game

logger = logging.getLogger(__name__)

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


# Juego -> sus pistas que ya han sonado, de la más antigua a la más reciente
_heard: Dict[str, List[str]] = {}


def _fresh_first(game: Game, pieces: List[str]) -> List[str]:
    """Las pistas en el orden en que conviene ponerlas: las que no han sonado (al azar) y luego las más antiguas."""
    heard = _heard.get(game.name, [])
    new = [piece for piece in pieces if piece not in heard]
    random.shuffle(new)
    return new + [piece for piece in heard if piece in pieces]


def _mark_heard(game: Game, piece: str):
    heard = _heard.setdefault(game.name, [])
    if piece in heard:
        heard.remove(piece)
    heard.append(piece)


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

def top_tracks(game: Game, items: List[dict]) -> List[dict]:
    """Las pistas más escuchadas del disco que pueden sonar, sin versiones repetidas de la misma."""
    items = [item for item in items if item.get("preview") and item.get("readable", True)
             and (item.get("duration") or MIN_SECONDS) >= MIN_SECONDS]  # Sin jingles («Game Over»)
    by_title: Dict[str, dict] = {}
    for item in sorted(items, key=lambda item: -(item.get("rank") or 0)):
        title = item.get("title_short") or item.get("title") or ""
        by_title.setdefault(qc.normalize(title) or title, item)
    return list(by_title.values())[:game.top]


async def _from_deezer(game: Game, track: qc.QuizTrack) -> bool:
    """Elige una de las pistas más escuchadas del disco del juego."""
    async with aiohttp.ClientSession(timeout=qc.TIMEOUT) as session:
        data = await qc._get(session, f"album/{game.deezer}/tracks", limit=ALBUM_LIMIT)
    items = top_tracks(game, data.get("data") or [])
    if not items:
        logger.info(f"🎯 Quiz: el disco de «{game.name}» no tiene fragmentos")
        return False
    by_id = {str(item.get("id")): item for item in items}
    chosen = _fresh_first(game, list(by_id))[0]
    _mark_heard(game, chosen)
    item = by_id[chosen]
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
    """Pone una de las pistas del juego, con el vídeo del catálogo. Si ya no funciona, la busca en YouTube."""
    videos = dict(game.youtube)
    piece = _fresh_first(game, list(videos))[0]
    _mark_heard(game, piece)  # Aunque luego no cargue: así la próxima vez se prueba otra
    song = Song(title=f"{game.name} - {piece}", webpage_url=f"https://www.youtube.com/watch?v={videos[piece]}",
                thumbnail=f"https://i.ytimg.com/vi/{videos[piece]}/hqdefault.jpg")
    error = await music._prepare_stream(song)
    if error:
        logger.warning(f"🎯 Quiz: el vídeo de «{game.name} - {piece}» no funciona ({error}): {song.webpage_url}")
        try:
            found = pick_video(await asyncio.to_thread(_search, f"{game.name} {piece} OST"), game)
        except Exception as e:
            logger.info(f"🎯 Quiz: no pude buscar «{game.name} - {piece}» en YouTube ({e})")
            return False
        if found is None:
            logger.info(f"🎯 Quiz: no encontré «{game.name} - {piece}» en YouTube")
            return False
        song = Song(title=song.title, webpage_url=found.webpage_url, thumbnail=found.thumbnail,
                    duration=found.duration)
    _set_piece(track, piece)
    track.song, track.link, track.cover = song, song.webpage_url, song.thumbnail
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


async def build_pool(rounds: int) -> List[qc.QuizTrack]:
    """Juegos distintos, unos cuantos más que rondas por si alguno no carga. Cada juego pesa lo que sus canciones."""
    keys = {game.name: random.random() ** (1 / game.songs) for game in GAMES}  # Muestreo por pesos, sin repetir
    return [_track_for(game) for game in sorted(GAMES, key=lambda game: -keys[game.name])[:rounds * 2]]
