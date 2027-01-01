import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault("TOKEN", "test")

import discord

import db
import jugar
from palabra import SPAIN_TZ

GUILD, CHANNEL, ROLE, HOST = 1, 2, 3, 4
NOW = 1_800_000_000


def texts(card) -> str:
    return "\n".join(item.content for item in card.walk_children() if isinstance(item, discord.ui.TextDisplay))


def custom_ids(card) -> list:
    return [item["custom_id"] for row in card.to_components()[0]["components"] if row["type"] == 1
            for item in row["components"]]


class ParseTimeTests(unittest.TestCase):
    now = datetime(2027, 1, 1, 21, 0, tzinfo=SPAIN_TZ)

    def test_formats(self):
        for text in ("22:30", "22.30", "22h30", " 22:30h "):
            self.assertEqual(jugar.parse_time(text, self.now), datetime(2027, 1, 1, 22, 30, tzinfo=SPAIN_TZ), text)
        for text in ("22", "22h"):
            self.assertEqual(jugar.parse_time(text, self.now), datetime(2027, 1, 1, 22, 0, tzinfo=SPAIN_TZ), text)

    def test_past_is_tomorrow(self):
        for text in ("20:59", "21:00"):
            moment = jugar.parse_time(text, self.now)
            self.assertEqual(moment.day, 2)
            self.assertTrue(jugar.describe_time(moment, self.now).startswith("mañana"))

    def test_invalid(self):
        for text in ("", "24:00", "22:60", "luego", "22:3", "-1"):
            self.assertIsNone(jugar.parse_time(text, self.now), text)


class JugarTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(db, "DB_PATH", Path(folder.name) / "test.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        jugar.init_db()
        jugar._locks.clear()
        jugar.set_channel_id(GUILD, CHANNEL)
        jugar.set_role_ids(GUILD, [ROLE])

        self.message = SimpleNamespace(edit=AsyncMock())
        self.channel = Mock(id=CHANNEL, mention=f"<#{CHANNEL}>")
        self.channel.send = AsyncMock(return_value=SimpleNamespace(id=99))
        self.channel.get_partial_message.return_value = self.message
        self.channel.permissions_for.return_value = SimpleNamespace(mention_everyone=True)
        self.role = Mock(id=ROLE, mention=f"<@&{ROLE}>", mentionable=False)
        self.role.name = "Valorant"
        self.guild = Mock(id=GUILD)
        self.guild.get_channel.side_effect = {CHANNEL: self.channel}.get
        self.guild.get_role.side_effect = {ROLE: self.role}.get
        self.cog = jugar.JugarCog(Mock(get_guild=Mock(return_value=self.guild)))

    def interaction(self, user_id=HOST, admin=False, channel_id=CHANNEL):
        result = Mock(guild=self.guild, guild_id=GUILD, channel_id=channel_id)
        result.user = SimpleNamespace(id=user_id, guild_permissions=SimpleNamespace(manage_guild=admin))
        result.response = Mock(send_message=AsyncMock(), edit_message=AsyncMock(), defer=AsyncMock())
        result.response.is_done.return_value = False
        result.followup.send = AsyncMock()
        return result

    async def call(self, interaction, rol=str(ROLE), hora=None):
        await self.cog.jugar.callback(self.cog, interaction, rol, hora)

    def game(self, inicio=NOW):
        game_id = jugar.create_game(GUILD, CHANNEL, ROLE, "Valorant", HOST, NOW - 600, inicio)
        jugar.set_message(game_id, 99)
        return game_id

    async def test_publishes_and_pings_only_the_role(self):
        await self.call(self.interaction(), hora="22:30")
        sent = self.channel.send.await_args.kwargs
        self.assertIn(f"<@&{ROLE}>", texts(sent["view"]))
        allowed = sent["allowed_mentions"].to_dict()
        self.assertEqual((allowed["parse"], allowed["roles"]), ([], [ROLE]))
        self.assertEqual(len(custom_ids(sent["view"])), 4)
        game = jugar.get_game(1)
        self.assertEqual((game.message_id, game.con_hora), (99, 1))
        self.assertEqual(jugar.get_votes(1)[jugar.YES], [HOST])

    async def test_refusals(self):
        for interaction, options in [(self.interaction(channel_id=7), {}), (self.interaction(), {"rol": "Admin"}),
                                     (self.interaction(), {"hora": "luego"})]:
            await self.call(interaction, **options)
            self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])
        self.channel.send.assert_not_awaited()

    async def test_cooldown_except_admins(self):
        await self.call(self.interaction())
        await self.call(self.interaction(user_id=5), rol="@valorant")
        self.assertEqual(self.channel.send.await_count, 1)
        await self.call(self.interaction(user_id=5, admin=True))
        self.assertEqual(self.channel.send.await_count, 2)

    async def test_failed_send_leaves_nothing(self):
        self.channel.send.side_effect = discord.HTTPException(Mock(status=403, reason="x"), "x")
        await self.call(self.interaction())
        self.assertIsNone(jugar.get_game(1))

    async def test_vote_changes_and_toggles(self):
        game_id = self.game()
        for vote, expected in [("si", "si"), ("puede", "puede"), ("puede", None)]:
            interaction = self.interaction(user_id=5)
            await jugar.VoteButton(game_id, vote).callback(interaction)
            interaction.response.edit_message.assert_awaited_once()
            votes = jugar.get_votes(game_id)
            self.assertEqual([key for key in votes if 5 in votes[key]], [expected] if expected else [])

    async def test_cancel(self):
        game_id = self.game()
        jugar.toggle_vote(game_id, 5, "puede")
        jugar.toggle_vote(game_id, 6, "no")
        await jugar.CancelButton(game_id).callback(self.interaction(user_id=5))
        self.assertEqual(jugar.get_game(game_id).estado, jugar.OPEN)
        interaction = self.interaction()
        await jugar.CancelButton(game_id).callback(interaction)
        self.assertEqual(custom_ids(interaction.response.edit_message.await_args.kwargs["view"]), [])
        notice = self.channel.send.await_args.args[0]
        self.assertIn("<@5>", notice)
        self.assertNotIn("<@6>", notice)
        self.assertNotIn(f"<@{HOST}>", notice)
        late = self.interaction(user_id=8)
        await jugar.VoteButton(game_id, "si").callback(late)
        late.response.edit_message.assert_not_awaited()

    async def test_reminds_once_then_closes(self):
        game_id = self.game()
        jugar.toggle_vote(game_id, 5, "puede")
        jugar.toggle_vote(game_id, 6, "no")
        await self.cog.check_games(NOW - 1)
        self.channel.send.assert_not_awaited()
        await self.cog.check_games(NOW)
        await self.cog.check_games(NOW + 15)
        self.channel.send.assert_awaited_once()
        self.assertTrue(self.channel.send.await_args.args[0].endswith(f"<@{HOST}> <@5>"))
        await self.cog.check_games(NOW + jugar.CLOSE_AFTER)
        self.assertEqual(jugar.get_game(game_id).estado, jugar.CLOSED)
        self.message.edit.assert_awaited_once()

    async def test_no_reminder_for_now_or_too_late(self):
        self.game(inicio=None)
        self.game()
        await self.cog.check_games(NOW + jugar.REMIND_GRACE + 1)
        self.channel.send.assert_not_awaited()

    async def test_crowded_card_fits(self):
        game_id = self.game()
        big = 10 ** 18
        for i in range(300):
            jugar.toggle_vote(game_id, big + i, ("si", "puede", "no")[i % 3])
        self.assertLess(len(texts(jugar.game_card(jugar.get_game(game_id)))), 4000)
        await self.cog.check_games(NOW)
        self.assertTrue(all(len(call.args[0]) <= 2000 for call in self.channel.send.await_args_list))
        self.assertEqual(sum(call.args[0].count("<@") for call in self.channel.send.await_args_list), 201)

    # ---------- /setup-jugar ----------

    def set_roles(self, *roles):
        """Pone en el servidor roles (id, nombre, se puede mencionar, es de un bot), además de @everyone."""
        made = [Mock(id=GUILD, mentionable=True, managed=False, is_default=Mock(return_value=True))]
        for role_id, name, mentionable, managed in roles:
            role = Mock(id=role_id, mention=f"<@&{role_id}>", mentionable=mentionable, managed=managed)
            role.name = name
            role.is_default.return_value = False
            made.append(role)
        self.guild.roles = made
        self.guild.get_role.side_effect = {role.id: role for role in made}.get

    def menus(self):
        card = jugar.config_card(self.guild)
        card.to_components()
        return [item for item in card.walk_children() if isinstance(item, jugar.GameRolesSelect)]

    async def test_menu_offers_only_pingable_roles(self):
        self.set_roles((10, "LEYENDA", False, False), (11, "SCP", True, False), (12, "LETHAL", True, False),
                       (13, "Bot", True, True), (ROLE, "Valorant", False, False))
        [menu] = self.menus()
        # Valorant no se puede mencionar, pero ya estaba elegido: sale para poder quitarlo
        self.assertEqual([(option.label, option.default) for option in menu.options],
                         [("LETHAL", False), ("SCP", False), ("Valorant", True)])

    async def test_each_menu_keeps_the_choices_of_the_others(self):
        self.set_roles(*((100 + i, f"Juego {i:02}", True, False) for i in range(30)))
        jugar.set_role_ids(GUILD, [100, 128])
        first, second = self.menus()
        self.assertEqual((len(first.options), len(second.options)), (25, 5))
        interaction = self.interaction(admin=True)
        first._values = ["101", "102"]
        await first.callback(interaction)
        interaction.response.edit_message.assert_awaited_once()
        self.assertEqual(sorted(jugar.get_role_ids(GUILD)), [101, 102, 128])
        second = self.menus()[1]
        second._values = []
        await second.callback(self.interaction(admin=True))
        self.assertEqual(sorted(jugar.get_role_ids(GUILD)), [101, 102])

    async def test_config_without_pingable_roles(self):
        self.set_roles((10, "LEYENDA", False, False))
        self.assertEqual(self.menus(), [])


if __name__ == "__main__":
    unittest.main()
