"""
Music quiz con una playlist que pega alguien en /quiz (quiz.py): de Spotify, YouTube o Deezer.

- Deezer: sus canciones tal cual, con el fragmento de 30 s y título y artistas limpios (vale también un álbum).
- Spotify: cada canción se busca en Deezer para sonar con su fragmento; las que no aparecen suenan desde
  YouTube, como «Las nuestras», con el título y los artistas de Spotify. De las playlists, las 100 primeras.
- YouTube: suenan desde YouTube, como «Las nuestras» (respuestas buscadas en Deezer o sacadas del vídeo).
"""

import asyncio
import logging
import random
import re
from typing import List, Tuple
from urllib.parse import parse_qs, urlparse

import aiohttp

import quiz_canciones as qc
import spotify
from music import SearchError, Song, search_youtube

logger = logging.getLogger(__name__)

DEEZER_LINK = re.compile(r"/(playlist|album)/(\d+)")
DEEZER_SHORT_HOSTS = ("deezer.page.link", "link.deezer.com", "dzr.page.link")
MATCH_AT_ONCE = 8  # Canciones de Spotify que se buscan en Deezer a la vez (Deezer deja unas 50 cada 5 s)
NAMES = {"deezer": "🔗 Playlist de Deezer", "spotify": "🔗 Playlist de Spotify", "youtube": "🔗 Playlist de YouTube"}


def _host(link: str) -> str:
    try:
        return (urlparse(link).hostname or "").lower()
    except ValueError:
        return ""


def source_of(link: str) -> str:
    """«spotify», «deezer» o «youtube». Lanza RuntimeError si el enlace no es de ninguna."""
    link = link.strip().strip("<>")
    host = _host(link)
    if spotify.is_spotify(link):
        return "spotify"
    if host == "deezer.com" or host.endswith(".deezer.com") or host in DEEZER_SHORT_HOSTS:
        return "deezer"
    if host in ("youtu.be", "youtube.com") or host.endswith(".youtube.com"):
        return "youtube"
    raise RuntimeError("la playlist tiene que ser un enlace de Spotify, YouTube o Deezer")


# ==========================================
# DEEZER
# ==========================================

async def _deezer(link: str) -> List[qc.QuizTrack]:
    async with aiohttp.ClientSession(timeout=qc.TIMEOUT) as session:
        if _host(link) in DEEZER_SHORT_HOSTS:
            async with session.get(link) as response:  # Sigue la redirección hasta el enlace largo
                link = str(response.url)
        match = DEEZER_LINK.search(urlparse(link).path)
        if match is None:
            raise RuntimeError("de Deezer solo valen playlists y álbumes")
        kind, number = match.group(1), int(match.group(2))
        try:
            if kind == "playlist":
                return await qc._deezer_pool(session, ("playlist", number), covers=True)
            album = await qc._get(session, f"album/{number}")  # Las canciones de un álbum no traen su carátula
        except RuntimeError as e:
            raise RuntimeError("no pude leer esa playlist de Deezer (¿es pública?)") from e
    cover = {"cover_medium": album.get("cover_medium") or ""}
    items = [dict(item, album=cover) for item in (album.get("tracks") or {}).get("data") or []]
    return [track for track in map(qc._track_from, items) if track]


# ==========================================
# SPOTIFY
# ==========================================

def _split(song: Song) -> Tuple[str, List[str]]:
    """(título, artistas) de una canción de Spotify, que llega como «Artista, Artista - Título»."""
    artists, _, title = song.title.partition(" - ")
    if not title:
        return song.title, []
    return title, [artist.strip() for artist in artists.split(",") if artist.strip()]


async def _match(session: aiohttp.ClientSession, gate: asyncio.Semaphore, song: Song) -> qc.QuizTrack:
    """La canción en Deezer, si está seguro que es la misma; si no, que suene desde YouTube."""
    title, artists = _split(song)
    query = f'artist:"{artists[0]}" track:"{title}"' if artists else title
    try:
        async with gate:
            data = await qc._get(session, "search", q=query, limit=5)
        for item in data.get("data") or []:
            track = qc._track_from(item)
            if (track and qc.matches(title, track.title)
                    and (not artists or any(qc.matches(artist, track.artists[0]) for artist in artists))):
                return track
    except Exception as e:
        logger.info(f"🎯 Quiz: no pude buscar «{song.title}» en Deezer ({e})")
    return qc.QuizTrack(title=title, artists=artists, link=song.webpage_url, cover=song.thumbnail,
                        song=Song(title=song.title, webpage_url=song.webpage_url, thumbnail=song.thumbnail,
                                  duration=song.duration, search_query=song.search_query))


async def _spotify(link: str, rounds: int) -> List[qc.QuizTrack]:
    songs = await spotify.fetch_songs(link, qc.POOL_SIZE)
    random.shuffle(songs)
    gate = asyncio.Semaphore(MATCH_AT_ONCE)
    async with aiohttp.ClientSession(timeout=qc.TIMEOUT) as session:
        # Solo se buscan las que pueden llegar a sonar
        return list(await asyncio.gather(*(_match(session, gate, song) for song in songs[:rounds * 2])))


# ==========================================
# YOUTUBE
# ==========================================

async def _youtube(link: str) -> List[qc.QuizTrack]:
    if not (parse_qs(urlparse(link).query).get("list") or "/playlist" in urlparse(link).path):
        raise RuntimeError("ese enlace de YouTube no es de una playlist")
    songs = await search_youtube(link, qc.POOL_SIZE)
    return [qc.QuizTrack(title=s.title, artists=[], link=s.webpage_url,
                         song=Song(title=s.title, webpage_url=s.webpage_url, thumbnail=s.thumbnail,
                                   duration=s.duration))
            for s in songs]


# ==========================================
# LO QUE USA EL QUIZ
# ==========================================

async def build_pool(link: str, rounds: int) -> Tuple[str, List[qc.QuizTrack]]:
    """
    (nombre para las tarjetas, canciones de la partida) de una playlist. Lanza RuntimeError con el motivo
    si el enlace no vale o no se pudo leer.
    """
    link = link.strip().strip("<>")
    source = source_of(link)
    try:
        if source == "deezer":
            pool = await _deezer(link)
        elif source == "spotify":
            pool = await _spotify(link, rounds)
        else:
            pool = await _youtube(link)
    except SearchError as e:
        raise RuntimeError(str(e)) from e
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        raise RuntimeError("no pude conectar para leer la playlist") from e
    return NAMES[source], qc.pick(pool, rounds)
