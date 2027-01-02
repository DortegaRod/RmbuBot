import os
import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault("TOKEN", "test")

import discord

import db
import pokemon
import pokemon_datos as datos
import pokemon_emojis
import pokemon_partida as partida
import pokemon_showdown as showdown

USER, OTHER = 10, 11
NOW = 1_800_000_000.0
datos.load()


def texts(card) -> str:
    return "\n".join(item.content for item in card.walk_children() if isinstance(item, discord.ui.TextDisplay))


def controls(card) -> list:
    """Los botones y menús de una tarjeta, comprobando que Discord la aceptaría."""
    components = card.to_components()
    count, ids, found, size = 0, [], [], 0

    def walk(items):
        nonlocal count, size
        for item in items:
            count += 1
            size += len(item.get("content", ""))
            if item["type"] == 10:
                assert item["content"].strip(), "texto vacío"
            if item["type"] == 1:
                assert 1 <= len(item["components"]) <= 5
            if item["type"] in (2, 3):
                assert len(item["custom_id"]) <= 100
                assert len(item.get("label") or "") <= pokemon.MAX_LABEL
                for plain in [item.get("label"), item.get("placeholder")] + [
                        o.get(part) for o in item.get("options", []) for part in ("label", "description")]:
                    assert "<:" not in (plain or ""), f"ahí Discord no dibuja los emojis propios: {plain}"
                ids.append(item["custom_id"])
                found.append(item)
            if item["type"] == 11:
                assert not item.get("description"), "con descripción, Discord pone la etiqueta ALT"
            if item["type"] == 3:
                values = [o["value"] for o in item["options"]]
                assert 1 <= len(values) <= 25 and len(set(values)) == len(values), values
                assert item["max_values"] <= len(values)
            walk(item.get("components", []))
            if "accessory" in item:
                walk([item["accessory"]])

    walk(components)
    assert count <= 40, f"{count} componentes"
    assert size <= 4000, f"{size} caracteres"
    assert len(set(ids)) == len(ids), ids
    assert sum(item.get("style") == 1 for item in found) <= 1, "más de un botón azul"
    return found


def wild_fight(foe, hp=10, maxhp=10, status="", ended=False, winner=None):
    """Un combate contra un salvaje, sin simulador."""
    state = {"slot": 0, "hp": hp, "maxhp": maxhp, "status": status}
    return {"info": {"kind": "wild", "ids": [1], "used": [1], "foes": [foe]}, "sides": [[], [state]], "ended": ended, "winner": winner,
            "request": {"active": [{"moves": [{"id": "tackle", "pp": 35}]}]}}


def player_at(medals=0, level=5, generation=1, money=10 ** 6) -> partida.Player:
    rng = random.Random(1)
    player = partida.new_player(USER, generation, datos.REGIONS[generation].starters[0], rng)
    player.progress["med"] = medals
    player.data["money"] = money
    datos.gain_xp(player.team[0], datos.xp_for_level(level))
    return player


class DataTests(unittest.TestCase):
    def test_world_is_consistent(self):
        for generation, region in datos.REGIONS.items():
            self.assertEqual(len(region.leaders), datos.GYMS)
            self.assertEqual(len(region.champion_team), 6)
            for leader in region.leaders:
                self.assertIn(leader.type, datos.SPECIES[datos.BY_NAME[leader.ace]]["t"], leader)
            for member in region.champion_team:
                self.assertIn(member, datos.BY_NAME)
            for species_id in region.starters:
                self.assertEqual(datos.SPECIES[species_id]["g"], generation)

    def test_every_rival_can_fight(self):
        for generation in datos.REGIONS:
            for rank in range(4):
                teams = [datos.gym_team(generation, gym, rank) for gym in range(datos.GYMS)]
                teams.append(datos.champion_team(generation, rank))
                for gym, team in enumerate(teams):
                    self.assertEqual(team[-1]["lv"], datos.goal_level(rank, gym))
                    for mon in team:
                        self.assertTrue(1 <= len(mon["mv"]) <= 4)
                        self.assertLessEqual(sum(mon["ev"]), datos.MAX_EV_TOTAL)
                        self.assertTrue(any(datos.MOVES[m]["p"] for m in mon["mv"]), datos.name(mon))
        self.assertEqual(datos.gym_team(3, 4, 0), datos.gym_team(3, 4, 0))

    def test_every_zone_has_encounters(self):
        for generation in datos.REGIONS:
            for rank in range(4):
                for medals in range(datos.GYMS + 1):
                    low, high = datos.wild_levels(rank, medals)
                    self.assertLessEqual(low, high)
                    for zone in datos.ZONES.values():
                        self.assertTrue(datos.encounter_weights(generation, zone.types, low), (generation, low, zone.name))

    def test_every_species_can_be_found(self):
        """Explorando todas las regiones se puede llegar a toda la Pokédex, contando evoluciones."""
        found = set()
        for generation in datos.REGIONS:
            for rank in range(4):
                for medals in range(datos.GYMS + 1):
                    for level in datos.wild_levels(rank, medals):
                        found.update(datos.encounter_weights(generation, tuple(range(1, 19)), level))
        for species_id in sorted(found):
            pending = [species_id]
            while pending:
                found.add(pending[-1])
                pending += [evolved for evolved, _ in datos.SPECIES[pending.pop()]["e"]]
        self.assertEqual(set(datos.SPECIES) - found, set())

    def test_stats_match_known_values(self):
        """Garchomp nivel 78 del ejemplo clásico de Bulbapedia."""
        mon = datos.create(445, 78, random.Random(0))
        mon.update(na="adamant", iv=[24, 12, 30, 16, 23, 5], ev=[74, 190, 91, 48, 84, 23])
        self.assertEqual([datos.stat(mon, i) for i in range(6)], [289, 278, 193, 135, 171, 171])

    def test_evolution_keeps_ability_slot(self):
        mon = datos.create(1, 20, random.Random(0))
        mon["ab"] = datos.SPECIES[1]["ao"]
        datos.evolve(mon, 2)
        self.assertEqual(mon["ab"], datos.SPECIES[2]["ao"])


class GameTests(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(3)

    def test_explorations_recharge(self):
        player = player_at()
        self.assertEqual(player.explorations(NOW), 2)
        partida.explore(player, "bosque", NOW, self.rng)
        self.assertEqual(player.explorations(NOW), 1)
        self.assertEqual(player.next_exploration(NOW), NOW + partida.EXPLORE_COOLDOWN)
        partida.explore(player, "bosque", NOW + 60, self.rng)
        with self.assertRaises(partida.GameError):
            partida.explore(player, "bosque", NOW + 120, self.rng)
        self.assertEqual(player.next_exploration(NOW + 120), NOW + partida.EXPLORE_COOLDOWN)
        self.assertEqual(player.explorations(NOW + partida.EXPLORE_COOLDOWN), 1)
        self.assertEqual(player.explorations(NOW + 2 * partida.EXPLORE_COOLDOWN), 2)
        self.assertEqual(player.explorations(NOW + 90 * partida.EXPLORE_COOLDOWN), 2)

    def test_gym_cooldown(self):
        player = player_at()
        partida.challenge(player, NOW)
        with self.assertRaises(partida.GameError):
            partida.challenge(player, NOW + partida.GYM_COOLDOWN - 1)
        partida.challenge(player, NOW + partida.GYM_COOLDOWN)

    def test_pace(self):
        """Entre 5 y 35 victorias para igualar al siguiente líder en toda la aventura, sin contar entrenadores ni líderes."""
        for rank in range(4):
            player = player_at()
            player.progress["rank"] = rank
            mon = player.team[0]
            mon["xp"], mon["lv"] = 0, 1
            datos.gain_xp(mon, datos.xp_for_level(datos.wild_levels(rank, 0)[0]))
            for medals in range(1, datos.GYMS + 1):
                player.progress["med"] = medals
                mon["xp"], mon["lv"] = 0, 1
                datos.gain_xp(mon, datos.xp_for_level(datos.goal_level(rank, medals - 1)))
                wins = 0
                while mon["lv"] < player.goal:
                    level = self.rng.randint(*datos.wild_levels(rank, medals))
                    zone = self.rng.choice(list(datos.ZONES.values()))
                    foe = {"sp": datos.random_species(1, zone.types, level, self.rng), "lv": level}
                    datos.gain_xp(mon, partida.battle_xp(player, foe))
                    wins += 1
                self.assertTrue(5 <= wins <= 35, (rank, medals, wins))

    def test_training(self):
        player = player_at()
        mon = player.team[0]
        with self.assertRaises(partida.GameError):  # Es el único que puede combatir
            partida.train_ev(player, mon, 1, NOW)
        player.add(datos.create(25, 5, self.rng))
        partida.train_ev(player, mon, 1, NOW)
        self.assertNotIn(mon, player.ready_team())
        partida.finish_training(mon, NOW + 10)
        self.assertEqual(mon["ev"][1], 0)
        for session, index in enumerate((1, 5, 5, 0), 1):
            partida.finish_training(mon, NOW + session * partida.TRAINING_TIME)
            partida.train_ev(player, mon, index, NOW + session * partida.TRAINING_TIME)
        partida.finish_training(mon, NOW + 5 * partida.TRAINING_TIME)
        self.assertEqual(mon["ev"], [6, 252, 0, 0, 0, 252])
        with self.assertRaises(partida.GameError):  # Ya no le queda nada que repartir
            partida.train_ev(player, mon, 2, NOW)
        with self.assertRaises(partida.GameError):
            partida.train_nature(player, mon, "jolly", NOW)
        player.give("menta")
        partida.train_nature(player, mon, "jolly" if mon["na"] != "jolly" else "timid", NOW)
        self.assertEqual(player.count("menta"), 0)

    def test_money_and_items(self):
        player = player_at(money=100)
        with self.assertRaises(partida.GameError):
            partida.buy(player, "poke")
        self.assertEqual(player.data["money"], 100)
        player.data["money"] = 10 ** 6
        with self.assertRaises(partida.GameError):
            partida.buy(player, "leftovers")
        with self.assertRaises(partida.GameError):
            partida.buy(player, "master")
        player.progress["med"] = 8
        partida.buy(player, "leftovers")
        mon = player.team[0]
        partida.hold(player, mon, "leftovers")
        self.assertEqual((mon["it"], player.count("leftovers")), ("leftovers", 0))
        partida.hold(player, mon, None)
        self.assertEqual((mon["it"], player.count("leftovers")), (None, 1))

    def test_moves_survive_evolution(self):
        player = player_at(level=20)
        mon = player.team[0]
        move = datos.teachable(mon)[0]
        partida.teach(player, mon, move)
        self.assertIn(move, datos.known_moves(mon))
        old = list(mon["mv"])
        partida.evolve(player, mon, 2)
        partida.set_moves(mon, [move])
        self.assertTrue(set(old) <= set(datos.known_moves(mon)))
        with self.assertRaises(partida.GameError):
            partida.set_moves(mon, ["spore"])

    def test_catch_and_box(self):
        player = player_at()
        player.give("master", 7)
        for _ in range(7):
            player.data["battle"] = wild_fight(datos.create(150, 50, self.rng, shiny=False))
            self.assertTrue(partida.throw_ball(player, "master", self.rng)[0])
            result = partida.finish_battle(player, self.rng)
            self.assertTrue(result.won)
            self.assertIn("legendario", result.news[0])
        self.assertEqual((len(player.team), len(player.box)), (6, 2))
        newcomer = player.box[0]["id"]
        with self.assertRaises(partida.GameError):
            partida.join_team(player, newcomer)
        partida.join_team(player, newcomer, player.data["team"][2])
        self.assertEqual(player.data["team"][2], newcomer)
        partida.release(player, newcomer)
        self.assertEqual((len(player.team), len(player.mons)), (5, 7))

    def test_catch_formula(self):
        """Los valores de la calculadora de los juegos: ratio 45 al 1 % de vida, dormido, con cada ball..."""
        player = player_at()
        foe = datos.create(1, 50, self.rng)  # Bulbasaur: ratio 45
        full, weak = {"hp": 300, "maxhp": 300, "status": ""}, {"hp": 1, "maxhp": 300, "status": ""}
        self.assertAlmostEqual(partida.catch_rate(foe, full, "poke"), 15)
        self.assertAlmostEqual(partida.catch_rate(foe, weak, "poke"), 44.9)
        self.assertAlmostEqual(partida.catch_rate(foe, dict(full, status="slp"), "ultra"), 75)
        self.assertAlmostEqual(partida.catch_rate(dict(foe, lv=5), full, "poke"), 39)  # Nivel bajo: ×2,6
        self.assertAlmostEqual(partida.catch_chance(player, foe, full, "poke"), (15 / 255) ** 0.75, places=3)
        self.assertEqual(partida.catch_chance(player, foe, full, "master"), 1)
        player.give("super", 4000)  # Lo que se ve es lo que pasa, también con capturas críticas
        player.data["dex"] = {str(key): 2 for key in range(1, 400)}
        chance, caught = partida.catch_chance(player, foe, weak, "super"), 0
        self.assertGreater(chance, (67.35 / 255) ** 0.75)
        for _ in range(4000):
            player.data["battle"] = wild_fight(foe, **weak)
            caught += partida.throw_ball(player, "super", self.rng)[0]
        self.assertAlmostEqual(caught / 4000, chance, delta=0.03)

    def test_only_wild_and_standing(self):
        player = player_at()
        player.data["battle"] = wild_fight(datos.create(1, 50, self.rng))
        for change in ({"request": {"forceSwitch": [True]}}, {"request": {"active": [{"trapped": True, "moves": [{"id": "outrage"}]}]}},
                       {"info": dict(player.data["battle"]["info"], kind="trainer")}):
            player.data["battle"] = dict(wild_fight(datos.create(1, 50, self.rng)), **change)
            with self.assertRaises(partida.GameError):
                partida.throw_ball(player, "poke", self.rng)
        self.assertEqual(player.count("poke"), 5)

    def test_level_cap(self):
        player = player_at(medals=2)
        mon = player.team[0]
        self.assertEqual(player.level_cap, 22)
        for _ in range(60):
            foe = datos.create(150, 22, self.rng)
            player.data["battle"] = wild_fight(foe, hp=0, ended=True, winner=0)
            result = partida.finish_battle(player, self.rng)
        self.assertEqual((mon["lv"], mon["xp"]), (22, datos.xp_for_level(22)))
        self.assertIn("límite", "".join(result.lines))
        self.assertEqual(len(player.mons), 1)  # Debilitados: ninguno capturado
        player.give("caramelo")
        with self.assertRaises(partida.GameError):
            partida.eat_candy(player, mon)
        self.assertGreaterEqual(player.count("caramelo"), 1)
        player.progress["med"] = 3
        partida.eat_candy(player, mon)
        self.assertEqual(mon["lv"], 23)
        player.data["regions"]["2"] = {"rank": 1, "med": 0, "champ": 0, "gift": 0}  # Volver atrás no lo baja
        self.assertEqual(player.level_cap, 56)

    def test_travel(self):
        player = player_at(medals=8)
        with self.assertRaises(partida.GameError):
            partida.travel(player, 2)
        player.progress["champ"] = 1
        partida.travel(player, 2)
        self.assertEqual((player.progress["rank"], player.progress["gift"]), (1, 1))
        self.assertGreater(player.goal, 53)
        partida.claim_gift(player, 152, self.rng)
        with self.assertRaises(partida.GameError):
            partida.claim_gift(player, 155, self.rng)
        partida.travel(player, 1)  # A una ya visitada se vuelve cuando se quiera
        self.assertEqual(player.goal, 53)


class NarratorTests(unittest.TestCase):
    def test_turn(self):
        before = [[{"name": "Garchomp", "hp": 100, "maxhp": 200}], [{"name": "Onix", "hp": 130, "maxhp": 130}]]
        story = showdown.narrate([
            "|move|p1a: Garchomp|Earthquake|p2a: Onix", "|-supereffective|p2a: Onix", "|-crit|p2a: Onix",
            "|-damage|p2a: Onix|26/130", "|move|p2a: Onix|Stealth Rock|p1a: Garchomp", "|-sidestart|p1: p1|move: Stealth Rock",
            "|-heal|p1a: Garchomp|112/200|[from] item: Leftovers", "|-status|p2a: Onix|brn", "|faint|p2a: Onix", "|upkeep"], before)
        self.assertEqual(story, [
            "🔵 **Garchomp** usa **Terremoto** · ¡es muy eficaz! · ¡golpe crítico! · **−80\u00a0%**",
            "🔴 **Onix** usa **Trampa Rocas**", "🌐 Empieza **Trampa Rocas** en el lado 🔵",
            "-# 🔵 **Garchomp** +6\u00a0% (Restos)", "🔥 🔴 **Onix** se ha quemado", "💀 🔴 **Onix** se ha debilitado"])


def upload(name: str) -> str:
    return f"<:{name}:{10 ** 18 + sum(map(ord, name))}>"


OWN_EMOJIS = {path.stem[3:]: upload(path.stem) for path in pokemon_emojis.FOLDER.glob("pk_*.png")}


class EmojiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        patcher = patch.object(pokemon_emojis, "_found", {})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_image_exists(self):
        """Hay una imagen para todo lo que se pide, y ninguna que no se use."""
        names = set(pokemon_emojis.FALLBACKS) | set(pokemon_emojis._BAR_PARTS) | set(pokemon.CATEGORY_EMOJIS.values())
        names |= {f"tipo_{datos._plain(name)}" for name in datos.TYPES} | {f"zona_{key}" for key in datos.ZONES}
        names |= {f"obj_{key}" for key in list(partida.ITEMS) + list(datos.ITEMS)}
        names |= {f"medalla_{generation}_{number}" for generation in datos.REGIONS for number in range(1, datos.GYMS + 1)}
        names |= {f"mon_{key}" for key in datos.SPECIES}
        self.assertEqual(names, set(OWN_EMOJIS))
        self.assertLessEqual(len(OWN_EMOJIS), 2000)
        for path in pokemon_emojis.FOLDER.glob("*.png"):
            self.assertRegex(path.stem, r"^\w{2,32}$")
            self.assertLess(path.stat().st_size, 256 * 1024)

    def test_health_bar(self):
        self.assertEqual(pokemon_emojis.health_bar(100), "🟩" * 8)
        self.assertEqual(pokemon_emojis.health_bar(1), "🟥" + "⬛" * 7)
        pokemon_emojis._found.update({name: f"{name} " for name in OWN_EMOJIS})
        self.assertEqual(pokemon_emojis.health_bar(100).split(), ["ps_inicio"] + ["ps_verde"] * 6 + ["ps_verde_fin"])
        self.assertEqual(pokemon_emojis.health_bar(50).split(),
                         ["ps_inicio"] + ["ps_amarilla"] * 3 + ["ps_amarilla_media"] + ["ps_vacia"] * 2 + ["ps_vacia_fin"])
        self.assertEqual(pokemon_emojis.health_bar(0.1).split()[1:3], ["ps_roja_media", "ps_vacia"])
        self.assertEqual(pokemon_emojis.health_bar(0).split()[1:], ["ps_vacia"] * 6 + ["ps_vacia_fin"])
        del pokemon_emojis._found["ps_roja"]
        self.assertEqual(pokemon_emojis.health_bar(100), "🟩" * 8)

    async def test_only_missing_ones_are_uploaded(self):
        class Emoji(str):
            name = property(lambda self: self.split(":")[1])

        client = Mock(fetch_application_emojis=AsyncMock(return_value=[Emoji(upload("pk_tipo_fuego")), Emoji(upload("otro"))]),
                      create_application_emoji=AsyncMock(side_effect=lambda name, image: Emoji(upload(name))))
        with self.assertLogs(pokemon_emojis.logger):
            await pokemon_emojis.sync(client)
        self.assertEqual(client.create_application_emoji.await_count, len(OWN_EMOJIS) - 1)
        self.assertEqual(pokemon_emojis._found, OWN_EMOJIS)
        self.assertEqual(datos.type_emoji(datos.FUEGO), upload("pk_tipo_fuego"))

    async def test_failed_uploads_fall_back(self):
        error = discord.HTTPException(Mock(status=400, reason="Bad Request"), "límite")
        client = Mock(fetch_application_emojis=AsyncMock(return_value=[]), create_application_emoji=AsyncMock(side_effect=error))
        with self.assertLogs(pokemon_emojis.logger):
            await pokemon_emojis.sync(client)
        self.assertEqual(client.create_application_emoji.await_count, pokemon_emojis.MAX_FAILURES)
        self.assertEqual(datos.type_emoji(datos.FUEGO), "🔥")


class CogTests(unittest.IsolatedAsyncioTestCase):
    emojis: dict = {}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(db, "DB_PATH", Path(folder.name) / "test.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(pokemon_emojis, "_found", self.emojis)
        patcher.start()
        self.addCleanup(patcher.stop)
        partida.init_db()
        self.cog = pokemon.PokemonCog(Mock())
        self.cog.rng = random.Random(5)
        self.cog.enabled = True
        self.channel = SimpleNamespace(id=7, send=AsyncMock())
        self.card = None

    async def asyncTearDown(self):
        await self.cog.simulator.close()

    async def press(self, action, arg="", values=(), user=USER):
        """Pulsa algo del mensaje de USER y devuelve los controles de la tarjeta que queda."""
        interaction = Mock(channel=self.channel, message=Mock(id=1, channel=self.channel))
        interaction.user = SimpleNamespace(id=user)
        done = []
        interaction.response = Mock(defer=AsyncMock(side_effect=lambda: done.append(1)), edit_message=AsyncMock(),
                                    send_message=AsyncMock())
        interaction.response.is_done = lambda: bool(done)
        interaction.edit_original_response = AsyncMock()
        interaction.followup.send = AsyncMock()
        await self.cog.act(interaction, USER, action, str(arg), list(values))
        sent = interaction.edit_original_response.await_args or interaction.response.edit_message.await_args
        error = interaction.followup.send.await_args or interaction.response.send_message.await_args
        self.error = error.args[0] if error else None
        if sent is None:
            return None
        self.card = sent.kwargs["view"]
        return controls(self.card)

    async def begin(self, **changes):
        await self.press("start", values=["1"])
        await self.press("starter", "1.4")
        if changes:
            player = partida.load_player(USER)
            player.data.update(changes)
            partida.save_player(player)

    async def test_start_and_ownership(self):
        controls(pokemon.welcome_card(USER))
        await self.begin()
        self.assertIn("Charmander", texts(self.card))
        self.assertEqual(partida.load_player(USER).data["msg"], [7, 1])
        self.assertIsNone(await self.press("hub", user=OTHER))
        self.assertIn(f"<@{USER}>", self.error)

    async def test_every_screen(self):
        await self.begin(money=10 ** 7)
        player = partida.load_player(USER)
        player.progress.update(med=8, champ=1)
        player.data["regions"]["2"] = {"rank": 1, "med": 3, "champ": 0, "gift": 0}
        rng = random.Random(2)
        for species_id in (133, 445, 150, 292, 132, 25, 790) + tuple(range(200, 260)):
            player.add(datos.create(species_id, 60, rng, shiny=species_id == 25))
        for key in list(partida.ITEMS) + list(datos.ITEMS):
            player.give(key, 3)
        partida.save_player(player)
        for action, arg in (("hub", ""), ("bag", ""), ("travel", ""), ("box", 0), ("box", 1), ("box", 2), ("box", 99)):
            await self.press(action, arg)
            self.assertIsNone(self.error)
        for generation in datos.REGIONS:
            await self.press("dex", generation)
        for group in pokemon.SHOP_GROUPS:
            for page in range(3):
                await self.press("shop", f"{group}.{page}")
        for mon_id in list(player.mons)[:12]:
            for action in ("moves", "tm", "item", "train", "genes"):
                await self.press("prep", mon_id, [action])
                self.assertIsNone(self.error, action)
            for action in ("mon", "release", "join"):
                await self.press(action, mon_id)
                self.assertIsNone(self.error, action)

    async def test_problems_are_explained_in_place(self):
        """Lo que no se puede hacer se cuenta en la misma tarjeta, y no cambia nada."""
        await self.begin(money=0, explore_full=9e9, gym_at=9e9)
        for action, arg, values, text in (
                ("explore", "", ["bosque"], "descansando"), ("gym", "", [], "volver a intentarlo"),
                ("buy", "general.0", ["poke.1"], "No te llega"), ("evpick", 1, ["1"], "Es el único"),
                ("ivpick", 1, ["0"], "No te queda"), ("teach", "1." + datos.teachable(partida.load_player(USER).mons[1])[0], [], "No te llega")):
            before = partida.load_player(USER).data
            await self.press(action, arg, values)
            self.assertIsNone(self.error, action)
            self.assertIn(text, texts(self.card), action)
            self.assertEqual(partida.load_player(USER).data, before)

    async def test_button_next_to_text_reaches_discord(self):
        """discord.py tiene que encontrar también el botón que va al lado de un texto."""
        await self.begin()
        view = discord.ui.LayoutView(timeout=None)
        for item in list(self.card.children):
            view.add_item(item)
        button = next(item for item in view.walk_children() if getattr(item, "custom_id", "").endswith(":gym:"))
        section = next(item for item in view.walk_children() if isinstance(item, discord.ui.Section)
                       and getattr(item.accessory, "custom_id", None) == button.custom_id)
        replacement = pokemon.GameButton(USER, "gym")
        section._swap_item(button, replacement, button.custom_id)
        self.assertIs(section.accessory, replacement)

    async def test_full_dex_fits(self):
        await self.begin(dex={str(key): 2 for key in datos.SPECIES})
        for generation in datos.REGIONS:
            await self.press("dex", generation)

    async def test_builds(self):
        await self.begin(money=10 ** 6, bag={"poke": 5, "capsula": 1, "parche": 1, "chapa": 1, "menta": 1, "caramelo": 1})
        player = partida.load_player(USER)
        player.progress["med"] = 8
        player.add(datos.create(133, 40, random.Random(1)))
        partida.save_player(player)
        move = datos.teachable(player.mons[2])[0]
        await self.press("tminfo", 2, [move])
        await self.press("teach", f"2.{move}")
        await self.press("movespick", 2, [move])
        await self.press("buy", "elite.0", ["leftovers.1"])
        await self.press("hold", 2, ["leftovers"])
        await self.press("abilitypick", 2, [datos.SPECIES[133]["ao"]])
        await self.press("ivpick", 2, ["5"])
        await self.press("candy", 2)
        await self.press("evolvepick", 2, ["134"])
        await self.press("evpick", 2, ["5"])
        self.assertIsNone(self.error)
        mon = partida.load_player(USER, now=0).mons[2]
        self.assertEqual((mon["sp"], mon["it"], mon["mv"], mon["lv"], mon["iv"][5]), (134, "leftovers", [move], 41, 31))
        self.assertEqual(mon["ab"], datos.SPECIES[134]["ao"])
        self.assertEqual(partida.load_player(USER, now=mon["tr"]["until"]).mons[2]["ev"][5], 128)

    async def test_simulator_failure_costs_nothing(self):
        await self.begin()
        with patch.object(showdown, "missing", return_value="no está"):
            self.assertIsNone(await self.press("explore", "bosque"))
        self.assertIn("No has perdido nada", self.error)
        player = partida.load_player(USER)
        self.assertIsNone(player.data["battle"])
        self.assertEqual(player.explorations(0), 2)

    async def fight(self, menu="battle"):
        """Juega el combate en marcha pulsando lo primero que se pueda, hasta que acabe."""
        found = await self.press(menu)
        for _ in range(400):
            if partida.load_player(USER).data["battle"] is None:
                return
            usable = [item["custom_id"].split(":", 3)[3] for item in found if not item.get("disabled")]
            action, arg = next(part.split(":") for part in usable if part.split(":")[0] in ("move", "switch"))
            found = await self.press(action, arg)
            self.assertIsNone(self.error)
        self.fail("El combate no acaba")

    @unittest.skipIf(showdown.missing(), "simulador no instalado")
    async def test_wild_battle(self):
        await self.begin()
        player = partida.load_player(USER)
        datos.gain_xp(player.team[0], datos.xp_for_level(40))
        player.give("master")
        partida.save_player(player)
        while True:
            await self.press("explore", "bosque")
            if partida.load_player(USER).data["battle"]["info"]["kind"] == "wild":
                break
            player = partida.load_player(USER)
            player.data.update(battle=None, explore_full=0)
            partida.save_player(player)
        battle = partida.load_player(USER).data["battle"]
        self.assertEqual(battle["turn"], 1)
        await self.press("infomenu")
        self.assertIn("pot.", texts(self.card))
        await self.press("shop", "general")  # En pleno combate no se va a ningún sitio
        self.assertIn("salvaje", texts(self.card))
        await self.press("move", "0.1")  # Botón de otro momento: no gasta turno
        self.assertEqual(partida.load_player(USER).data["battle"]["choices"], battle["choices"])
        await self.cog.simulator.close()  # Como si se reiniciara a mitad
        await self.fight()
        player = partida.load_player(USER)
        self.assertEqual((player.data["battle"], len(player.mons)), (None, 1))  # Debilitado: se pierde
        self.assertNotIn("capturado", texts(self.card))

    @unittest.skipIf(showdown.missing(), "simulador no instalado")
    async def test_catch_in_battle(self):
        await self.begin()
        player = partida.load_player(USER)
        foe = datos.create(129, 5, random.Random(3))  # Magikarp: no hace daño
        player.give("master")
        player.data["bag"]["poke"] = 2
        await self.cog._start_battle(player, partida.Encounter(player.ready_team(), [foe], False, {
            "kind": "wild", "ids": [1], "foes": [foe], "title": "Magikarp salvaje"}), 0)
        partida.save_player(player)
        await self.press("catchmenu")
        self.assertIn("IVs", texts(self.card))
        self.cog.rng = Mock(random=lambda: 0.9999)  # Siempre se escapa
        for left in (1, 0):
            await self.press("catch", f"{partida.load_player(USER).data['battle']['seen']}.poke")
            self.assertIsNone(self.error)
            player = partida.load_player(USER)
            self.assertIn("se ha escapado", texts(self.card))
            self.assertEqual(player.count("poke"), left)
        battle = player.data["battle"]
        self.assertEqual((battle["turn"], battle["sides"][1][0]["hp"]), (3, battle["sides"][1][0]["maxhp"]))  # Gasta el turno
        self.assertEqual(battle["choices"].count("p1 pass"), 2)
        await self.press("catch", f"{battle['seen'] - 1}.master")  # Botón de otro turno
        self.assertEqual(partida.load_player(USER).count("master"), 1)
        await self.cog.simulator.close()  # Repetir el combate desde cero con turnos de ball en medio
        await self.press("move", f"{battle['seen']}.1")
        self.assertEqual(partida.load_player(USER).data["battle"]["turn"], 4)
        self.cog.rng = random.Random(1)
        await self.press("catch", f"{partida.load_player(USER).data['battle']['seen']}.master")
        self.assertIn("capturado", texts(self.card))
        player = partida.load_player(USER)
        self.assertEqual((player.data["battle"], [mon["sp"] for mon in player.team]), (None, [4, 129]))
        self.assertGreater(player.team[0]["xp"], datos.xp_for_level(5))  # Capturar también da experiencia

    async def test_pending_catch_of_the_old_rules(self):
        await self.begin(catch=datos.create(25, 5, random.Random(1)))
        self.assertEqual([mon["sp"] for mon in partida.load_player(USER).team], [4, 25])

    @unittest.skipIf(showdown.missing(), "simulador no instalado")
    async def test_gym_and_league(self):
        await self.begin()
        player = partida.load_player(USER)
        for species_id in (150, 249, 384, 445, 376):
            player.add(datos.create(species_id, 100, random.Random(species_id), iv=31))
        partida.make_first(player, 2)
        partida.save_player(player)
        for medals in range(datos.GYMS + 1):
            await self.press("gym")
            self.assertIsNone(self.error)
            await self.fight()
            player = partida.load_player(USER)
            self.assertEqual(player.progress["med"], min(medals + 1, 8))
            self.assertEqual(self.channel.send.await_count, medals + 1)
            player.data["gym_at"] = 0
            partida.save_player(player)
        self.assertEqual((player.progress["champ"], player.count("master")), (1, 1))

    @unittest.skipIf(showdown.missing(), "simulador no instalado")
    async def test_surrender_and_forced_switch(self):
        await self.begin()
        player = partida.load_player(USER)
        player.add(datos.create(129, 5, random.Random(1)))
        player.progress["med"] = 5
        partida.save_player(player)
        await self.press("gym")
        await self.fight()
        self.assertIn("Derrota", texts(self.card))
        player = partida.load_player(USER)
        self.assertEqual(player.progress["med"], 5)
        player.data["gym_at"] = 0
        partida.save_player(player)
        await self.press("gym")
        await self.press("switchmenu")
        await self.press("quitmenu")
        await self.press("quit", partida.load_player(USER).data["battle"]["seen"])
        self.assertIsNone(partida.load_player(USER).data["battle"])


class CogWithEmojisTests(CogTests):
    """Lo mismo con los emojis propios, que alargan mucho los textos: todo tiene que seguir cabiendo."""
    emojis = OWN_EMOJIS

    @unittest.skipIf(showdown.missing(), "simulador no instalado")
    async def test_longest_turn_fits(self):
        """El peor turno: registro lleno, seis rivales, dos tipos, estado y todas las características cambiadas."""
        await self.begin()
        player = partida.load_player(USER)
        for species_id in (6, 94, 149, 445, 130):
            player.add(datos.create(species_id, 50, random.Random(1), shiny=True))
        player.progress["med"] = 8
        partida.save_player(player)
        await self.press("gym")
        player = partida.load_player(USER)
        battle = player.data["battle"]
        for side in battle["sides"]:
            for mon in side:
                mon.update(status="tox", types=["Fighting", "Electric"], boosts={key: -6 for key in pokemon.BOOST_LABELS})
        battle["log"] = [f"{pokemon_emojis.emoji('estado_tox')} 🔵 **Garchomp** está gravemente envenenado"] * 60
        player.data["battle"]["info"]["title"] = f"{pokemon_emojis.emoji('menu_liga')} Campeón · Liga de Kanto"
        for menu in ("", "switch", "info", "catch", "quit"):
            controls(pokemon.battle_card(player, menu, "⚠️ Ahora mismo no puedes hacer eso."))


if __name__ == "__main__":
    unittest.main()
