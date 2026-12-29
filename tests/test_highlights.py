"""Known timelines: complete sequences, delayed reactions, cuts and source edges."""
import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from highlights import choose_candidates


class MomentTests(unittest.TestCase):
    def signals(self, seconds=180):
        return [.05] * seconds, [.02] * seconds

    def test_groups_fight_bursts_with_buildup_and_settling_tail(self):
        m, a = self.signals()
        m[40:48], a[40:48] = [.8] * 8, [.6] * 8
        m[50:59], a[50:59] = [.9] * 9, [.7] * 9
        clips, _ = choose_candidates(m, a, 180, 30, 6)
        self.assertEqual(len(clips), 1)
        c = clips[0]
        self.assertLess(c['start'], 40)
        self.assertGreaterEqual(c['end'], 62)
        self.assertGreater(c['end'] - c['start'], 30)
        self.assertFalse(c['needs_review'])

    def test_waits_for_delayed_audio_response(self):
        m, a = self.signals()
        m[40:49] = [.8] * 9
        a[54:59] = [.9] * 5
        clips, _ = choose_candidates(m, a, 180, 30, 6)
        self.assertEqual(len(clips), 1)
        self.assertLess(clips[0]['start'], 40)
        self.assertGreaterEqual(clips[0]['end'], 61)
        self.assertFalse(clips[0]['needs_review'])

    def test_sustained_sequence_outranks_one_frame_cut(self):
        m, a = self.signals()
        a = [0.] * 180
        m[20] = 1.
        m[80:90] = [.65] * 10
        clips, _ = choose_candidates(m, a, 180, 30, 2)
        self.assertTrue(80 <= clips[0]['peak'] < 90)
        flash = next(c for c in clips if c['peak'] == 20)
        self.assertTrue(flash['needs_review'])
        self.assertLess(flash['moment_score'], clips[0]['moment_score'])

    def test_separate_encounters_stay_separate_and_do_not_fill_quota(self):
        m, a = self.signals()
        m[20:30], m[90:100] = [.9] * 10, [.8] * 10
        clips, _ = choose_candidates(m, a, 180, 30, 6)
        self.assertEqual(len(clips), 2)
        self.assertLess(clips[0]['end'], clips[1]['start'])

    def test_silence_and_constant_background_are_not_events(self):
        for m, a in (([0.] * 180, [0.] * 180), ([1.] * 180, [1.] * 180), ([.3] * 180, [.8] * 180)):
            with self.subTest(m=m[0], a=a[0]):
                self.assertEqual(choose_candidates(m, a, 180, 30, 3)[0], [])

    def test_short_source_remains_whole_for_manual_review(self):
        clips, _ = choose_candidates([.5] * 7, [0.] * 7, 6.2, 30, 6)
        self.assertEqual(len(clips), 1)
        self.assertEqual((clips[0]['start'], clips[0]['end']), (0, 6.2))
        self.assertTrue(clips[0]['needs_review'])
        self.assertEqual(clips[0]['moment_score'], 0)

    def test_small_background_fluctuations_are_not_distinct_moments(self):
        m = [.7 + .004 * math.sin(i) for i in range(180)]
        a = [.8 + .004 * math.cos(i) for i in range(180)]
        self.assertEqual(choose_candidates(m, a, 180, 30, 3)[0], [])

    def test_unresolved_long_fight_is_flagged_once_and_bounded(self):
        m, a = self.signals(600)
        m[40:500], a[40:500] = [.8] * 460, [.6] * 460
        clips, _ = choose_candidates(m, a, 600, 60, 6)
        self.assertEqual(len(clips), 1)
        self.assertLessEqual(clips[0]['end'] - clips[0]['start'], 96)
        self.assertTrue(clips[0]['needs_review'] and clips[0]['length_limited'])
        self.assertIn('Action continues', clips[0]['reason'])

    def test_source_boundaries_do_not_claim_complete_context(self):
        for start, end in ((0, 10), (90, 100)):
            m, a = self.signals(100)
            m[start:end] = [.9] * (end - start)
            clips, _ = choose_candidates(m, a, 100, 30, 1)
            self.assertEqual(len(clips), 1)
            self.assertTrue(clips[0]['needs_review'])
            self.assertGreaterEqual(clips[0]['start'], 0)
            self.assertLessEqual(clips[0]['end'], 100)

    def test_fractional_duration_and_missing_audio_stay_inside_source(self):
        clips, activity = choose_candidates([0.] * 25 + [.9] * 6, [], 30.2, 15, 3)
        self.assertEqual(len(activity), 31)
        self.assertTrue(clips)
        for c in clips:
            self.assertTrue(0 <= c['start'] < c['peak'] < c['end'] <= 30.2)
            self.assertLessEqual(c['end'] - c['start'], 180)

    def test_nonfinite_measurements_are_not_exported_as_nan(self):
        clips, activity = choose_candidates([math.nan, math.inf, 1, 0, 0], [], 5, 15, 1)
        self.assertTrue(all(map(math.isfinite, activity)))
        self.assertTrue(all(math.isfinite(clips[0][k]) for k in ('start', 'end', 'moment_score')))


if __name__ == '__main__':
    unittest.main()
