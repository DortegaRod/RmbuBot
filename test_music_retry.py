"""Pruebas de cola sin conexión a Discord ni a YouTube."""
import asyncio
import importlib.util
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import youtube_setup


class RetryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        config = SimpleNamespace(MAX_QUEUE_SIZE=100, INACTIVITY_TIMEOUT=300,
                                 DEFAULT_VOLUME=0.5, EMPTY_CHANNEL_TIMEOUT=60, YOUTUBE_COOKIES=None)
        with patch.dict(sys.modules, discord=MagicMock(), yt_dlp=MagicMock(), config=config), \
                patch.object(youtube_setup, "find_runtime", return_value=({}, [])):
            spec = importlib.util.spec_from_file_location("music_test", "music.py")
            self.music = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.music)
        self.vc = MagicMock()
        self.vc.is_playing.return_value = self.vc.is_paused.return_value = False
        self.player = self.music.music_manager.get_player(SimpleNamespace(id=1, voice_client=self.vc))
        self.addCleanup(self.player.cleanup)
        self.alert = AsyncMock()
        self.music.music_manager.on_track_error = self.alert
        self.songs = [self.music.Song(name, name) for name in ("uno", "dos")]
        self.player.queue.extend(self.songs)
        self.music._prepare_stream = AsyncMock(return_value=youtube_setup.YOUTUBE_VERIFICATION)

    async def test_repeated_block_then_success(self):
        m = self.music
        m.YOUTUBE_RETRY_SECONDS = 0
        m._prepare_stream.side_effect = [m.YOUTUBE_VERIFICATION, m.YOUTUBE_VERIFICATION, None]
        await m.play_next(self.vc, self.player)
        self.assertEqual(list(self.player.queue), self.songs)
        await m.play_next(self.vc, self.player)
        m._prepare_stream.assert_awaited_once()
        await self.player.youtube_retry
        await self.player.youtube_retry
        self.alert.assert_awaited_once()
        self.vc.play.assert_called_once()
        self.assertIs(self.player.current, self.songs[0])
        self.assertEqual(list(self.player.queue), self.songs[1:])

    async def test_skip_then_stop(self):
        await self.music.play_next(self.vc, self.player)
        task = self.player.youtube_retry
        self.assertIs(self.player.remove_at(0), self.songs[0])
        self.assertIs(self.player.queue[0], self.songs[1])
        self.music.music_manager.remove_player(1)
        await asyncio.sleep(0)
        self.assertTrue(task.cancelled())
        self.assertFalse(self.player.queue)

    async def test_clear(self):
        await self.music.play_next(self.vc, self.player)
        self.player.clear_queue()
        self.assertIsNone(self.player.youtube_retry)
        self.assertFalse(self.player.queue)

    async def test_unavailable_still_skips(self):
        self.music._prepare_stream.side_effect = ["vídeo privado", None]
        await self.music.play_next(self.vc, self.player)
        self.assertIsNone(self.player.youtube_retry)
        self.assertIs(self.player.current, self.songs[1])
