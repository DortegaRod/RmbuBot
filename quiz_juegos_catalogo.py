"""
Los juegos de la categoría «🎮 Videojuegos» del music quiz (quiz_juegos.py).

- Cada juego es de una saga. En cada partida se elige primero la saga, todas con la misma probabilidad, y luego
  un juego suyo: así ninguna compañía ni saga pesa más que otra por tener muchos juegos en la lista.
- Lo que está en Deezer suena con su disco oficial (`deezer`: el id del disco). Lo que no está (Nintendo y
  clásicos de Capcom, Konami...) se busca en YouTube con el nombre de alguna de sus pistas (`youtube`).
- `composers`: valen como artista. Si no se ponen, vale el artista de Deezer cuando es una persona.
- `aliases`: otros nombres del juego que dan el punto entero; el nombre de la saga da medio.
"""

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Game:
    name: str
    series: str
    deezer: int = 0
    youtube: Tuple[str, ...] = ()
    composers: Tuple[str, ...] = ()
    aliases: Tuple[str, ...] = ()


def D(name: str, series: str, album: int, *composers: str, aliases: Tuple[str, ...] = ()) -> Game:
    return Game(name, series, deezer=album, composers=composers, aliases=aliases)


def Y(name: str, series: str, tracks: Tuple[str, ...], *composers: str, aliases: Tuple[str, ...] = ()) -> Game:
    return Game(name, series, youtube=tracks, composers=composers, aliases=aliases)


GAMES: Tuple[Game, ...] = (
    # ---------- Nintendo (YouTube) ----------
    Y("Super Mario Bros.", "Super Mario", ("Overworld Theme", "Underground Theme", "Underwater Theme"), "Koji Kondo"),
    Y("Super Mario World", "Super Mario", ("Overworld Theme", "Athletic Theme"), "Koji Kondo"),
    Y("Super Mario 64", "Super Mario", ("Bob-omb Battlefield", "Dire, Dire Docks", "Peach's Castle", "Koopa's Road"),
      "Koji Kondo"),
    Y("Super Mario Galaxy", "Super Mario", ("Gusty Garden Galaxy", "Egg Planet", "Comet Observatory"),
      "Mahito Yokota", "Koji Kondo"),
    Y("Super Mario Odyssey", "Super Mario", ("Jump Up, Super Star!", "New Donk City", "Fossil Falls"),
      "Naoto Kubo", "Shiho Fujii", "Koji Kondo"),
    Y("Mario Kart 64", "Mario Kart", ("Rainbow Road", "Raceway", "Koopa Troopa Beach"), "Kenta Nagata"),
    Y("Mario Kart Wii", "Mario Kart", ("Coconut Mall", "Rainbow Road", "Mario Circuit"), "Asuka Ohta", "Ryo Nagamatsu"),
    Y("Mario Kart 8", "Mario Kart", ("Main Theme", "Rainbow Road", "Mount Wario"), "Atsuko Asahi", "Shiho Fujii"),
    Y("The Legend of Zelda: Ocarina of Time", "Zelda", ("Gerudo Valley", "Lost Woods", "Hyrule Field", "Song of Storms"),
      "Koji Kondo", aliases=("Ocarina of Time", "Zelda Ocarina of Time")),
    Y("The Legend of Zelda: A Link to the Past", "Zelda", ("Overworld", "Dark World", "Kakariko Village"),
      "Koji Kondo", aliases=("A Link to the Past", "Zelda A Link to the Past")),
    Y("The Legend of Zelda: The Wind Waker", "Zelda", ("Dragon Roost Island", "Outset Island", "The Great Sea"),
      "Kenta Nagata", "Hajime Wakai", "Toru Minegishi", "Koji Kondo", aliases=("Wind Waker", "Zelda Wind Waker")),
    Y("The Legend of Zelda: Breath of the Wild", "Zelda", ("Main Theme", "Hyrule Castle", "Kass's Theme"),
      "Manaka Kataoka", "Yasuaki Iwata", "Hajime Wakai", aliases=("Breath of the Wild", "Zelda Breath of the Wild")),
    Y("Pokémon Rojo y Azul", "Pokémon", ("Opening", "Battle Vs Wild Pokemon", "Pallet Town", "Lavender Town"),
      "Junichi Masuda", aliases=("Pokémon Rojo", "Pokémon Azul", "Pokémon Red", "Pokémon Blue", "Pokémon Red and Blue")),
    Y("Pokémon Oro y Plata", "Pokémon", ("Battle Vs Johto Trainer", "New Bark Town", "Goldenrod City"),
      "Junichi Masuda", "Go Ichinose", aliases=("Pokémon Oro", "Pokémon Plata", "Pokémon Gold", "Pokémon Silver")),
    Y("Pokémon Rubí y Zafiro", "Pokémon", ("Littleroot Town", "Battle Vs Wild Pokemon", "Route 119"),
      "Go Ichinose", "Junichi Masuda", aliases=("Pokémon Rubí", "Pokémon Zafiro", "Pokémon Ruby", "Pokémon Sapphire")),
    Y("Pokémon Diamante y Perla", "Pokémon", ("Route 209", "Jubilife City", "Battle Vs Cynthia"),
      "Hitomi Sato", "Go Ichinose", "Junichi Masuda",
      aliases=("Pokémon Diamante", "Pokémon Perla", "Pokémon Diamond", "Pokémon Pearl")),
    Y("Kirby Super Star", "Kirby", ("Gourmet Race", "Green Greens"), "Jun Ishikawa", "Dan Miyakawa"),
    Y("Kirby's Dream Land", "Kirby", ("Green Greens", "Float Islands"), "Jun Ishikawa"),
    Y("Donkey Kong Country", "Donkey Kong", ("Aquatic Ambience", "DK Island Swing", "Jungle Hijinxs"),
      "David Wise", "Eveline Fischer", "Robin Beanland"),
    Y("Donkey Kong Country 2", "Donkey Kong", ("Stickerbush Symphony", "Lockjaw's Saga"), "David Wise"),
    Y("Super Metroid", "Metroid", ("Brinstar", "Title Theme", "Upper Norfair"), "Kenji Yamamoto", "Minako Hamano"),
    Y("Metroid Prime", "Metroid", ("Phendrana Drifts", "Title Theme"), "Kenji Yamamoto", "Kouichi Kyuma"),
    Y("Animal Crossing: New Horizons", "Animal Crossing", ("Main Theme", "5PM", "Resident Services"), "Kazumi Totaka",
      aliases=("New Horizons",)),
    Y("Animal Crossing: New Leaf", "Animal Crossing", ("Main Street", "Town Hall", "5PM"), "Kazumi Totaka",
      aliases=("New Leaf",)),
    Y("Super Smash Bros. Brawl", "Smash Bros", ("Main Theme",), "Nobuo Uematsu", aliases=("Smash Brawl",)),
    Y("Super Smash Bros. Melee", "Smash Bros", ("Menu 1", "Opening"), "Hirokazu Ando", "Shogo Sakai",
      aliases=("Smash Melee",)),
    Y("Super Smash Bros. Ultimate", "Smash Bros", ("Lifelight",), "Hideki Sakamoto", aliases=("Smash Ultimate",)),
    Y("Wii Sports", "Wii", ("Title Theme",), "Kazumi Totaka"),
    Y("Canal Tienda Wii", "Wii", ("Wii Shop Channel Theme",), "Kazumi Totaka", aliases=("Wii Shop Channel", "Wii Shop")),
    Y("Canal Mii", "Wii", ("Mii Channel Theme",), "Kazumi Totaka", aliases=("Mii Channel",)),

    # ---------- Clásicos que no están en Deezer (YouTube) ----------
    Y("Mega Man 2", "Mega Man", ("Dr. Wily Stage 1", "Title Theme", "Air Man Stage"), "Takashi Tateishi",
      aliases=("Megaman 2",)),
    Y("Mega Man X", "Mega Man", ("Intro Stage", "Storm Eagle Stage", "Spark Mandrill Stage"), "Setsuo Yamamoto",
      aliases=("Megaman X",)),
    Y("Street Fighter II", "Street Fighter", ("Guile Theme", "Ken Stage", "Ryu Stage"), "Yoko Shimomura", "Isao Abe"),
    Y("Metal Gear Solid", "Metal Gear", ("Main Theme", "Encounter", "Duel")),
    Y("Castlevania: Symphony of the Night", "Castlevania", ("Dracula's Castle", "Lost Painting", "Dance of Illusions"),
      "Michiru Yamane", aliases=("Symphony of the Night",)),
    Y("Castlevania", "Castlevania", ("Vampire Killer", "Stalker"), "Kinuyo Yamashita"),
    Y("Dragon Quest VIII", "Dragon Quest", ("Overture", "Strange World"), "Koichi Sugiyama"),
    Y("Dragon Quest XI", "Dragon Quest", ("Overture", "Gallopin' Across The Grasslands"), "Koichi Sugiyama"),
    Y("Tetris", "Tetris", ("Type A", "Type B"), "Hirokazu Tanaka", aliases=("Tetris Game Boy",)),
    Y("GTA: San Andreas", "GTA", ("Theme",), "Michael Hunter", aliases=("Grand Theft Auto San Andreas", "San Andreas")),
    Y("GTA IV", "GTA", ("Soviet Connection",), "Michael Hunter", aliases=("Grand Theft Auto IV",)),
    Y("Gran Turismo", "Gran Turismo", ("Moon Over the Castle",), "Masahiro Andoh"),

    # ---------- Square Enix ----------
    D("Final Fantasy VI", "Final Fantasy", 417709657, "Nobuo Uematsu", aliases=("FF6", "FFVI")),
    D("Final Fantasy VII", "Final Fantasy", 417708637, "Nobuo Uematsu", aliases=("FF7", "FFVII")),
    D("Final Fantasy VIII", "Final Fantasy", 417820437, "Nobuo Uematsu", aliases=("FF8", "FFVIII")),
    D("Final Fantasy IX", "Final Fantasy", 683375001, "Nobuo Uematsu", aliases=("FF9", "FFIX")),
    D("Final Fantasy X", "Final Fantasy", 417821207, "Nobuo Uematsu", "Masashi Hamauzu", "Junya Nakano",
      aliases=("FF10", "FFX")),
    D("Final Fantasy XIV", "Final Fantasy", 417710447, "Masayoshi Soken", "Nobuo Uematsu", aliases=("FF14", "FFXIV")),
    D("Final Fantasy XVI", "Final Fantasy", 619306721, "Masayoshi Soken", aliases=("FF16", "FFXVI")),
    D("Kingdom Hearts", "Kingdom Hearts", 402990947, "Yoko Shimomura"),
    D("Kingdom Hearts II", "Kingdom Hearts", 402659637, "Yoko Shimomura"),
    D("Chrono Trigger", "Chrono", 417708307, "Yasunori Mitsuda", "Nobuo Uematsu"),
    D("Chrono Cross", "Chrono", 753368211, "Yasunori Mitsuda"),
    D("NieR:Automata", "NieR", 417822547, "Keiichi Okabe", aliases=("Nier Automata",)),
    D("NieR Replicant", "NieR", 955282131, "Keiichi Okabe"),
    D("Octopath Traveler", "Octopath Traveler", 417620187, "Yasunori Nishiki"),

    # ---------- Atlus, Sega ----------
    D("Persona 3", "Persona", 550065052, "Shoji Meguro", aliases=("Persona 3 Reload",)),
    D("Persona 4", "Persona", 208607132, "Shoji Meguro"),
    D("Persona 5", "Persona", 208605972, "Shoji Meguro"),
    D("Sonic the Hedgehog", "Sonic", 236706292, "Masato Nakamura", aliases=("Sonic", "Sonic 2", "Sonic the Hedgehog 2")),
    D("Sonic Adventure", "Sonic", 292645832, "Jun Senoue"),
    D("Sonic Adventure 2", "Sonic", 292645732, "Jun Senoue"),
    D("Sonic Mania", "Sonic", 207586582, "Tee Lopes"),
    D("Sonic Generations", "Sonic", 207584462),
    D("Yakuza: Like a Dragon", "Yakuza", 400744477, aliases=("Like a Dragon",)),
    D("Shenmue", "Shenmue", 207585872),
    D("Jet Set Radio", "Jet Set Radio", 207584072, "Hideki Naganuma"),

    # ---------- Capcom ----------
    D("Street Fighter 6", "Street Fighter", 462640965),
    D("Resident Evil", "Resident Evil", 560718822, aliases=("Biohazard",)),
    D("Resident Evil 4", "Resident Evil", 487254415, aliases=("Biohazard 4",)),
    D("Resident Evil Village", "Resident Evil", 560704502, aliases=("Resident Evil 8", "Biohazard Village")),
    D("Monster Hunter World", "Monster Hunter", 561547462, aliases=("Monster Hunter World Iceborne",)),
    D("Monster Hunter Wilds", "Monster Hunter", 788902091),
    D("Devil May Cry 5", "Devil May Cry", 560710942, aliases=("DMC5", "DMC 5")),
    D("Ace Attorney", "Ace Attorney", 679626471, aliases=("Phoenix Wright", "Gyakuten Saiban")),
    D("Okami", "Okami", 561547522, aliases=("Ōkami",)),

    # ---------- Bandai Namco, FromSoftware, Konami ----------
    D("Pac-Man Championship Edition", "Pac-Man", 480835505),
    D("Pac-Mania", "Pac-Man", 586816142),
    D("Tekken 3", "Tekken", 528757042),
    D("Tekken 7", "Tekken", 528028342),
    D("Katamari Damacy", "Katamari", 557072802),
    D("Ace Combat 04", "Ace Combat", 1007685741, "Keiki Kobayashi", aliases=("Ace Combat 4", "Shattered Skies")),
    D("Ace Combat 7", "Ace Combat", 532732122, "Keiki Kobayashi", aliases=("Skies Unknown",)),
    D("Tales of Vesperia", "Tales of", 387007477, "Motoi Sakuraba"),
    D("Tales of the Abyss", "Tales of", 386574527, "Motoi Sakuraba"),
    D("Ridge Racer Type 4", "Ridge Racer", 919937851, aliases=("R4",)),
    D("Dark Souls", "Souls", 664124241, "Motoi Sakuraba"),
    D("Dark Souls III", "Souls", 664141631, "Motoi Sakuraba", "Yuka Kitamura"),
    D("Elden Ring", "Souls", 351595207),
    D("Bloodborne", "Souls", 206840502),
    D("Silent Hill 2", "Silent Hill", 85049432, "Akira Yamaoka"),
    D("Silent Hill 3", "Silent Hill", 85049672, "Akira Yamaoka"),
    D("Metal Gear Solid 3: Snake Eater", "Metal Gear", 861069962, aliases=("Metal Gear Solid 3", "Snake Eater", "MGS3")),

    # ---------- PlayStation ----------
    D("God of War", "God of War", 60932152, "Bear McCreary"),
    D("God of War Ragnarök", "God of War", 369191727, "Bear McCreary"),
    D("God of War III", "God of War", 207000572),
    D("The Last of Us", "The Last of Us", 6634408, "Gustavo Santaolalla"),
    D("The Last of Us Part II", "The Last of Us", 153951792, "Gustavo Santaolalla"),
    D("Uncharted 2", "Uncharted", 206992382, "Greg Edmonson"),
    D("Uncharted 4", "Uncharted", 207000562, "Henry Jackman"),
    D("Crash Bandicoot", "Crash Bandicoot", 190092182, aliases=("Crash", "Crash Bandicoot N. Sane Trilogy")),
    D("Spyro the Dragon", "Spyro", 477107145, "Stewart Copeland", aliases=("Spyro",)),
    D("Ghost of Tsushima", "Ghost of Tsushima", 157960282, "Ilan Eshkeri", "Shigeru Umebayashi"),
    D("Horizon Zero Dawn", "Horizon", 420840767, "Joris de Man"),
    D("Death Stranding", "Death Stranding", 116876582, "Ludvig Forssell"),
    D("Gran Turismo 7", "Gran Turismo", 639292551),

    # ---------- Xbox, Valve, Blizzard ----------
    D("Halo", "Halo", 430056807, "Martin O'Donnell", "Michael Salvatori", aliases=("Halo Combat Evolved",)),
    D("Halo 2", "Halo", 430048987, "Martin O'Donnell", "Michael Salvatori"),
    D("Halo 3", "Halo", 430144257, "Martin O'Donnell", "Michael Salvatori"),
    D("Gears of War", "Gears of War", 244313422, "Kevin Riepl"),
    D("Minecraft", "Minecraft", 894481382, "C418"),
    D("Minecraft (Volume Beta)", "Minecraft", 894481492, "C418"),
    D("Ori and the Blind Forest", "Ori", 9730700, "Gareth Coker"),
    D("Ori and the Will of the Wisps", "Ori", 134031992, "Gareth Coker"),
    D("Half-Life", "Half-Life", 956350001, "Kelly Bailey"),
    D("Half-Life 2", "Half-Life", 956350041, "Kelly Bailey"),
    D("Portal 2", "Portal", 956350181, "Mike Morasky", aliases=("Portal",)),
    D("World of Warcraft", "Warcraft", 747092301, aliases=("WoW",)),
    D("Warcraft III", "Warcraft", 1065147041, aliases=("Warcraft 3", "The Frozen Throne")),
    D("Diablo IV", "Diablo", 746678981, aliases=("Diablo 4",)),
    D("Overwatch", "Overwatch", 747066971),
    D("StarCraft II", "StarCraft", 747087851, aliases=("StarCraft 2",)),

    # ---------- Rockstar, Bethesda, CD Projekt, EA, Ubisoft ----------
    D("Red Dead Redemption", "Red Dead Redemption", 377012767, "Bill Elm", "Woody Jackson"),
    D("Red Dead Redemption 2", "Red Dead Redemption", 103076882, "Woody Jackson", aliases=("RDR2",)),
    D("The Elder Scrolls V: Skyrim", "The Elder Scrolls", 846676982, "Jeremy Soule", aliases=("Skyrim",)),
    D("The Elder Scrolls IV: Oblivion", "The Elder Scrolls", 917537181, "Jeremy Soule", aliases=("Oblivion",)),
    D("Fallout 3", "Fallout", 846002542, "Inon Zur"),
    D("Fallout 4", "Fallout", 850235822, "Inon Zur"),
    D("Fallout: New Vegas", "Fallout", 846054202, "Inon Zur", aliases=("New Vegas",)),
    D("DOOM", "DOOM", 941543521, "Mick Gordon", aliases=("Doom 2016",)),
    D("The Witcher 3", "The Witcher", 54723492, "Marcin Przybyłowicz", aliases=("Witcher 3", "The Witcher 3 Wild Hunt")),
    D("Cyberpunk 2077", "Cyberpunk", 191001362, "Marcin Przybyłowicz", "P.T. Adamczyk"),
    D("Mass Effect", "Mass Effect", 108889842, "Jack Wall", "Sam Hulick"),
    D("Mass Effect 2", "Mass Effect", 155695602, "Jack Wall"),
    D("Dragon Age: Origins", "Dragon Age", 96464252, "Inon Zur"),
    D("Need for Speed: Most Wanted", "Need for Speed", 120719342, aliases=("NFS Most Wanted", "Most Wanted")),
    D("Plants vs. Zombies", "Plants vs. Zombies", 120802092, "Laura Shigihara", aliases=("PvZ",)),
    D("Assassin's Creed II", "Assassin's Creed", 423278, "Jesper Kyd", aliases=("Assassin's Creed 2",)),
    D("Assassin's Creed IV: Black Flag", "Assassin's Creed", 7369911, "Brian Tyler",
      aliases=("Assassin's Creed 4", "Black Flag")),
    D("Rayman Legends", "Rayman", 6888742, "Christophe Héral"),
    D("Prince of Persia", "Prince of Persia", 1317124, "Stuart Chatwood", aliases=("Prince of Persia Sands of Time",)),

    # ---------- Indies y otros ----------
    D("Undertale", "Undertale", 49333512, "Toby Fox"),
    D("Deltarune", "Undertale", 236883962, "Toby Fox"),
    D("Hollow Knight", "Hollow Knight", 800592941, "Christopher Larkin"),
    D("Hollow Knight: Silksong", "Hollow Knight", 819144161, "Christopher Larkin", aliases=("Silksong",)),
    D("Celeste", "Celeste", 193375342, "Lena Raine"),
    D("Cuphead", "Cuphead", 50988402, "Kristofer Maddigan"),
    D("Stardew Valley", "Stardew Valley", 14124862, "ConcernedApe", "Eric Barone"),
    D("Hades", "Hades", 172938572, "Darren Korb"),
    D("Hades II", "Hades", 854241482, "Darren Korb"),
    D("Bastion", "Supergiant", 88139982, "Darren Korb"),
    D("Transistor", "Supergiant", 7814163, "Darren Korb"),
    D("Terraria", "Terraria", 1331940, "Scott Lloyd Shelly"),
    D("Journey", "Journey", 206992352, "Austin Wintory"),
    D("Shovel Knight", "Shovel Knight", 14416900, "Jake Kaufman"),
    D("FTL: Faster Than Light", "FTL", 14509546, "Ben Prunty", aliases=("FTL",)),
    D("Outer Wilds", "Outer Wilds", 274929962, "Andrew Prahlow"),
    D("Balatro", "Balatro", 704897761, "LouisF"),
    D("Tetris Effect", "Tetris", 151929852, "Hydelic"),
    D("Genshin Impact", "Genshin Impact", 179241932, "Yu-Peng Chen"),
    D("Clair Obscur: Expedition 33", "Clair Obscur", 739483941, "Lorien Testard", aliases=("Expedition 33",)),
    D("Baldur's Gate 3", "Baldur's Gate", 482953575, "Borislav Slavov"),
    D("The Binding of Isaac: Rebirth", "The Binding of Isaac", 10807504, "Ridiculon",
      aliases=("The Binding of Isaac", "Binding of Isaac")),
    D("Subnautica", "Subnautica", 56831252, "Simon Chylinski"),
    D("Angry Birds", "Angry Birds", 353373217),
)
