import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


class CoreTests(unittest.TestCase):
    def test_youtube_supported_forms(self):
        for url in ('https://youtu.be/abcdefghijk?t=12',
                    'https://www.youtube.com/watch?v=abcdefghijk&list=123',
                    'https://youtube.com/live/abcdefghijk',
                    'https://youtube.com/shorts/abcdefghijk'):
            self.assertEqual(server.youtube_id(url), 'abcdefghijk')

    def test_url_rejects_foreign_hosts_and_malformed_ids(self):
        for url in ('https://youtube.com.evil.example/watch?v=abcdefghijk',
                    'http://youtube.com/watch?v=abcdefghijk',
                    'https://youtube.com/watch?v=short',
                    'https://user:pass@youtube.com/watch?v=abcdefghijk',
                    'file:///etc/passwd', 'https://youtube.com:1234/watch?v=abcdefghijk'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                server.youtube_id(url)

    def test_no_path_traversal(self):
        for pid in ('../file', 'A' * 32, '.', 'a' * 31):
            with self.assertRaises(ValueError):
                server.project_dir(pid)

    def test_trim_rejects_nonfinite_and_out_of_bounds(self):
        for start, end in ((math.nan, 20), (0, math.inf), (-1, 5), (8, 5),
                           (0, 201), (0, .5), ('bad', 5)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                server.validate_trim(start, end, 200)
        self.assertEqual(server.validate_trim(1.25, 4.75, 10), (1.25, 4.75))

    def test_selection_preserves_lead_in_at_known_peak(self):
        motion, energy = [0.0] * 120, [0.0] * 120
        motion[60] = 1
        clips, _ = server.choose_candidates(motion, energy, 120, 30, 1)
        self.assertLess(clips[0]['start'], 60)
        self.assertGreater(clips[0]['end'], 60)
        self.assertEqual(clips[0]['peak'], 60)
        self.assertEqual(clips[0]['activity'], 100)

    def test_selections_fit_short_source(self):
        clips, _ = server.choose_candidates([.5] * 7, [0] * 7, 6.2, 60, 6)
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0]['start'], 0)
        self.assertEqual(clips[0]['end'], 6.2)

    def test_candidates_suppress_substantial_overlap(self):
        motion = [.05] * 180
        for a, b in ((20, 30), (80, 90), (140, 150)):
            motion[a:b] = [.8] * (b - a)
        clips, _ = server.choose_candidates(motion, [0] * 180, 180, 30, 6)
        self.assertEqual(len(clips), 3)
        for i, clip in enumerate(clips):
            for other in clips[i + 1:]:
                overlap = max(0, min(clip['end'], other['end']) - max(clip['start'], other['start']))
                self.assertLessEqual(overlap, 10.5)

    def test_normalize_handles_silence(self):
        self.assertEqual(server.normalize([0, 0]), [0, 0])
        self.assertEqual(server.normalize([2, 4]), [.5, 1])

    def test_import_window_handles_long_recordings_and_short_remainders(self):
        info = dict(duration=7200, is_live=False, live_status='was_live')
        self.assertEqual(server.validate_import_window(info, 3600, 5), 3900)
        self.assertEqual(server.validate_import_window(info, 7100, 30), 7200)
        self.assertEqual(server.validate_import_window(dict(duration=70), 0, 5), 70)

    def test_import_rejects_live_unbounded_and_invalid_windows(self):
        cases = [(dict(duration=3600, is_live=True), 0, 5),
                 (dict(duration=0), 0, 5), (dict(duration=50), 51, 5),
                 (dict(duration=50), -1, 5), (dict(duration=50), math.nan, 5),
                 (dict(duration=50), 0, 7), (dict(duration=50), 48, 5)]
        for info, start, minutes in cases:
            with self.subTest(info=info, start=start), self.assertRaises(ValueError):
                server.validate_import_window(info, start, minutes)

    def test_youtube_failures_are_actionable(self):
        self.assertIn('sign-in', server.youtube_error_message('Sign in to confirm you are not a bot'))
        self.assertIn('private', server.youtube_error_message('Private video'))
        self.assertIn('403', server.youtube_error_message('HTTP Error 403: Forbidden'))
        self.assertIn('timed out', server.youtube_error_message('read timed out'))


if __name__ == '__main__':
    unittest.main()
