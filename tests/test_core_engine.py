import unittest
from core_engine import categorize_track_swipe

class TestMusicTinder(unittest.TestCase):
    def test_swipe(self):
        t = {"title": "Song A", "artist": "Artist B"}
        res = categorize_track_swipe(t, "right")
        self.assertEqual(res["decision"], "KEEP")

if __name__ == "__main__":
    unittest.main()
