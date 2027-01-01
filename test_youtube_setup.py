import subprocess
import unittest
from unittest.mock import Mock, mock_open, patch

from youtube_setup import cookie_issue, find_runtime, youtube_error


class YouTubeSetupTests(unittest.TestCase):
    def test_age_is_not_bot_verification(self):
        self.assertIn("edad", youtube_error("Sign in to confirm your age"))
        self.assertIn("robot", youtube_error("Sign in to confirm you’re not a bot"))
        self.assertIsNone(youtube_error("Private video"))

    @patch.dict("sys.modules", {"deno": None})
    @patch("youtube_setup.shutil.which", side_effect=lambda name: name)
    @patch("youtube_setup.subprocess.run")
    def test_node_fallback(self, run, which):
        run.side_effect = [subprocess.TimeoutExpired("deno", 5), Mock(stdout="v22.1.0")]
        runtimes, issues = find_runtime()
        self.assertEqual(runtimes, {"node": {"path": "node"}})
        self.assertEqual(len(issues), 1)

    @patch.dict("sys.modules", {"deno": None})
    @patch("youtube_setup.shutil.which", side_effect=lambda name: name)
    @patch("youtube_setup.subprocess.run")
    def test_versions(self, run, which):
        run.side_effect = [Mock(stdout="deno 2.2.0"), Mock(stdout="v20.0.0"), Mock(stdout="deno 2.3.0")]
        self.assertFalse(find_runtime()[0])
        self.assertIn("deno", find_runtime()[0])

    def test_cookie_file(self):
        path = Mock()
        for domain, expiry, valid in [(".youtube.com", 0, True), (".youtube.com", 1, False),
                                      ("notyoutube.com", 0, False)]:
            data = (f"# Netscape HTTP Cookie File\n#HttpOnly_{domain}\tTRUE\t/\tTRUE\t"
                    f"{expiry}\tSID\tfake\n")
            path.open = mock_open(read_data=data)
            self.assertEqual(cookie_issue(path) is None, valid)
        path.open = mock_open(read_data="[]")
        self.assertIn("Netscape", cookie_issue(path))
