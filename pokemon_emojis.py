"""
Emojis propios del juego de Pokémon, con los gráficos de los juegos: un icono de cada Pokémon, tipos, medallas, objetos,
estados, barra de vida... Discord admite 2000 por aplicación.

- Las imágenes están en datos/emojis/pokemon/ (pk_tipo_fuego.png, pk_medalla_1_3.png, pk_mon_25.png...). Al arrancar,
  el bot sube a su aplicación de Discord las que falten; se reconocen por el nombre.
- Mientras uno no esté subido se usa el emoji normal de respaldo, así que el juego funciona igual sin ellos.
- Para cambiar una imagen ya subida, bórrala en el Developer Portal → la aplicación → Emojis, y reinicia el bot.
- Discord solo los dibuja en los textos y en el emoji de un botón u opción: en una etiqueta, una descripción o el texto
  de un menú sin abrir se vería el código. Ahí van emojis normales.

Gráficos: github.com/PokeAPI/sprites (Pokémon, tipos, medallas y objetos), github.com/smogon/sprites (balls del equipo, género y
categorías), github.com/msikma/pokesprite (cinta de campeón) y PokéRogue (estados en español). La barra de vida está
dibujada a imitación de la de Game Boy Advance. Pokémon es de Nintendo.
"""

import logging
from pathlib import Path
from typing import Dict, Optional

import discord

logger = logging.getLogger(__name__)

FOLDER = Path(__file__).parent / "datos" / "emojis" / "pokemon"
PREFIX = "pk_"  # De los nombres en Discord, para no confundirlos con los demás emojis del bot
MAX_FAILURES = 3

# Emojis normales de respaldo. Los de tipos, zonas y objetos están con sus datos
FALLBACKS = {
    "menu_campamento": "🏕️", "menu_explorar": "🧭", "menu_pc": "📦", "menu_mochila": "🎒", "menu_tienda": "🛒",
    "menu_pokedex": "📕", "menu_viajar": "🗺️", "menu_mt": "💿", "menu_entrenar": "🏋️", "menu_genetica": "🧬",
    "menu_regalo": "🎁", "menu_liga": "👑", "menu_evolucionar": "🌟", "menu_dinero": "💰", "menu_experiencia": "📈",
    "estado_par": "⚡", "estado_slp": "💤", "estado_frz": "🧊", "estado_brn": "🔥", "estado_psn": "☠️", "estado_tox": "☠️",
    "estado_fnt": "💀", "ball_viva": "⚪", "ball_debil": "⚫", "macho": "♂", "hembra": "♀",
}

BAR_SIZE = 7  # Tramos de la barra de vida, sin contar «PS»: con más, en el móvil la cantidad se va a la línea de abajo
_BAR_PARTS = ["ps_inicio"] + [f"ps_{part}{end}" for end in ("", "_fin") for part in (
    "vacia", "verde", "verde_media", "amarilla", "amarilla_media", "roja", "roja_media")]

_found: Dict[str, str] = {}  # Nombre sin prefijo -> el emoji como se escribe en Discord


def emoji(name: str, fallback: Optional[str] = None) -> str:
    """El emoji propio, o el de respaldo si no está subido."""
    return _found.get(name) or (FALLBACKS[name] if fallback is None else fallback)


def health_bar(percent: float) -> str:
    """Barra de vida: verde, amarilla desde la mitad y roja desde el 20 %, como en los juegos."""
    colour, square = (("verde", "🟩") if percent > 50 else ("amarilla", "🟨") if percent > 20 else ("roja", "🟥"))
    least = 1 if percent > 0 else 0
    if not all(part in _found for part in _BAR_PARTS):  # Sin mezclar los propios con los normales
        filled = max(least, round(percent / 12.5))
        return square * filled + "⬛" * (8 - filled)
    halves = max(least, round(percent * 2 * BAR_SIZE / 100))
    bar = [_found["ps_inicio"]]
    for index in range(BAR_SIZE):
        left = halves - 2 * index
        part = colour if left >= 2 else f"{colour}_media" if left == 1 else "vacia"
        bar.append(_found[f"ps_{part}{'_fin' if index == BAR_SIZE - 1 else ''}"])
    return "".join(bar)


def medals(generation: int, count: int) -> str:
    """Las medallas ganadas en una región, en fila. Vacío si falta alguna imagen."""
    own = [_found.get(f"medalla_{generation}_{number}") for number in range(1, count + 1)]
    return "".join(own) if all(own) else ""


async def sync(client: discord.Client):
    """Busca los emojis en la aplicación del bot y sube los que falten (la primera vez tarda unos minutos)."""
    paths = sorted(FOLDER.glob(f"{PREFIX}*.png"), key=lambda path: path.stem.startswith(f"{PREFIX}mon_"))
    files = {path.stem: path for path in paths}  # Los iconos de los Pokémon, que son muchos, al final
    try:
        uploaded = await client.fetch_application_emojis()
    except discord.HTTPException as e:
        return logger.warning(f"🐾 No pude leer los emojis de la aplicación: /pokemon usará emojis normales ({e})")
    for found in uploaded:
        if found.name in files:
            _found[found.name.removeprefix(PREFIX)] = str(found)
            del files[found.name]
    if files:
        logger.info(f"🐾 Subiendo {len(files)} emojis de Pokémon a la aplicación del bot...")
    failures = 0
    for name, path in files.items():
        try:
            created = await client.create_application_emoji(name=name, image=path.read_bytes())
        except (discord.HTTPException, OSError, ValueError) as e:
            failures += 1
            logger.warning(f"🐾 No pude subir el emoji {name}: {e}")
            if failures >= MAX_FAILURES:
                logger.warning("🐾 Dejo de subir emojis de Pokémon: lo intentaré en el próximo arranque")
                break
            continue
        _found[name.removeprefix(PREFIX)] = str(created)
    logger.info(f"🐾 Emojis de Pokémon listos: {len(_found)}")
