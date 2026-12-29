"""Deterministic Black Myth: Wukong HUD signals; no learned model or OCR.

Coordinates refer to a 640x360 version of a standard 16:9 gameplay recording.
Unknown layouts must remain reviewable rather than being called complete fights.
"""
import math
import uuid
import subprocess
import tempfile
import threading


def scan_video(path, duration, progress=None):
    """Stream frames with bounded memory; timeout/cancellation kills the child."""
    frames = []
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(['ffmpeg', '-v', 'error', '-threads', '2', '-filter_threads', '1',
            '-i', str(path), '-an', '-vf', 'fps=2,scale=640:360', '-threads', '2',
            '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'], stdout=subprocess.PIPE, stderr=errors,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        expired = threading.Event()
        def timeout():
            expired.set()
            if process.poll() is None:
                process.kill()
        timer = threading.Timer(600, timeout)
        timer.daemon = True
        timer.start()
        try:
            size = WIDTH * HEIGHT * 3
            while True:
                raw = process.stdout.read(size)
                if not raw:
                    break
                if len(raw) != size:
                    raise ValueError('Incomplete gameplay frame; retry analysis.')
                frames.append(frame_features(raw))
                if progress and len(frames) % 10 == 0:
                    progress(min(1., len(frames) / max(1, duration * 2)))
            process.wait()
            if expired.is_set():
                raise ValueError('Gameplay HUD scan timed out; try a shorter section.')
            if process.returncode:
                raise ValueError('Could not read gameplay frames; retry analysis.')
            if len(frames) < int(duration * 2) - 2:
                raise ValueError('Gameplay scan ended before the recording did.')
            return frames
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdout.close()

VERSION = 'wukong-hud-v3'
WIDTH, HEIGHT = 640, 360


def frame_features(rgb):
    if len(rgb) != WIDTH * HEIGHT * 3:
        raise ValueError('Expected a 640x360 RGB frame.')
    def pixel(x, y):
        i = (y * WIDTH + x) * 3
        return rgb[i], rgb[i + 1], rgb[i + 2]
    white_rows, blue_rows, gold_rows = [], [], []
    for y in range(323, 343):
        white = blue = gold = 0
        for x in range(68, 184):
            r, g, b = pixel(x, y)
            white += min(r, g, b) > 130 and max(r, g, b) - min(r, g, b) < 55
            blue += b > 55 and b > r * 1.25 and g > r * 1.1
            gold += r > 70 and g > 55 and r > b * 1.3 and g > b * 1.2
        white_rows.append(white)
        blue_rows.append(blue)
        gold_rows.append(gold)
    health = max(white_rows[:11]) / 110
    hud = max(blue_rows) >= 38 and max(gold_rows) >= 35 and max(white_rows) >= 8
    # Thin red fills enclosed by a dark horizontal outline above ordinary enemies.
    # Burning weapons are thicker and rarely have dark rows on both sides.
    bars = []
    for y in range(35, 302, 2) if hud else ():
        start = None
        for x in range(25, 616):
            r, g, b = pixel(x, y)
            red = 45 < r < 195 and r > g * 1.5 and r > b * 1.5 and g < 80 and b < 80
            if red and start is None:
                start = x
            if start is not None and (not red or x == 615):
                end = x if not red else x + 1
                length = end - start
                if 5 <= length <= 115:
                    top = sum(max(pixel(xx, y - 2)) < 65 for xx in range(start, end)) / length
                    bottom = sum(max(pixel(xx, y + 2)) < 65 for xx in range(start, end)) / length
                    marker = sum(min(pixel(xx, yy)) > 110 and max(pixel(xx, yy)) - min(pixel(xx, yy)) < 50
                                 for xx in range(max(0, start - 5), start)
                                 for yy in range(y - 3, y + 4))
                    if top >= .7 and bottom >= .7 and marker >= 2:
                        bars.append((start, y, length))
                start = None
        if len(bars) >= 3:
            break
    # Fixed right-side reward bands: neutral text over a dark translucent strip.
    text_rows = []
    reward_mask = 0
    for y in range(166, 210):
        white = dark = 0
        for x in range(518, 637):
            r, g, b = pixel(x, y)
            white += min(r, g, b) > 95 and max(r, g, b) - min(r, g, b) < 45
            if min(r, g, b) > 95 and max(r, g, b) - min(r, g, b) < 45:
                reward_mask |= 1 << ((y - 166) * 119 + x - 518)
            dark += max(r, g, b) < 100
        text_rows.append(4 <= white <= 65 and dark >= 85)
    reward = any(sum(text_rows[i:i + 8]) >= 4 for i in (0, 16, 32))
    boss = 0
    if hud:
        for y in range(302, 311):
            white = sum(min(pixel(x, y)) > 125 and max(pixel(x, y)) - min(pixel(x, y)) < 45
                        for x in range(224, 408))
            boss = max(boss, white)
    impact_pixels = 0
    if hud:
        for y in range(70, 260, 2):
            for x in range(180, 480, 2):
                r, g, b = pixel(x, y)
                impact_pixels += (min(r, g, b) > 205 or (r > 190 and g > 145 and b < 160))
    return dict(hud=bool(hud), health=round(min(1., health), 3), enemy_bars=min(3, len(bars)),
                boss_bar=boss >= 42, reward=bool(reward), reward_mask=reward_mask, impact_pixels=impact_pixels)


def choose_combat(motion, energy, frames, duration, target, count):
    """Infer encounters from HUD-gated threats and stable reward transitions.

    A reward-panel transition after recent enemy evidence is an end cue, not a
    semantic claim about a win. Unresolved encounters are kept separate.
    """
    fps = 2
    total = min(len(frames), math.ceil(duration * fps))
    if not total:
        return [], dict(status='no_gameplay_hud', encounters=[], rejected=[])
    def stable(key, i, radius=1):
        window = frames[max(0, i - radius):min(total, i + radius + 1)]
        if key == 'reward' and 'reward_mask' in frames[i]:
            mask = frames[i]['reward_mask']
            matches = 0
            for f in window:
                other = f.get('reward_mask', 0)
                shared = (mask & other).bit_count() / max(1, min(mask.bit_count(), other.bit_count()))
                matches += bool(f.get(key)) and shared >= .55
            return bool(frames[i].get(key)) and matches >= min(2, len(window))
        return sum(bool(f.get(key)) for f in window) >= min(2, len(window))
    hud = [stable('hud', i) for i in range(total)]
    # A fading HUD after a fight is gameplay; a long no-HUD sequence is not.
    gameplay = [False] * total
    last_hud = -100
    for i in range(total):
        if hud[i]:
            last_hud = i
        gameplay[i] = hud[i] or (i - last_hud <= 12 and stable('reward', i))
    rewards = [stable('reward', i) and gameplay[i] for i in range(total)]
    threats = []
    for i in range(total):
        sec = min(len(motion) - 1, i // fps)
        history = sorted(f.get('impact_pixels', 0) for f in frames[max(0, i - 12):i])
        baseline = history[len(history) // 2] if history else 0
        deviation = sorted(abs(x - baseline) for x in history)
        mad = deviation[len(deviation) // 2] if deviation else 0
        flash = frames[i].get('impact_pixels', 0) > baseline + max(12, mad * 3)
        impact = energy[sec] >= .18 and flash
        earlier = frames[max(0, i - 2)]
        health = frames[i].get('health', 0)
        damage = earlier.get('hud') and health > .1 and earlier.get('health', health) - health >= .06
        threats.append(hud[i] and (frames[i].get('enemy_bars', 0) > 0 or frames[i].get('boss_bar', False) or impact or damage))
    # Remove one-frame color coincidences before they can start an encounter.
    threats = [sum(threats[max(0, i - 1):min(total, i + 2)]) >= 2 for i in range(total)]
    segments = []
    for i, active in enumerate(gameplay):
        if active:
            if segments and i - segments[-1][1] <= 4:
                segments[-1][1] = i + 1
            else:
                segments.append([i, i + 1])
    encounters, rejected = [], []
    for ga, gb in segments:
        cursor = ga
        armed = None
        last_threat = None
        last_reward = False
        for i in range(ga, gb):
            if threats[i]:
                if armed is None:
                    armed = i
                last_threat = i
            payoff = rewards[i] and not last_reward
            last_reward = rewards[i]
            boss_active = any(f.get('boss_bar') for f in frames[max(ga, i - 4):min(gb, i + 9)])
            # Require a real settling interval after the reward, not another hit
            # while the boss or enemy health bar is still visible.
            sec = i // fps
            before_audio = max(energy[max(0, sec - 8):sec + 1], default=0.)
            after_audio = energy[sec + 1:min(len(energy), sec + 5)]
            quieter = bool(after_audio) and sum(after_audio) / len(after_audio) <= max(.08, before_audio * .7)
            settled = i + 8 <= gb and quieter and not boss_active and sum(bool(f.get('enemy_bars')) for f in frames[i + 2:min(gb, i + 8)]) <= 1
            if payoff and settled and armed is not None and last_threat is not None and i - last_threat <= 24 and i - armed >= 4:
                # Find onset by walking back through local visual/audio movement,
                # bounded by the gameplay gate and the previous completed event.
                onset = armed
                low_run = 0
                for j in range(armed - 1, max(cursor - 1, armed - 24), -1):
                    sec = min(len(motion) - 1, j // fps)
                    moving = motion[sec] >= .08 and energy[sec] >= .12
                    low_run = 0 if moving else low_run + 1
                    if low_run >= 4:
                        break
                    onset = j
                start = max(ga / fps, onset / fps - 6)
                end = min(duration, i / fps + 4, gb / fps)
                if end - start >= 5:
                    encounters.append(dict(start=start, end=end, onset=onset / fps,
                        payoff=i / fps, threat_start=armed / fps, threat_end=last_threat / fps,
                        evidence='Gameplay HUD + enemy/impact cues + stable reward + settling'))
                cursor = i + 6
                armed = last_threat = None
        if armed is not None:
            rejected.append(dict(start=armed / fps, end=min(duration, gb / fps), reason='No confirmed reward/settling transition'))
    # Merge overlapping pieces of a multi-enemy exchange rather than replaying it.
    merged = []
    for e in encounters:
        if merged and e['start'] <= merged[-1]['end'] + 4:
            merged[-1]['end'] = max(merged[-1]['end'], e['end'])
            merged[-1]['payoff'] = e['payoff']
            merged[-1]['threat_end'] = e['threat_end']
        else:
            merged.append(e.copy())
    clips = []
    cap = min(180., max(target * 1.6, target + 12))
    for e in merged:
        if e['threat_start'] - e['start'] < 2:
            rejected.append(dict(**e, reason='Insufficient observed setup before combat'))
            continue
        if e['end'] - e['start'] > cap:
            rejected.append(dict(**e, reason='Encounter exceeds the selected duration budget'))
            continue  # Never shorten it into a falsely complete fight.
        a, b = int(e['start']), min(len(motion), math.ceil(e['end']))
        peak = max(range(a, b), key=lambda i: .58 * motion[i] + .42 * energy[i])
        score = round(65 + min(25, sum(threats[int(e['threat_start'] * fps):int(e['payoff'] * fps) + 1]) / 2))
        clips.append(dict(id=uuid.uuid4().hex[:12], title='Combat encounter', start=round(e['start'], 3),
            end=round(e['end'], 3), peak=max(e['start'], min(peak, e['end'] - .001)),
            activity=round((.58 * motion[peak] + .42 * energy[peak]) * 100), moment_score=score,
            label='Combat evidence', selected=True, needs_review=True, selection_version=VERSION,
            event_start=e['onset'], event_end=e['payoff'], buildup=round(e['onset'] - e['start'], 3),
            aftermath=round(e['end'] - e['payoff'], 3), length_limited=False, combat_evidence=e['evidence'],
            reason='Gameplay HUD and enemy/impact evidence precede a stable reward-panel transition and settling interval. Review the inferred outcome before publishing.'))
    clips.sort(key=lambda c: (-c['moment_score'], c['start']))
    clips = clips[:count]
    for i, c in enumerate(clips):
        c['title'] += f' {i + 1}'
    return clips, dict(status='combat_candidates' if clips else 'no_complete_encounters',
        hud_seconds=round(sum(hud) / fps, 1), encounters=merged, rejected=rejected)
