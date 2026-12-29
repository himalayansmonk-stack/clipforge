"""Known HUD timelines. Inputs contain no video-specific timestamps or labels."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wukong import frame_features, choose_combat


class WukongTests(unittest.TestCase):
    def timeline(self, duration=120):
        frames = [dict(hud=False, enemy_bars=0, boss_bar=False, reward=False) for _ in range(duration * 2)]
        motion, audio = [.03] * duration, [.02] * duration
        return frames, motion, audio

    def paint(self, frames, start, end, **values):
        for f in frames[start * 2:end * 2]:
            f.update(values)

    def test_hud_gate_rejects_cinematic_audio_and_red_shapes(self):
        f, m, a = self.timeline()
        self.paint(f, 20, 35, enemy_bars=2)
        self.paint(f, 36, 44, reward=True)
        m[15:40], a[15:40] = [.9] * 25, [.8] * 25
        clips, d = choose_combat(m, a, f, 120, 60, 6)
        self.assertEqual(clips, [])
        self.assertEqual(d['hud_seconds'], 0)

    def test_encounter_keeps_onset_and_reward_tail(self):
        f, m, a = self.timeline()
        self.paint(f, 10, 60, hud=True)
        self.paint(f, 20, 27, enemy_bars=1)
        self.paint(f, 30, 36, reward=True)
        m[18:28], a[18:28] = [.6] * 10, [.6] * 10
        clips, d = choose_combat(m, a, f, 120, 60, 6)
        self.assertEqual(len(clips), 1)
        self.assertLess(clips[0]['start'], 20)
        self.assertGreaterEqual(clips[0]['end'], 34)
        self.assertGreaterEqual(clips[0]['aftermath'], 4)
        self.assertIn('reward', clips[0]['combat_evidence'])

    def test_walking_and_loot_without_enemy_or_impact_do_not_start_fights(self):
        f, m, a = self.timeline()
        self.paint(f, 10, 100, hud=True)
        self.paint(f, 40, 50, reward=True)
        m, a = [.7] * 120, [.7] * 120
        self.assertEqual(choose_combat(m, a, f, 120, 60, 6)[0], [])

    def test_boss_health_still_visible_prevents_a_claimed_payoff(self):
        f, m, a = self.timeline()
        self.paint(f, 10, 120, hud=True)
        self.paint(f, 20, 120, boss_bar=True)
        self.paint(f, 70, 80, reward=True)
        m[20:70], a[20:70] = [.6] * 50, [.6] * 50
        clips, d = choose_combat(m, a, f, 120, 60, 6)
        self.assertEqual(clips, [])
        self.assertTrue(d['rejected'])

    def test_source_ending_before_aftermath_is_rejected(self):
        f, m, a = self.timeline(60)
        self.paint(f, 10, 60, hud=True)
        self.paint(f, 20, 55, enemy_bars=1)
        self.paint(f, 58, 60, reward=True)
        self.assertEqual(choose_combat(m, a, f, 60, 60, 3)[0], [])

    def test_source_starting_midfight_is_not_called_a_complete_encounter(self):
        f, m, a = self.timeline(60)
        self.paint(f, 0, 60, hud=True)
        self.paint(f, 0, 15, enemy_bars=1)
        self.paint(f, 18, 24, reward=True)
        clips, d = choose_combat(m, a, f, 60, 60, 3)
        self.assertEqual(clips, [])
        self.assertTrue(any('setup' in x['reason'] for x in d['rejected']))

    def test_too_long_encounter_is_not_silently_cut_to_budget(self):
        f, m, a = self.timeline()
        self.paint(f, 1, 100, hud=True)
        self.paint(f, 15, 65, enemy_bars=1)
        self.paint(f, 66, 74, reward=True)
        m[10:65], a[10:65] = [.6] * 55, [.6] * 55
        clips, d = choose_combat(m, a, f, 120, 15, 3)
        self.assertEqual(clips, [])
        self.assertTrue(any('budget' in x['reason'] for x in d['rejected']))

    def test_moving_bright_shapes_are_not_stable_reward_text(self):
        f, m, a = self.timeline()
        self.paint(f, 10, 100, hud=True)
        self.paint(f, 20, 25, enemy_bars=1)
        for i in range(60, 76):
            f[i].update(reward=True, reward_mask=255 << (i * 8))
        self.assertEqual(choose_combat(m, a, f, 120, 60, 6)[0], [])

    def test_synthetic_standard_hud_recognized_and_black_frame_rejected(self):
        frame = bytearray(640 * 360 * 3)
        def line(y, color):
            for x in range(70, 178):
                j = (y * 640 + x) * 3
                frame[j:j + 3] = bytes(color)
        line(327, (220, 220, 220))
        line(335, (40, 90, 140))
        line(340, (150, 120, 50))
        self.assertTrue(frame_features(frame)['hud'])
        self.assertFalse(frame_features(bytes(len(frame)))['hud'])
        with self.assertRaises(ValueError):
            frame_features(b'partial')


if __name__ == '__main__':
    unittest.main()
