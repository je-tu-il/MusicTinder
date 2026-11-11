# -*- coding: utf-8 -*-
import json
import os
import pickle
import tempfile
import unittest

from session_manager import (
    build_session_state,
    clear_saved_session,
    export_session_json,
    format_conflict_warning,
    import_session_json,
    load_session_file,
    reconcile_session_files,
    safe_delete_permanently,
    safe_move_to_trash,
    save_session_json,
)


class TestMusicTinderSessionManager(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root_dir = self.tmpdir.name
        self.tracks = []
        for idx in range(4):
            path = os.path.join(self.root_dir, f"track_{idx}.mp3")
            with open(path, "wb") as handle:
                handle.write(b"ID3test")
            self.tracks.append(path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_json_export_import_and_reset_roundtrip(self):
        session_path = os.path.join(self.root_dir, "session.json")
        export_path = os.path.join(self.root_dir, "backup.json")
        state = build_session_state(
            folder_path=self.root_dir,
            music_files=self.tracks,
            current_index=2,
            keep_list=[self.tracks[0]],
            delete_list=[self.tracks[1]],
        )
        save_session_json(state, session_path)
        export_session_json(state, export_path)

        loaded = load_session_file(session_path, legacy_pkl_path="")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["folder_path"], self.root_dir)
        self.assertEqual(loaded["current_index"], 2)

        imported = import_session_json(export_path)
        self.assertEqual(imported["keep_list"], [self.tracks[0]])
        self.assertEqual(imported["delete_list"], [self.tracks[1]])
        self.assertEqual(imported["music_files"], self.tracks)

        clear_saved_session(session_path, legacy_pkl_path="")
        self.assertIsNone(load_session_file(session_path, legacy_pkl_path=""))

    def test_legacy_pickle_migration_to_json(self):
        json_path = os.path.join(self.root_dir, "session.json")
        pkl_path = os.path.join(self.root_dir, "session.pkl")
        legacy = {
            "folder_path": self.root_dir,
            "music_files": self.tracks,
            "current_index": 1,
            "keep_list": [self.tracks[0]],
            "delete_list": [],
        }
        with open(pkl_path, "wb") as handle:
            pickle.dump(legacy, handle)

        loaded = load_session_file(json_path, legacy_pkl_path=pkl_path)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["current_index"], 1)
        self.assertTrue(os.path.exists(json_path))
        self.assertFalse(os.path.exists(pkl_path))

    def test_import_invalid_json_raises_value_error(self):
        bad_path = os.path.join(self.root_dir, "bad.json")
        with open(bad_path, "w", encoding="utf-8") as handle:
            json.dump({"folder_path": self.root_dir}, handle)
        with self.assertRaises(ValueError):
            import_session_json(bad_path)

    def test_reconcile_missing_files_gracefully(self):
        # Remove one track from keep, one from delete, one from remaining queue
        os.remove(self.tracks[0])  # was in past & keep_list
        os.remove(self.tracks[1])  # was in past & delete_list
        os.remove(self.tracks[2])  # was at current_index (remaining)

        state = build_session_state(
            folder_path=self.root_dir,
            music_files=self.tracks,
            current_index=2,
            keep_list=[self.tracks[0]],
            delete_list=[self.tracks[1]],
        )

        cleaned, report = reconcile_session_files(state)
        self.assertTrue(report["has_conflicts"])
        self.assertFalse(report["is_empty_session"])
        self.assertEqual(report["missing_keep"], [self.tracks[0]])
        self.assertEqual(report["missing_delete"], [self.tracks[1]])
        self.assertEqual(report["missing_remaining"], [self.tracks[2]])
        self.assertEqual(cleaned["music_files"], [self.tracks[3]])
        self.assertEqual(cleaned["current_index"], 0)
        self.assertEqual(cleaned["keep_list"], [])
        self.assertEqual(cleaned["delete_list"], [])
        self.assertIn("Conflit détecté", format_conflict_warning(report))

    def test_safe_move_to_trash_and_delete_skip_missing_files(self):
        missing_track = os.path.join(self.root_dir, "already_gone.mp3")
        trash_res = safe_move_to_trash([self.tracks[0], missing_track], self.root_dir)
        self.assertEqual(trash_res["moved"], [self.tracks[0]])
        self.assertEqual(trash_res["missing"], [missing_track])
        self.assertEqual(trash_res["errors"], [])
        self.assertTrue(
            os.path.isfile(os.path.join(self.root_dir, "_Corbeille_MusicTinder", "track_0.mp3"))
        )

        del_res = safe_delete_permanently([self.tracks[1], missing_track])
        self.assertEqual(del_res["deleted"], [self.tracks[1]])
        self.assertEqual(del_res["missing"], [missing_track])
        self.assertFalse(os.path.exists(self.tracks[1]))


if __name__ == "__main__":
    unittest.main()
