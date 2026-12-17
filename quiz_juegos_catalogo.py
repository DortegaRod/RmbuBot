"""
Los juegos de la categoría «🎮 Videojuegos» del music quiz (quiz_juegos.py).

- Cada juego tiene de 3 a 6 canciones, según lo conocido que sea (menos, si no hay más). Todas las canciones
  tienen la misma probabilidad de salir, así que un juego con 6 sale el doble que uno con 3.
- La saga solo sirve para dar medio punto.
- Lo que está en Deezer suena con su disco oficial (`deezer`: el id del disco; `top`: con cuántas pistas). Lo que no está (Nintendo y
  clásicos de Capcom, Konami...) suena de YouTube, con el vídeo de cada pista elegido a mano (`youtube`).
- `composers`: no son respuesta; se enseñan al revelar.
- `aliases`: otros nombres del juego que dan el punto entero; el nombre de la saga da medio (salvo las de
  UNNAMED_SERIES, que son agrupaciones nuestras y no el nombre de una saga).
"""

from dataclasses import dataclass
from typing import Dict, FrozenSet, Tuple

# Agrupaciones que no son el nombre de una saga: escribirlas no da medio punto
UNNAMED_SERIES: FrozenSet[str] = frozenset({"Souls", "Supergiant"})


@dataclass(frozen=True)
class Game:
    name: str
    series: str
    deezer: int = 0
    top: int = 0  # Deezer: cuántas de las pistas más escuchadas del disco pueden sonar
    youtube: Tuple[Tuple[str, str], ...] = ()  # (nombre de la pista, id del vídeo)
    composers: Tuple[str, ...] = ()
    aliases: Tuple[str, ...] = ()

    @property
    def songs(self) -> int:
        """Cuántas canciones suyas pueden sonar."""
        return self.top if self.deezer else len(self.youtube)


def D(name: str, series: str, album: int, top: int, *composers: str, aliases: Tuple[str, ...] = ()) -> Game:
    return Game(name, series, deezer=album, top=top, composers=composers, aliases=aliases)


def Y(name: str, series: str, tracks: Dict[str, str], *composers: str, aliases: Tuple[str, ...] = ()) -> Game:
    return Game(name, series, youtube=tuple(tracks.items()), composers=composers, aliases=aliases)


GAMES: Tuple[Game, ...] = (
    # ---------- Nintendo (YouTube) ----------
    Y("Super Mario Bros.", "Super Mario", {
        "Overworld Theme": "iy3qq7zc4EY", "Underwater Theme": "zc28zcBIX7U", "Starman": "Lw049q22-hY",
        "Underground Theme": "UOwyFPgjPQ4", "Castle Theme": "NPprKd_MCpA", "Ending Theme": "P1dcLvDlbCw",
    }, "Koji Kondo"),
    Y("Super Mario World", "Super Mario", {
        "Overworld Theme": "tAaGKo4XVvM", "Athletic Theme": "R0ZmM-RJDCQ", "Underwater": "prsgdfF7sBM",
        "Castle Theme": "R0aoqbDNKaA", "The Evil King Bowser": "GPKZCpSsoxQ", "Title Theme": "kghAq1Qvafg",
    }, "Koji Kondo"),
    Y("Super Mario 64", "Super Mario", {
        "Bob-omb Battlefield": "bmP3UHXYi28", "Dire, Dire Docks": "Zqa2mgjbOIM",
        "Inside Peach's Castle": "s6e6kuIIuP0", "Bowser's Road": "3WnQBZ6idbU", "Slider": "f64nXt1z4XU",
        "Lethal Lava Land": "vthq62tj5XI",
    },
      "Koji Kondo"),
    Y("Super Mario Sunshine", "Super Mario", {
        "Delfino Plaza": "PRLzXKOiFBc", "Secret Course": "9QN_v-5NJ10", "Bianco Hills": "nx1A1xStMRs",
        "Ricco Harbor": "g54SRiv_0lc", "Gelato Beach": "NiQn5OLNUrM",
    }, "Koji Kondo",
      "Shinobu Tanaka"),
    Y("Super Mario Galaxy", "Super Mario", {
        "Gusty Garden Galaxy": "1bvDHAUv2ak", "Good Egg Galaxy": "56TfZJoZxv8", "Buoy Base Galaxy": "Y9a1cyZbKj4",
        "Space Junk Galaxy": "m2kO_Ffg7i0", "Comet Observatory": "mCd7jJePB0I",
    },
      "Mahito Yokota", "Koji Kondo"),
    Y("Super Mario Odyssey", "Super Mario", {
        "Jump Up, Super Star!": "e9r5hx47kxM", "New Donk City": "6JF89RKOT8Q", "Fossil Falls": "2LQE9FLNK7o",
        "Steam Gardens": "OhogRNHLW30", "Lake Kingdom": "XlwUjaJbE-8", "Break Free": "DNXTxZVZ4UQ",
    },
      "Naoto Kubo", "Shiho Fujii", "Koji Kondo"),
    Y("Mario Kart 64", "Mario Kart", {
        "Rainbow Road": "K5xdue7GFcc", "Raceway": "9ZQ62vEjgjE", "Koopa Troopa Beach": "WGFAPl2uu28",
        "Title Theme": "fVixUpu8V3U", "Kalimari Desert": "KHKzR32XTx0",
    }, "Kenta Nagata"),
    Y("Mario Kart Wii", "Mario Kart", {
        "Coconut Mall": "cscuCIzItZQ", "Rainbow Road": "BjjNdkFGrPI", "Maple Treeway": "i08-uym7o5c",
        "Koopa Cape": "G89au61guSE", "Title Theme": "9at-MMF_X8E", "Luigi Circuit": "MVGgqfxCmr0",
    }, "Asuka Ohta", "Ryo Nagamatsu"),
    Y("Mario Kart 8", "Mario Kart", {
        "Main Theme": "YWkbfwTN46Y", "Rainbow Road": "R2QDnja3WKg", "Mount Wario": "clsH66LqND0",
        "Dolphin Shoals": "UmAO-wkg4U0", "Electrodrome": "dmRczb17ygU", "Big Blue": "16Zq8EMCdZ4",
    }, "Atsuko Asahi", "Shiho Fujii"),
    Y("The Legend of Zelda: Ocarina of Time", "Zelda", {
        "Gerudo Valley": "0hEYvdMoF2g", "Lost Woods": "V9so9y-8Dgk", "Hyrule Field": "s3YA4-mDkPk",
        "Song of Storms": "UtgHZaq0EGs", "Kokiri Forest": "aQ6Fq-LfDZQ", "Zelda's Lullaby": "EPhfbtjqWM8",
    },
      "Koji Kondo", aliases=("Ocarina of Time", "Zelda Ocarina of Time")),
    Y("The Legend of Zelda: Majora's Mask", "Zelda", {
        "Clock Town Day 1": "u2LEuANbk5s", "Termina Field": "EPXwDQumJc4", "Song of Healing": "XDX4ZwUeOok",
        "Majora's Wrath": "JpR2fmDs7xA",
    },
      "Koji Kondo", "Toru Minegishi", aliases=("Majora's Mask", "Zelda Majora's Mask", "Majora")),
    Y("The Legend of Zelda: A Link to the Past", "Zelda", {
        "Overworld": "1WI2CBrE0iw", "Dark World": "sslj06K-Nlw", "Hyrule Castle": "JVsaNbPuvRI",
        "Opening": "JM1j2zp3gx8",
    },
      "Koji Kondo", aliases=("A Link to the Past", "Zelda A Link to the Past")),
    Y("The Legend of Zelda: The Wind Waker", "Zelda", {
        "Dragon Roost Island": "SfaNKs2KZ1o", "Outset Island": "vwMCZ6B499c", "The Great Sea": "TgHgpWj0Uss",
        "Title Theme": "gEoU70DXr90", "Molgera": "wlF0-Qs2xkI",
    },
      "Kenta Nagata", "Hajime Wakai", "Toru Minegishi", "Koji Kondo", aliases=("Wind Waker", "Zelda Wind Waker")),
    Y("The Legend of Zelda: Breath of the Wild", "Zelda", {
        "Main Theme": "tDkjr_cYO6M", "Hyrule Castle": "yFYEzs6Gvsg", "Rito Village": "tgKMf2r96o0",
        "Tarrey Town": "2pGapEXcn30", "Guardian Battle": "jrZq5vPKDEw", "Gerudo Town": "oad-1DT5z9I",
    },
      "Manaka Kataoka", "Yasuaki Iwata", "Hajime Wakai", aliases=("Breath of the Wild", "Zelda Breath of the Wild")),
    Y("The Legend of Zelda: Phantom Hourglass", "Zelda", {
        "Title Theme": "G3gfqPdF7eQ", "Linebeck's Theme": "9bkW2H9iyAY", "In the Dark Dungeon": "YmUzpYaxNIc",
    },
      "Kenta Nagata", "Toru Minegishi", aliases=("Phantom Hourglass", "Zelda Phantom Hourglass")),
    Y("The Legend of Zelda: Spirit Tracks", "Zelda", {
        "Title Theme": "jX7GYMPtCXA", "Overworld Adventure": "izbMZay_8Dk", "Link & Zelda's Duet": "8N21htq8lXQ",
    },
      "Toru Minegishi", "Manaka Tominaga", "Asuka Ohta", aliases=("Spirit Tracks", "Zelda Spirit Tracks")),
    Y("Pokémon Rojo Fuego y Verde Hoja", "Pokémon", {
        "Pallet Town": "dfRLeXXsdnM", "Route 1": "7RBuIWPn4EA", "Lavender Town": "_VD9pkwuHPs",
        "Pokemon Tower": "gGQCMnVjK9g", "Battle Vs Champion": "-4vpdkEkup8",
    },
      "Junichi Masuda", "Go Ichinose", aliases=("Pokémon Rojo Fuego", "Pokémon Verde Hoja", "Rojo Fuego",
                                                 "Verde Hoja", "Pokémon FireRed", "Pokémon LeafGreen", "FireRed", "FRLG",
                                                 "LeafGreen")),
    Y("Pokémon Oro HeartGold y Plata SoulSilver", "Pokémon", {
        "New Bark Town": "Cc7lygQFNeE", "Ecruteak City": "94rCRpeCEQg", "Battle Vs Johto Trainer": "DyKfMtnITfc",
        "Battle Vs Champion & Red": "SYTS2sJWcIs", "National Park": "-UA0PYvNHEM", "Goldenrod City": "qeIbYAEsatI",
    },
      "Go Ichinose", "Junichi Masuda", "Shota Kageyama",
      aliases=("Pokémon HeartGold", "Pokémon SoulSilver", "HeartGold", "SoulSilver", "Pokémon Oro HeartGold",
               "Pokémon Plata SoulSilver", "HGSS")),
    Y("Pokémon Rubí Omega y Zafiro Alfa", "Pokémon", {
        "Littleroot Town": "uYTD2W7Mgxc", "Battle Vs Wally": "9sX_54hHcEE", "Battle Vs Zinnia": "GIn8_Q27WFY",
        "Battle Vs Champion Steven": "UDFWznA_L2k", "Slateport City": "fEQWtJutApQ",
        "Battle Vs Deoxys": "Ubutw8up8m8",
    },
      "Shota Kageyama", "Go Ichinose", "Junichi Masuda",
      aliases=("ROZA", "ORAS", "Pokémon Rubí Omega", "Pokémon Zafiro Alfa", "Rubí Omega", "Zafiro Alfa",
               "Pokémon Omega Ruby", "Pokémon Alpha Sapphire", "Omega Ruby", "Alpha Sapphire")),
    Y("Pokémon Diamante y Perla", "Pokémon", {
        "Route 209": "kBH-AZFUoLM", "Jubilife City": "loMhf2J6UsA", "Battle Vs Cynthia": "rXefFHRgyE0",
        "Battle Vs Dialga/Palkia": "6Mv8AxBTlJ0", "Lake": "Q3hi-lSgky8",
    },
      "Hitomi Sato", "Go Ichinose", "Junichi Masuda",
      aliases=("Pokémon Diamante", "Pokémon Perla", "Pokémon Diamond", "Pokémon Pearl")),
    Y("Pokémon Blanco y Negro", "Pokémon", {
        "Accumula Town": "jQA_2czU5HM", "Nuvema Town": "ThJmSaJFCBo", "Battle Vs N": "O0ajBL15Knk",
        "Driftveil City": "qZnm1A8XP5M", "Route 10": "JhKxbmfwfRw",
    },
      "Shota Kageyama", "Junichi Masuda", "Go Ichinose", "Hitomi Sato",
      aliases=("Pokémon Blanco", "Pokémon Negro", "Pokémon Black", "Pokémon White", "Pokémon Black and White")),
    Y("Pokémon X e Y", "Pokémon", {
        "Lumiose City": "ThV-4Uh4n4U", "Battle Vs Team Flare": "LIsIdfNTC0M", "Battle Vs Elite Four": "AclbLQK1hdA",
        "Snowbelle City": "618n4kdtWd0", "Battle Vs Champion": "xpgQa-TOk0M",
    },
      "Shota Kageyama", "Minako Adachi", "Hitomi Sato", "Junichi Masuda",
      aliases=("Pokémon XY", "Pokémon X y Y", "Pokémon X and Y", "Pokémon X", "Pokémon Y")),
    Y("Pokémon Sol y Luna", "Pokémon", {
        "Hau'oli City": "easwQhT_IUg", "Battle Vs Tapu": "K2Zi5grwt2I", "Battle Vs Gladion": "SLPihi6flA8",
        "Battle Vs Lusamine": "WnaVTcUDQMA", "Battle Vs Elite Four": "Dv7AXRqjTuQ", "Title Screen": "zYUf9AeDoLE",
    },
      "Shota Kageyama", "Junichi Masuda", "Go Ichinose", "Hitomi Sato",
      aliases=("Pokémon Sol", "Pokémon Luna", "Pokémon Sun", "Pokémon Moon", "Pokémon Sun and Moon")),
    Y("Pokémon Espada y Escudo", "Pokémon", {
        "Battle Vs Marnie": "YogtSeb_O9s", "Gym Leader Battle": "quYjN57Tycg", "Battle Tower": "Pvm5yDtaGiY",
        "Battle Vs Bede": "z_TPXbH7ee4", "Ballonlea": "F7vI9kx9qRI", "Wild Area": "bmbsN8ALYZE",
    },
      "Minako Adachi", "Go Ichinose",
      aliases=("Pokémon Espada", "Pokémon Escudo", "Pokémon Sword", "Pokémon Shield",
               "Pokémon Sword and Shield")),
    Y("Pokémon Escarlata y Púrpura", "Pokémon", {
        "Cabo Poco": "e7dIOtry2dU", "Area Zero": "12hoJ1uk4oc", "Battle Vs Nemona": "Hs2i81noxnw",
        "South Province": "HrAh1_y53UU", "Battle Vs Team Star": "uRbDCEJ23WI", "Battle Vs Penny": "yUw36wY8fMw",
    },
      "Toby Fox", "Minako Adachi", "Go Ichinose", "Hitomi Sato",
      aliases=("Pokémon Escarlata", "Pokémon Púrpura", "Pokémon Scarlet", "Pokémon Violet",
               "Pokémon Scarlet and Violet")),
    Y("Kirby Super Star", "Kirby", {
        "Gourmet Race": "Se1uh3PS78Y", "Green Greens": "IRFom8SvKXI", "King Dedede": "6_7jANpP_EQ",
        "Marx": "YnfL3tzFx1Y",
    }, "Jun Ishikawa", "Dan Miyakawa"),
    Y("Kirby's Dream Land", "Kirby", {
        "Green Greens": "twPSaCABakA", "Castle Lololo": "yYsPS4zfCiM", "Bubbly Clouds": "Em1Ux35lxLc",
        "Mt. Dedede": "E9vMny_F1l8",
    }, "Jun Ishikawa"),
    Y("Donkey Kong Country", "Donkey Kong", {
        "Aquatic Ambience": "-5rAjOjTGtc", "DK Island Swing": "eAm9fk39c50", "Jungle Hijinxs": "jjRw9X2Hxro",
        "Fear Factory": "krnF4BeIPUU", "Gang-Plank Galleon": "T0H_gtLBeFo", "Mine Cart Madness": "NmV3zRTZgl4",
    },
      "David Wise", "Eveline Fischer", "Robin Beanland"),
    Y("Donkey Kong Country 2", "Donkey Kong", {
        "Stickerbrush Symphony": "mdPlcKg-qFs", "Forest Interlude": "wxAZfLenfa0", "Mining Melancholy": "4Qp0_NE8M1c",
        "Hot Head Bop": "flAFuldeRV8", "Krook's March": "lw7Dv00zaao", "In a Snow-Bound Land": "Eio1LBm2Z4I",
    }, "David Wise"),
    Y("Super Metroid", "Metroid", {
        "Brinstar": "tVUYyVfydqY", "Lower Norfair": "j9j0oinD6xE", "Maridia": "OvAu58MtF5Y",
    }, "Kenji Yamamoto", "Minako Hamano"),
    Y("Metroid Prime", "Metroid", {
        "Phendrana Drifts": "ZbbUv1hz6mE", "Title Theme": "42u0KB6f5eU", "Tallon Overworld": "V6Ky2BMVWfs",
        "Magmoor Caverns": "QQCZIb0fbt8",
    }, "Kenji Yamamoto", "Kouichi Kyuma"),
    Y("Animal Crossing: New Horizons", "Animal Crossing", {
        "Main Theme": "f0yelOf7rGI", "Resident Services": "UOAhEqP0_P4", "8AM": "5Z_SnNunhdU",
        "Bubblegum K.K.": "q7rsgjlQa5Y", "5PM": "4F59lA8c3lk",
    }, "Kazumi Totaka",
      aliases=("New Horizons",)),
    Y("Animal Crossing: New Leaf", "Animal Crossing", {
        "Main Street": "pfnEkbp9RZs", "Title Theme": "FQCJ_M1uwTA", "7PM": "xYNjxk6iIL0",
        "Able Sisters": "ZJZX0AzS6WA",
    }, "Kazumi Totaka",
      aliases=("New Leaf",)),
    Y("Super Smash Bros. Brawl", "Smash Bros", {
        "Main Theme": "zeKE0NHUtUw", "Final Destination": "Kmwt9ko2_ik", "Battlefield": "1nDMpKYNxLE",
        "Menu": "B9xGacjxuMw",
    }, "Nobuo Uematsu", aliases=("Smash Brawl",)),
    Y("Super Smash Bros. Melee", "Smash Bros", {
        "Menu 1": "z2xxQXcmOeE", "Opening": "Damxx4K_Yo8", "Final Destination": "3Z5Sgc3_ZD8",
        "Break the Targets": "BT6_VRhLzNY",
    }, "Hirokazu Ando", "Shogo Sakai",
      aliases=("Smash Melee",)),
    Y("Super Smash Bros. Ultimate", "Smash Bros", {
        "Lifelight": "EhgDibw7vB4", "Menu": "6znq-EYa8C0", "Battlefield": "VAphC4WpcHA",
        "Final Destination": "YPyGQARCsfI", "Galeem": "WQHT0ZH8_KM", "Dharkon": "dl1mFOK52xs",
    }, "Hideki Sakamoto", aliases=("Smash Ultimate",)),
    Y("Wii Sports", "Wii", {
        "Title Theme": "2qvAxPqy2wA", "Tennis": "A8PY-LkC4TQ", "Bowling Results": "WEGfWyAmHDg",
        "Training": "5ujErMcXiLo", "Boxing": "B6i-DHysISE",
    }, "Kazumi Totaka"),
    Y("Canal Tienda Wii", "Wii", {
        "Wii Shop Channel Theme": "yyjUmv1gJEg",
    }, "Kazumi Totaka", aliases=("Wii Shop Channel", "Wii Shop")),
    Y("Canal Mii", "Wii", {
        "Mii Channel Theme": "po-0n1BKW2w",
    }, "Kazumi Totaka", aliases=("Mii Channel",)),
    Y("Wii Party", "Wii", {
        "Main Menu": "fzepGtfHL9A", "Board Game Island": "5_hLLwLgZJM", "Swap Meet": "Xz4U42sTt-M",
        "Spin-Off": "clQNFa5fg-w",
    }, "Kazumi Totaka"),
    Y("Kirby's Return to Dream Land", "Kirby", {
        "Cookie Country": "C5YNxvk0qyM", "C-R-O-W-N-E-D": "p0BC050QG-Y", "Sky Tower": "mngBMaLi5EA",
    },
      "Jun Ishikawa", "Hirokazu Ando", aliases=("Kirby Return to Dream Land", "Return to Dream Land")),
    Y("Kirby Air Riders", "Kirby", {
        "Starlit Journey": "d4xqU_WFZAg", "City Trial": "u6rtMDjHvCw", "Journey's End": "lvX28BShz-s",
    }, aliases=("Air Riders",)),
    Y("Rhythm Heaven Fever", "Rhythm Heaven", {
        "Karate Man": "YJZ5SERfqeY", "Night Walk": "QhhoPxCWZeg", "Air Rally": "k5s0FzgVWFM",
        "Ringside": "oeQ3oVwKMHg",
    },
      aliases=("Rhythm Heaven", "Rhythm Paradise")),
    Y("Rhythm Heaven (DS)", "Rhythm Heaven", {
        "Built to Scale": "TC8D5vMpoVk", "Lockstep": "YrCTHodtzb4", "DJ School": "AfwNsqXnnek",
    }, aliases=("Rhythm Heaven",)),
    Y("EarthBound", "Mother", {
        "Onett": "XKfXsTkA71I", "Pollyanna": "3RIJ4X6vmoo", "Fourside": "aooHvXEx0EI",
        "Smiles and Tears": "KQVOb1b7iOc", "Sanctuary Guardian": "6M-NkQAo-3E",
    },
      "Keiichi Suzuki", "Hirokazu Tanaka", aliases=("Mother 2",)),
    Y("Mother 3", "Mother", {
        "Love Theme": "TyN4aGJVkKY", "Unfounded Revenge": "_nQa6YY5W8c", "Porky's Theme": "aZzurcQ_Jsw",
    }, "Shogo Sakai"),
    Y("Splatoon", "Splatoon", {
        "Splattack!": "LBQmvJyIKTg", "Seaskape": "fV8gjdA0TAY", "Calamari Inkantation": "UC7wfAKDizU",
        "Maritime Memory": "7Av7zVCBBF0", "Kraken Up": "_bMZmQH7_lQ",
    }, "Toru Minegishi"),
    Y("Splatoon 2", "Splatoon", {
        "Ink Me Up": "LrsAKUnb3Qg", "Fly Octo Fly": "Lq91uNP5y0c", "Now or Never!": "D2l83Lm4m4s",
        "Inkoming!": "9Hw0Gzp4a-U", "Color Pulse": "0CYyFle-At4", "Ebb & Flow": "7M6bUTC7xBk",
    }, "Toru Minegishi"),
    Y("Splatoon 3", "Splatoon", {
        "Anarchy Rainbow": "B0aW3g2j9oQ", "Clickbait": "TcgVxTIP1MM", "Calamari Inkantation 3MIX": "UnwEna-OmYY",
        "Anarchy Splatcast": "mb_UUldGWA4", "Toxic Anoxic": "QCt2u9an4fA",
    }, "Toru Minegishi"),
    Y("Paper Mario", "Paper Mario", {
        "Main Theme": "eH1a-QQhFdk", "Toad Town": "dwGpl95zqCY", "Goomba Village": "ex4si2cHP94",
        "Bowser's Rage": "3vB62xLlXW8",
    }, "Yuka Tsujiyoko", aliases=("Paper Mario 64",)),
    Y("Paper Mario: The Thousand-Year Door", "Paper Mario", {
        "Rogueport": "vorb8NGdGnc", "Battle Theme": "2evKC43wLxU", "Main Theme": "g85qitETTlI",
        "Glitzville": "U2vd2Inl8kU",
    },
      "Yoshito Hirano", "Yuka Tsujiyoko", aliases=("The Thousand-Year Door", "Thousand Year Door", "Paper Mario TTYD")),
    Y("Xenoblade Chronicles", "Xenoblade", {
        "Gaur Plain": "UDJtsfR51To", "Engage the Enemy": "xi0M9SIaLb4", "Mechanical Rhythm": "nXafUA1laIU",
        "You Will Know Our Names": "5aPA7gBY1ek",
    }, "Yasunori Mitsuda", "ACE+", "Manami Kiyota",
      "Yoko Shimomura", aliases=("Xenoblade", "Xenoblade 1", "Xenoblade Chronicles 1")),
    Y("Xenoblade Chronicles 2", "Xenoblade", {
        "Gormott": "60Ih-D49QJE", "Counterattack": "aElM_uHL00E", "Mor Ardain": "Tx3AbguQZHU",
        "Incoming!": "zukZtQQ2hDU", "Drifting Soul": "cvTb1VgABw8",
    }, "Yasunori Mitsuda", "ACE",
      "Kenji Hiramatsu", "Manami Kiyota", aliases=("Xenoblade 2",)),
    Y("Xenoblade Chronicles 3", "Xenoblade", {
        "Moebius Battle": "4xUQ19X9nB4", "Keves Battle": "bNIkUoWoMFo", "A Life Sent On": "YNYXLWYcu-A",
    }, "Yasunori Mitsuda",
      "ACE", "Kenji Hiramatsu", "Manami Kiyota", "Mariam Abounnasr", aliases=("Xenoblade 3",)),
    Y("Fire Emblem: Three Houses", "Fire Emblem", {
        "Edge of Dawn": "3tyItXMM-qs", "Fodlan Winds": "u4kd_d1IwGs", "The Apex of the World": "ydigUA_gyso",
    },
      "Takeru Kanazaki", "Hiroki Morishita", "Rei Kondoh", aliases=("Three Houses",)),
    Y("Mario & Luigi: Superstar Saga", "Mario & Luigi", {
        "Battle Theme": "Rr70dLy5yKg", "Cackletta": "ILTniu8P14Q", "Teehee Valley": "OqwvL93AY18",
    },
      "Yoko Shimomura", aliases=("Superstar Saga",)),
    Y("Mario & Luigi: Bowser's Inside Story", "Mario & Luigi", {
        "Tough Guy Alert!": "DW6ECP1doRk", "Battle Theme": "mqSem0HtHXM", "The Grand Finale": "d5896RSZl4o",
        "In the Final": "HQ0aGtml2uc", "Deep Castle": "Yk0lZorU3ns",
    },
      "Yoko Shimomura", aliases=("Bowser's Inside Story",)),
    Y("Mario & Luigi: Dream Team", "Mario & Luigi", {
        "Try, Try Again": "4Uaid7FOMIw", "Battle Theme": "oov8IwmNptg", "Adventure's End": "g4mib-ltBVs",
        "Size Up Your Enemy": "mI8fnvHFiCY",
    }, "Yoko Shimomura",
      aliases=("Dream Team",)),
    Y("Luigi's Mansion", "Luigi's Mansion", {
        "Main Theme": "nrYC6Ww8shc", "Luigi's Mansion Theme": "0uaIuzOaWpk", "Professor E. Gadd": "50uUuVyq5m4",
        "Ending": "bzAQHxfYYI4",
    }, "Kazumi Totaka",
      aliases=("Luigi's Mansion 1",)),
    Y("Luigi's Mansion 2", "Luigi's Mansion", {
        "Gloomy Manor": "agSLWqOPX0g", "Main Theme": "WwMoNtP6wCo", "Haunted Towers": "6MaZBD9xJPA",
        "Secret Mine": "nUT-aE9YNWg", "Treacherous Mansion": "54rxWPA1hSs",
    }, aliases=("Luigi's Mansion Dark Moon",
                                                                                         "Dark Moon")),
    Y("Luigi's Mansion 3", "Luigi's Mansion", {
        "Main Theme": "6Q_BoZ7zJU4", "Hotel Lobby": "QCev9aUxobA", "DJ Phantasmagloria": "e2sufZg0yXw",
        "King Boo": "buxTuQL953E", "Garden Suites": "ec-etgqf-CI",
    }),
    Y("Pikmin", "Pikmin", {
        "Forest of Hope": "hAuV04rbli8", "Main Theme": "cuxI1uRm5bQ", "The Impact Site": "vL892vJJ9Mw",
    }, "Hajime Wakai", aliases=("Pikmin 1",)),
    Y("Pikmin 2", "Pikmin", {
        "Awakening Wood": "U3vDqEBXZ7w", "Title Theme": "ALuTXLH5_6M", "Wistful Wild": "6RsNJwSwyI8",
        "Submerged Castle": "fL9lHzeNDgs",
    }, "Hajime Wakai"),
    Y("Pikmin 3 Deluxe", "Pikmin", {
        "Main Theme": "7v5UksAJ-q4", "Tropical Wilds": "Eg49n5R9cKQ", "Twilight River": "VtTbUMtOxqM",
    }, "Asuka Hayazaki", "Atsuko Asahi",
      aliases=("Pikmin 3",)),
    Y("Super Paper Mario", "Paper Mario", {
        "Flipside": "7StpRx7q8IE", "The Ultimate Show": "-OOSQkc7JSU", "Castle Bleck": "BQ7DedZjb3s",
        "Brobot Battle": "866MCensE9A",
    }),
    Y("Paper Mario: The Origami King", "Paper Mario", {
        "Main Theme": "0y5p93x87c4", "Autumn Mountain": "6Cm4zNQD5gY", "Battle Theme": "A3_ut4-O8fo",
    }, aliases=("The Origami King",
                                                                                         "Origami King")),

    # ---------- Clásicos que no están en Deezer (YouTube) ----------
    Y("Mega Man 2", "Mega Man", {
        "Dr. Wily Stage 1": "aTbfpkByIM8", "Title Theme": "ZT9DST_M_g8", "Air Man Stage": "IhK4D3ytYMc",
        "Bubble Man Stage": "FEULEvmq7yE", "Flash Man Stage": "26MopY4DTZU",
    }, "Takashi Tateishi",
      aliases=("Megaman 2",)),
    Y("Mega Man X", "Mega Man", {
        "Central Highway": "8F2jf0NRl2Y", "Storm Eagle Stage": "VDcNhkVxjmM", "Spark Mandrill Stage": "wdvJtSroRSw",
    }, "Setsuo Yamamoto",
      aliases=("Megaman X",)),
    Y("Street Fighter II", "Street Fighter", {
        "Ken Stage": "-14W5XTqL5U", "Ryu Stage": "wkdz9hl-cVQ", "Chun-Li Stage": "GYkZRFpKS48",
        "Vega Stage": "MhZ1QzuPyiE", "Player Select": "EK8zeX79uD8", "Guile Stage": "nSsggxGdFpM",
    }, "Yoko Shimomura", "Isao Abe"),
    Y("Metal Gear Solid", "Metal Gear", {
        "Encounter": "DebmlHgAvko", "Duel": "rad3r9sjVSM", "The Best Is Yet to Come": "6miaTf1gF4g",
        "Rex's Lair": "synBp17IGfo", "Enclosure": "E7m8M6Y7jZE", "Main Theme": "zqqq8uqSDnk",
    }),
    Y("Castlevania: Symphony of the Night", "Castlevania", {
        "Dracula's Castle": "dh1qqLbuBww", "Lost Painting": "IYwS6481oQk", "Wood Carving Partita": "jL0UoyFS7Ww",
    },
      "Michiru Yamane", aliases=("Symphony of the Night",)),
    Y("Castlevania", "Castlevania", {
        "Vampire Killer": "btgi3TPL3AE", "Wicked Child": "E7PFm7mrdVY", "Out of Time": "NJjoZccwV8s",
        "Heart of Fire": "gbeODUgr-uM",
    }, "Kinuyo Yamashita"),
    Y("Dragon Quest VIII", "Dragon Quest", {
        "Overture": "_b8g94YvBQg", "Strange World": "WLSGZdNgiLo", "War Cry": "ts3G32dV6ZU",
        "Heavenly Flight": "OlN7mbkslXo",
    }, "Koichi Sugiyama"),
    Y("Dragon Quest XI", "Dragon Quest", {
        "Overture": "waH3uNlwMo4", "Battle Theme": "D7N7dDp7_mg", "Unflinchable Courage": "uCP57ThXD-c",
        "Village Hidden in a Mountain": "lpjaTzzhrpM",
    }, "Koichi Sugiyama"),
    Y("Tetris", "Tetris", {
        "Type A": "z3ZiVn5L9vM", "Type B": "fpzQmF_2qwo", "Type C": "p2r7Co7Fl_g", "Title Theme": "uIGu9JM_14U",
    }, "Hirokazu Tanaka", aliases=("Tetris Game Boy",)),
    Y("GTA: San Andreas", "GTA", {
        "Theme": "W4VTq0sa9yg", "Loading Themes": "-7HxZXaqkiI",
    }, "Michael Hunter", aliases=("Grand Theft Auto San Andreas", "San Andreas")),
    Y("GTA IV", "GTA", {
        "Soviet Connection": "93TW692tQb8", "Pause Menu": "2gOZM2ghGCI", "Loading Screen": "xh40QxwZz7Q",
    }, "Michael Hunter", aliases=("Grand Theft Auto IV",)),
    Y("Gran Turismo", "Gran Turismo", {
        "Moon Over the Castle": "kQMlzcbfz0I", "Car Select": "ADkiLVm49ME", "Arcade Mode": "X93vosGkHk8",
        "As Heaven Is Wide": "0uS-JewK3i8", "Lose Control": "sGdDaH4wtxY",
    }, "Masahiro Andoh"),
    Y("Phoenix Wright: Ace Attorney", "Ace Attorney", {
        "Objection! 2001": "ANcuqk7x33o", "Pressing Pursuit ~ Cornered": "UxnvGDK0WGM",
        "Questioning ~ Moderato 2001": "9_sAzyTCZzQ", "Pressing Pursuit ~ Variation": "lAWdWk6a2gg",
        "Trial": "UEGVxLs6Sr0",
    },
      "Masakazu Sugimori", aliases=("Phoenix Wright", "Ace Attorney", "Gyakuten Saiban")),
    Y("Phoenix Wright: Ace Attorney - Justice for All", "Ace Attorney", {
        "Pressing Pursuit ~ Cross-Examine": "7Cl98sQPDhU", "Objection! 2002": "36pwF_fh5b0", "Trial": "_HaMSS7-lwQ",
        "Questioning ~ Allegro": "gBfFRGY-vto",
    },
      "Naoto Tanaka", aliases=("Justice for All", "Ace Attorney 2", "Phoenix Wright 2")),
    Y("Phoenix Wright: Ace Attorney - Trials and Tribulations", "Ace Attorney",
      {
        "Godot ~ The Fragrance of Dark Coffee": "2DTjNriHboA", "Pressing Pursuit ~ Cornered 2004": "hU6SWlTmapk",
        "Objection! 2004": "lpSpJqFVMtc", "Questioning ~ Allegro 2004": "b6pvnwwbNFA",
    }, "Noriyuki Iwadare",
      aliases=("Trials and Tribulations", "Ace Attorney 3", "Phoenix Wright 3")),
    Y("Apollo Justice: Ace Attorney", "Ace Attorney", {
        "Objection! 2007": "SR6JTUWn_yE", "Pressing Pursuit ~ Cornered": "sxqnm2M4xC0", "Trial": "w_lPgaV2bXw",
        "Trance Logic": "MfG8_1JpEcs",
    }, "Toshihiko Horiyama",
      aliases=("Apollo Justice", "Ace Attorney 4")),
    Y("Ace Attorney Investigations: Miles Edgeworth", "Ace Attorney",
      {
        "Miles Edgeworth ~ Objection! 2009": "pTwkH3prwzE", "Pursuit ~ Lying Coldly": "7JveQT6DfYk",
        "Yatagarasu": "s9bFuPeFBQw", "Confrontation ~ Presto": "pucxhTspFrQ",
    }, "Noriyuki Iwadare",
      aliases=("Ace Attorney Investigations", "Miles Edgeworth", "Investigations")),
    Y("Ace Attorney Investigations 2: Prosecutor's Gambit", "Ace Attorney",
      {
        "Pursuit ~ Uncover the Truth": "T7aGc4jUsZw", "Objection! 2011": "lzqSbATZbP0",
        "Eddie Fender ~ Wisecracking Candor": "CksFbpW7mXg", "Verity Gavèlle ~ Goddess of Justice": "PpYmXdIlevw",
    }, "Yasuko Yamada",
      aliases=("Ace Attorney Investigations 2", "Prosecutor's Gambit", "Investigations 2")),
    Y("Inazuma Eleven", "Inazuma Eleven", {
        "Raimon Junior High": "P54cRLJ2O7o", "Formal Game": "rFgjXwLXLFs", "Royal Academy Rumble": "VdO5GtIp5Vw",
    },
      "Yasunori Mitsuda", aliases=("Inazuma Eleven 1", "Inazuma 1")),
    Y("Inazuma Eleven 2", "Inazuma Eleven", {
        "Lightning Strikes!": "Z1YgKiAuxeE", "The Power of Raimon!": "Av2PoNp1Nes",
        "Winter Wonderland": "rS5GyWNKIYk",
    },
      "Yasunori Mitsuda", aliases=("Inazuma 2", "Inazuma Eleven 2 Tormenta de Fuego", "Tormenta de Fuego",
                                   "Inazuma Eleven 2 Ventisca Eterna", "Ventisca Eterna")),
    Y("Inazuma Eleven 3", "Inazuma Eleven", {
        "The Champions": "g-JViDV_dIY", "Champions of Asia": "ljq5omXCsdI", "Inazuma Japan": "nA_Eq06TnaY",
        "Champions of the World": "tjIQyTbsRus",
    },
      "Yasunori Mitsuda", aliases=("Inazuma 3", "Inazuma Eleven 3 Rayo Celeste", "Rayo Celeste",
                                   "Inazuma Eleven 3 Fuego Explosivo", "Fuego Explosivo",
                                   "Inazuma Eleven 3 La Amenaza del Ogro", "La Amenaza del Ogro")),
    Y("Yakuza 0", "Yakuza", {
        "Baka Mitai": "g3jCAyPai2Y", "Pledge of Demon": "ApreCAQiZ4w", "Friday Night": "DfEnIFV2-mc",
        "Bubble": "GV3mvVH0zb0", "Archnemesis": "zqDEVlWlls0", "Receive You": "vurwitwpuUU",
    }, aliases=("Like a Dragon 0",)),
    Y("Hotline Miami", "Hotline Miami", {
        "Hydrogen": "84q83skr_tk", "Paris": "8wXRvvGr8Ug", "Crystals": "QXkSYSPTpj4", "Miami": "IKuA-m_6eOo",
        "Knock Knock": "9o4LKzaMaOo", "Miami Disco": "17Wmb823Mgc",
    }),
    Y("Hotline Miami 2: Wrong Number", "Hotline Miami", {
        "Roller Mobster": "qyfJlcrN09w", "Dust": "vsZtCLMsevM", "Le Perv": "BzuPI7tk9B8", "Divide": "JflsBihO_MQ",
        "Decade Dance": "agCiXI8kZjE",
    },
      aliases=("Hotline Miami 2", "Wrong Number")),
    Y("Geometry Dash", "Geometry Dash", {
        "Stereo Madness": "1WpR8F2pcxg", "Back on Track": "r8n2xa4A6KI", "Polargeist": "FzCPTTw8F2k",
        "Dry Out": "TevhzWHz3WE", "Clutterfunk": "SkSe6Lyw3tk", "Electrodynamix": "kCShJv4k-pc",
    }),
    Y("Spelunky 2", "Spelunky", {
        "Dwelling": "mDUw5gdc35U", "Jungle": "WFAgcnholG0", "Volcana": "5-wDSFbDcVY",
    }, "Eirik Suhrke"),
    Y("Rhythm Doctor", "Rhythm Doctor", {
        "Samurai Techno": "6L3A34eE65U", "Battleworn Insomniac": "hiFDYMey-ys", "All The Times": "H5KAQnmTduQ",
    }),
    Y("Return of the Obra Dinn", "Return of the Obra Dinn", {
        "Main Theme": "0asI8EoYy-E", "Loose Cargo": "naADtpMzX5Q", "Soldiers of the Sea": "GadL-6wpp3U",
    }, "Lucas Pope", aliases=("Obra Dinn",)),
    Y("Project Zomboid", "Project Zomboid", {
        "Main Theme": "vIvXIvCn2UA", "The Zombie Threat": "R1BYNLJInhE", "Barricading": "DXTg0tTFgaQ",
        "Maybe Not": "9SWEdSsIkmg",
    }, aliases=("Zomboid",)),
    Y("Castle Crashers", "Castle Crashers", {
        "Four Brave Champions": "Rlo3hDX2qI0", "Rage of the Champions": "9wMjq58Fjvo", "Space Pirates": "7HSritifpTI",
        "Simple Sight": "VK_mZFdo-hY", "The Show": "hsrjhl8_m_Q",
    }),
    Y("SCP: Containment Breach", "SCP", {
        "Menu Ambience": "hY4r7menoek", "Anxiety": "qO1WG3P1T0I", "The Dread": "FHtCVu3JYPM",
        "Bump in the Night": "As_-OhpmT5Y", "Blue Feather": "J14gqBgPbkI",
    },
      aliases=("SCP Containment Breach", "Containment Breach")),
    Y("SCP: Secret Laboratory", "SCP", {
        "The Final Flash of Existence": "CiJDfcadZMk", "Melancholy": "J0DfhW9sqQU", "We Gotta Run": "keC6yd7hQWg",
        "Blind Rage": "Eg4rgSDX3bU",
    }, aliases=("SCP Secret Lab", "Secret Laboratory", "Secret Lab", "SCP SL", "SCPSL")),
    Y("DOOM Eternal", "DOOM", {
        "The Only Thing They Fear Is You": "kpnW68Q8ltc", "Cultist Base": "24W_dmJIqfA", "Meathook": "hT9ZwQKowuk",
        "Hell on Earth": "6_wrVfEOb5k", "The Doom Hunter": "wj0ts9gwvbs", "Gladiator": "p3wS--z5qC4",
    },
      "Mick Gordon"),
    Y("Call of Duty Zombies", "Call of Duty", {
        "115": "vK_uuXRtP2Q", "Damned": "mdLbVX6bErI", "Abracadavre": "r29dl4bD75o",
        "Beauty of Annihilation": "0RPxcUVXKvo", "Archangel": "p0eqpnQ5gEU", "Carrion": "XGuhbZdnuFA",
    },
      "Kevin Sherwood", aliases=("CoD Zombies", "Black Ops Zombies", "Call of Duty Black Ops Zombies")),
    Y("Fortnite", "Fortnite", {
        "Chapter 3 Island Theme": "xXMbO5PLjZM", "Main Menu Theme": "bBfgS9XvWME",
        "Lord of the Wasteland": "WZsdEpLoy6Y", "Season 3 Lobby Music": "Zh6xz3xs8xc", "Take the L": "89coO602JNQ",
        "Orange Justice": "IPG_z8PUYHs",
    }),
    Y("Among Us", "Among Us", {
        "Main Theme": "o7oKN3IkO4M", "Lobby Theme": "4XLUYeMgWDc",
    }),
    Y("ARK: Survival Evolved", "ARK", {
        "Main Theme": "FDqXO7XOw7c", "Scorched Earth Theme": "WcZXyG6plXA", "Aberration Theme": "68OV1h0jrY0",
        "Extinction Theme": "BKiw7LkfuWw", "Genesis Theme": "WkW7TwuCs9M",
    }, "Gareth Coker",
      aliases=("ARK Survival Evolved", "ARK Survival")),
    Y("Umamusume: Pretty Derby", "Umamusume", {
        "Umapyoi Legend": "eAkxxgEHEmg", "Make debut!": "_6rP_HS0ox4", "Winning the Soul": "HXGJPLpwfmY",
    },
      aliases=("Umamusume", "Uma Musume", "Uma Musume Pretty Derby")),
    Y("Desafío Champions Sendokai", "Sendokai", {
        "Opening 2": "eyrfZFIMQ5g", "Ending": "lEzW5fLrBTc", "Opening 1": "x1Njh9PPe6s",
    },
      aliases=("Sendokai", "Sendokai Champions", "Desafio Champions Sendokai")),
    Y("ARMS", "ARMS", {
        "Main Theme": "2x_iGJ3ib3w", "Ribbon Girl": "9iZy86c9f3A", "Ninjara": "Uo5BfWtUxLk",
    }),
    Y("Rocket League", "Rocket League", {
        "Rocket League Theme": "YH9OKhglBmU", "Firework": "KSFVuMT77eg", "Seeing What's Next": "U0cDa4rewbc",
        "All I Need": "QHVREB6fdvI",
    }),
    Y("Golf It!", "Golf It!", {
        "Main Menu": "8gYcv1z76yo", "Grasslands": "4QXxqmuBQTw", "Winterland": "LFQ-airSB4U",
        "Deep Blue": "8raa-C4J3HM",
    }, "Christoph Paul Börner", aliases=("Golfit",)),
    Y("Snipperclips", "Snipperclips", {
        "Noisy Notebook A": "mEZ7o7UQY94", "Noisy Notebook C": "fUFHkjTbulA", "Silly Science A": "RBvIW7wVEt4",
        "Cosmic Comics A": "rnHuJOeYqig",
    }, aliases=("Snipperclips Plus",)),
    Y("Lethal Company", "Lethal Company", {
        "Menu Theme": "ooSEwO5I5SE", "Icecream Song": "S8V5fySc_6o", "Boombox Song 5": "TgcE-0NcfP0",
        "Boombox Song 1": "yl-_Lpk6MjM", "Jester Music Box": "JAB0MyszlpQ", "Company Building Music": "5F29rb2grns",
    }, "Zeekerss"),
    Y("FIFA 17", "FIFA", {
        "Youth": "3CmSOSsQxuo", "Send Them Off!": "suKEtciVBvk", "Move": "Dvxn-YF4Ck0", "Shelter": "ggub_6-S9qU",
    }),

    # ---------- Square Enix ----------
    D("Final Fantasy VI", "Final Fantasy", 417709657, 4, "Nobuo Uematsu", aliases=("FF6", "FFVI")),
    D("Final Fantasy VII", "Final Fantasy", 417708637, 6, "Nobuo Uematsu", aliases=("FF7", "FFVII")),
    D("Final Fantasy VIII", "Final Fantasy", 417820437, 3, "Nobuo Uematsu", aliases=("FF8", "FFVIII")),
    D("Final Fantasy IX", "Final Fantasy", 683375001, 3, "Nobuo Uematsu", aliases=("FF9", "FFIX")),
    D("Final Fantasy X", "Final Fantasy", 417821207, 4, "Nobuo Uematsu", "Masashi Hamauzu", "Junya Nakano",
      aliases=("FF10", "FFX")),
    D("Final Fantasy XIV", "Final Fantasy", 417710447, 5, "Masayoshi Soken", "Nobuo Uematsu", aliases=("FF14", "FFXIV")),
    D("Final Fantasy XVI", "Final Fantasy", 619306721, 3, "Masayoshi Soken", aliases=("FF16", "FFXVI")),
    D("Kingdom Hearts", "Kingdom Hearts", 402990947, 5, "Yoko Shimomura"),
    D("Kingdom Hearts II", "Kingdom Hearts", 402659637, 6, "Yoko Shimomura"),
    D("NieR:Automata", "NieR", 417822547, 5, "Keiichi Okabe", aliases=("Nier Automata",)),
    D("NieR Replicant", "NieR", 955282131, 3, "Keiichi Okabe"),
    D("Octopath Traveler", "Octopath Traveler", 417620187, 3, "Yasunori Nishiki"),

    # ---------- Atlus, Sega ----------
    D("Persona 3", "Persona", 550065052, 5, "Shoji Meguro", aliases=("Persona 3 Reload",)),
    D("Persona 4", "Persona", 208607132, 5, "Shoji Meguro"),
    D("Persona 5", "Persona", 208605972, 6, "Shoji Meguro"),
    D("Sonic the Hedgehog", "Sonic", 236706292, 6, "Masato Nakamura", aliases=("Sonic", "Sonic 2", "Sonic the Hedgehog 2")),
    D("Sonic Adventure", "Sonic", 292645832, 5, "Jun Senoue"),
    D("Sonic Adventure 2", "Sonic", 292645732, 6, "Jun Senoue"),
    D("Sonic Mania", "Sonic", 207586582, 6, "Tee Lopes"),
    D("Sonic Generations", "Sonic", 207584462, 6),
    D("Yakuza: Like a Dragon", "Yakuza", 400744477, 4, aliases=("Like a Dragon",)),
    D("Shenmue", "Shenmue", 207585872, 3),
    D("Jet Set Radio", "Jet Set Radio", 207584072, 3, "Hideki Naganuma"),

    # ---------- Capcom ----------
    D("Street Fighter 6", "Street Fighter", 462640965, 5),
    D("Resident Evil", "Resident Evil", 560718822, 6, aliases=("Biohazard",)),
    D("Resident Evil 4", "Resident Evil", 487254415, 6, aliases=("Biohazard 4",)),
    D("Resident Evil Village", "Resident Evil", 560704502, 5, aliases=("Resident Evil 8", "Biohazard Village")),
    D("Monster Hunter World", "Monster Hunter", 561547462, 4, aliases=("Monster Hunter World Iceborne",)),
    D("Monster Hunter Wilds", "Monster Hunter", 788902091, 4),
    D("Devil May Cry", "Devil May Cry", 560718952, 5, aliases=("Devil May Cry 1", "DMC", "DMC1", "DMC 1")),
    D("Devil May Cry 3", "Devil May Cry", 560718182, 6, aliases=("DMC3", "DMC 3", "Devil May Cry 3 Dante's Awakening")),
    D("Devil May Cry 4", "Devil May Cry", 561548052, 5, aliases=("DMC4", "DMC 4")),
    D("Devil May Cry 5", "Devil May Cry", 560710942, 6, aliases=("DMC5", "DMC 5")),

    # ---------- Bandai Namco, FromSoftware, Konami ----------
    D("Pac-Man Championship Edition", "Pac-Man", 480835505, 3),
    D("Pac-Mania", "Pac-Man", 586816142, 3),
    D("Tekken 3", "Tekken", 528757042, 3),
    D("Tekken 7", "Tekken", 528028342, 5),
    D("Katamari Damacy", "Katamari", 557072802, 3),
    D("Dark Souls", "Souls", 664124241, 5, "Motoi Sakuraba"),
    D("Dark Souls III", "Souls", 664141631, 5, "Motoi Sakuraba", "Yuka Kitamura"),
    D("Elden Ring", "Souls", 351595207, 6),
    D("Bloodborne", "Souls", 206840502, 6),
    D("Silent Hill 2", "Silent Hill", 85049432, 5, "Akira Yamaoka"),
    D("Silent Hill 3", "Silent Hill", 85049672, 3, "Akira Yamaoka"),
    D("Metal Gear Solid 3: Snake Eater", "Metal Gear", 861069962, 6, aliases=("Metal Gear Solid 3", "Snake Eater", "MGS3")),

    # ---------- PlayStation ----------
    D("God of War", "God of War", 60932152, 4, "Bear McCreary"),
    D("God of War Ragnarök", "God of War", 369191727, 5, "Bear McCreary"),
    D("God of War III", "God of War", 207000572, 6),
    D("The Last of Us", "The Last of Us", 6634408, 6, "Gustavo Santaolalla"),
    D("The Last of Us Part II", "The Last of Us", 153951792, 6, "Gustavo Santaolalla"),
    D("Uncharted", "Uncharted", 206998052, 4, "Greg Edmonson", aliases=("Uncharted Drake's Fortune", "Drake's Fortune",
                                                                      "Uncharted 1")),
    D("Uncharted 2", "Uncharted", 206992382, 3, "Greg Edmonson"),
    D("Uncharted 3", "Uncharted", 206975422, 3, "Greg Edmonson", aliases=("Drake's Deception",)),
    D("Uncharted 4", "Uncharted", 207000562, 5, "Henry Jackman"),
    D("Crash Bandicoot", "Crash Bandicoot", 190092182, 5, aliases=("Crash", "Crash Bandicoot N. Sane Trilogy")),
    D("Spyro the Dragon", "Spyro", 477107145, 3, "Stewart Copeland", aliases=("Spyro",)),
    D("Ghost of Tsushima", "Ghost of Tsushima", 157960282, 4, "Ilan Eshkeri", "Shigeru Umebayashi"),
    D("Ghost of Yōtei", "Ghost of Tsushima", 817743061, 3, "Toma Otowa", aliases=("Ghost of Yotei",)),
    D("Horizon Zero Dawn", "Horizon", 420840767, 4, "Joris de Man"),
    D("Death Stranding", "Death Stranding", 116876582, 4, "Ludvig Forssell"),
    D("Gran Turismo 7", "Gran Turismo", 639292551, 3),
    D("Marvel's Spider-Man", "Spider-Man", 73301712, 5, "John Paesano",
      aliases=("Spider-Man", "Spiderman", "Spider-Man PS4")),
    D("Marvel's Spider-Man: Miles Morales", "Spider-Man", 183680942, 4, "John Paesano",
      aliases=("Spider-Man Miles Morales", "Spiderman Miles Morales", "Miles Morales")),

    # ---------- Xbox, Valve, Blizzard ----------
    D("Halo", "Halo", 430056807, 5, "Martin O'Donnell", "Michael Salvatori", aliases=("Halo Combat Evolved",)),
    D("Halo 2", "Halo", 430048987, 5, "Martin O'Donnell", "Michael Salvatori"),
    D("Halo 3", "Halo", 430144257, 5, "Martin O'Donnell", "Michael Salvatori"),
    D("Gears of War", "Gears of War", 244313422, 4, "Kevin Riepl"),
    D("Minecraft", "Minecraft", 894481382, 6, "C418"),
    D("Minecraft (Volume Beta)", "Minecraft", 894481492, 3, "C418"),
    D("Half-Life", "Half-Life", 956350001, 5, "Kelly Bailey"),
    D("Half-Life 2", "Half-Life", 956350041, 5, "Kelly Bailey"),
    D("Portal 2", "Portal", 956350181, 6, "Mike Morasky", aliases=("Portal",)),
    D("World of Warcraft", "Warcraft", 747092301, 5, aliases=("WoW",)),
    D("Warcraft III", "Warcraft", 1065147041, 4, aliases=("Warcraft 3", "The Frozen Throne")),
    D("Diablo IV", "Diablo", 746678981, 4, aliases=("Diablo 4",)),
    D("Overwatch", "Overwatch", 747066971, 5, "Derek Duke", aliases=("Overwatch 2",)),

    # ---------- Rockstar, Bethesda, CD Projekt, EA, Ubisoft ----------
    D("Red Dead Redemption", "Red Dead Redemption", 377012767, 5, "Bill Elm", "Woody Jackson"),
    D("Red Dead Redemption 2", "Red Dead Redemption", 103076882, 6, "Woody Jackson", aliases=("RDR2",)),
    D("The Elder Scrolls V: Skyrim", "The Elder Scrolls", 846676982, 6, "Jeremy Soule", aliases=("Skyrim",)),
    D("The Elder Scrolls IV: Oblivion", "The Elder Scrolls", 917537181, 6, "Jeremy Soule", aliases=("Oblivion",)),
    D("Fallout 3", "Fallout", 846002542, 6, "Inon Zur"),
    D("Fallout 4", "Fallout", 850235822, 6, "Inon Zur"),
    D("Fallout: New Vegas", "Fallout", 846054202, 5, "Inon Zur", aliases=("New Vegas",)),
    D("DOOM", "DOOM", 941543521, 6, "Mick Gordon", aliases=("Doom 2016",)),
    D("The Witcher 3", "The Witcher", 54723492, 6, "Marcin Przybyłowicz", aliases=("Witcher 3", "The Witcher 3 Wild Hunt")),
    D("Cyberpunk 2077", "Cyberpunk", 191001362, 6, "Marcin Przybyłowicz", "P.T. Adamczyk"),
    D("Battlefield 3", "Battlefield", 69555672, 5, "Johan Skugge", "Jukka Rintamäki"),
    D("Battlefield 4", "Battlefield", 69555502, 5, "Johan Skugge", "Jukka Rintamäki"),
    D("Mass Effect", "Mass Effect", 108889842, 5, "Jack Wall", "Sam Hulick"),
    D("Mass Effect 2", "Mass Effect", 155695602, 5, "Jack Wall"),
    D("Need for Speed: Most Wanted", "Need for Speed", 120719342, 6, aliases=("NFS Most Wanted", "Most Wanted")),
    D("Plants vs. Zombies", "Plants vs. Zombies", 120802092, 6, "Laura Shigihara", aliases=("PvZ",)),
    D("Assassin's Creed II", "Assassin's Creed", 423278, 5, "Jesper Kyd", aliases=("Assassin's Creed 2",)),
    D("Assassin's Creed IV: Black Flag", "Assassin's Creed", 7369911, 6, "Brian Tyler",
      aliases=("Assassin's Creed 4", "Black Flag")),
    D("Rayman Legends", "Rayman", 6888742, 4, "Christophe Héral"),
    D("Prince of Persia", "Prince of Persia", 1317124, 3, "Stuart Chatwood", aliases=("Prince of Persia Sands of Time",)),

    # ---------- Indies y otros ----------
    D("Undertale", "Undertale", 49333512, 6, "Toby Fox"),
    D("Deltarune", "Undertale", 236883962, 5, "Toby Fox"),
    D("Hollow Knight", "Hollow Knight", 800592941, 5, "Christopher Larkin"),
    D("Hollow Knight: Silksong", "Hollow Knight", 819144161, 5, "Christopher Larkin", aliases=("Silksong",)),
    D("Celeste", "Celeste", 193375342, 6, "Lena Raine"),
    D("Cuphead", "Cuphead", 50988402, 5, "Kristofer Maddigan"),
    D("Stardew Valley", "Stardew Valley", 14124862, 5, "ConcernedApe", "Eric Barone"),
    D("Hades", "Hades", 172938572, 6, "Darren Korb"),
    D("Hades II", "Hades", 854241482, 5, "Darren Korb"),
    D("Transistor", "Supergiant", 7814163, 4, "Darren Korb"),
    D("Terraria", "Terraria", 1331940, 5, "Scott Lloyd Shelly"),
    D("Terraria: Calamity Mod", "Terraria", 236877272, 4, "DM DOKURO",
      aliases=("Calamity", "Calamity Mod", "Terraria Calamity")),
    D("Shovel Knight", "Shovel Knight", 14416900, 5, "Jake Kaufman"),
    D("Outer Wilds", "Outer Wilds", 274929962, 4, "Andrew Prahlow"),
    D("Vampire Survivors", "Vampire Survivors", 603392662, 3, "Daniele Zandara", "Filippo Vicarelli"),
    D("Civilization VI", "Civilization", 760547131, 4, "Christopher Tin", "Geoff Knorr",
      aliases=("Civ 6", "Civ VI", "Sid Meier's Civilization VI")),
    D("Balatro", "Balatro", 704897761, 5, "LouisF"),
    D("Tetris Effect", "Tetris", 151929852, 3, "Hydelic"),
    D("Genshin Impact", "Genshin Impact", 179241932, 6, "Yu-Peng Chen"),
    D("Clair Obscur: Expedition 33", "Clair Obscur", 739483941, 6, "Lorien Testard", aliases=("Expedition 33",)),
    D("Baldur's Gate 3", "Baldur's Gate", 482953575, 6, "Borislav Slavov"),
    D("The Binding of Isaac: Rebirth", "The Binding of Isaac", 10807504, 4, "Ridiculon",
      aliases=("The Binding of Isaac", "Binding of Isaac")),
    D("Subnautica", "Subnautica", 56831252, 5, "Simon Chylinski"),
    D("Angry Birds", "Angry Birds", 353373217, 5),
    D("Danganronpa: Trigger Happy Havoc", "Danganronpa", 56884252, 3, "Masafumi Takada",
      aliases=("Danganronpa", "Danganronpa 1")),
    D("Danganronpa 2: Goodbye Despair", "Danganronpa", 56884272, 3, "Masafumi Takada", aliases=("Danganronpa 2",)),
    D("Danganronpa V3: Killing Harmony", "Danganronpa", 145100532, 4, "Masafumi Takada",
      aliases=("Danganronpa V3", "Danganronpa 3")),
    D("Danganronpa Another Episode: Ultra Despair Girls", "Danganronpa", 145108102, 3, "Masafumi Takada",
      aliases=("Ultra Despair Girls", "Danganronpa Ultra Despair Girls")),
    D("Mewgenics", "Mewgenics", 916803731, 4, "Ridiculon"),
    D("Hearts of Iron IV", "Hearts of Iron", 96719262, 5, "Andreas Waldetoft",
      aliases=("Hearts of Iron 4", "HOI4", "HOI 4", "HOI")),
    D("Europa Universalis IV", "Europa Universalis", 96728932, 4, "Andreas Waldetoft", aliases=("EU4", "Europa Universalis")),
    D("Risk of Rain 2", "Risk of Rain", 162784882, 4, "Chris Christodoulou"),
    D("Dicey Dungeons", "Dicey Dungeons", 348968047, 3, "Chipzel"),
    D("ULTRAKILL", "ULTRAKILL", 451552655, 4, "Heaven Pierce Her"),
    D("Pizza Tower", "Pizza Tower", 435473127, 5, "Mr. Sauceman"),
    Y("Deadlock", "Deadlock", {
        "Main Menu Theme": "WkGDC3idX1E", "Character Select": "owMxsEw8vsI", "Patron Music": "e3Mj7EMJSdo",
        "Curiosity Shop": "HZXq7LZ5C_A",
    }),
    D("Bloons TD 6", "Bloons", 65825612, 4, "Tim Haywood", aliases=("Bloons Tower Defense 6", "BTD6", "Bloons TD")),
    D("ARC Raiders", "ARC Raiders", 846752802, 3, "Patrik Andrén"),
    D("Blue Prince", "Blue Prince", 742728671, 3, "Trigg & Gusset"),
    D("Unrailed!", "Unrailed", 382585057, 3, "Felix Barbarino"),
    D("A Hat in Time", "A Hat in Time", 50352792, 5, "Pascal Michael Stiefel", "Grant Kirkhope"),
    D("Fall Guys", "Fall Guys", 164194352, 6, "Jukio Kallio"),
    D("Super Meat Boy", "Super Meat Boy", 1038347512, 4, "Danny Baranowsky"),
    D("Crypt of the NecroDancer", "Crypt of the NecroDancer", 1033853472, 4, "Danny Baranowsky",
      aliases=("NecroDancer",)),
)
