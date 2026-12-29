"""Local, deterministic activity episodes and context-aware clip boundaries.

Signals suggest where action rises and settles; they cannot establish a kill,
win, punchline, or spoken sentence. No model or external service is used here.
"""
import math
import uuid

VERSION = 'context-v1'


def percentile(values, fraction):
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    left = int(position)
    return ordered[left] + (ordered[math.ceil(position)] - ordered[left]) * (position - left)


def smooth(values):
    return [(values[max(0, i - 1)] + 2 * value + values[min(len(values) - 1, i + 1)]) / 4
            for i, value in enumerate(values)]


def thresholds(values):
    # A fight may occupy most of the recording: retain evidence from its quieter
    # opening/ending instead of treating the dominant action level as background.
    floor = min(percentile(values, .4), (percentile(values, .1) + percentile(values, .9)) / 2)
    spread = max(percentile(values, .9) - floor, (max(values) - floor) * .35)
    if spread < .025:
        return None  # Constant loudness/motion is not evidence of a distinct event.
    return floor, floor + spread * .22, floor + spread * .65


def episodes(active, seeds):
    groups = []
    for i, value in enumerate(active):
        if value:
            if groups and i - groups[-1][1] <= 2:
                groups[-1][1] = i + 1
            else:
                groups.append([i, i + 1])
    return [(a, b) for a, b in groups if any(seeds[a:b])]


def context_window(a, b, signal, duration, target):
    """Keep the episode whole when it fits; snap padding to nearby quiet valleys."""
    cap = min(duration, 180., max(target * 1.6, target + 12))
    limited = b - a > cap
    if limited:
        # A continuous sequence has no proven payoff inside the cap. Choose its
        # strongest sustained window, flag it, and never make several copies.
        width = max(1, int(cap))
        prefix = [0.]
        for value in signal:
            prefix.append(prefix[-1] + value)
        left = max(range(a, max(a + 1, b - width + 1)),
                   key=lambda x: prefix[min(len(signal), x + width)] - prefix[x])
        return float(left), min(duration, left + cap), True
    pre, post = min(10., max(3., target * .25)), min(8., max(3., target * .2))
    room = cap - (b - a)
    if pre + post > room:
        pre, post = room * .55, room * .45
    left, right = max(0., a - pre), min(duration, b + post)
    minimum = min(duration, max(6., target * .6))
    if right - left < minimum:
        extra = (minimum - (right - left)) / 2
        left, right = max(0., left - extra), min(duration, right + extra)
    # End/start cuts cost more when activity is high. The small distance penalty
    # keeps the search local instead of dragging in long stretches of dead time.
    starts = {left, 0. if left < 2 else left}
    ends = {right, duration if duration - right < 2 else right}
    starts.update(float(x) for x in range(max(0, math.floor(left) - 2), math.ceil(left) + 3))
    ends.update(float(x) for x in range(max(0, math.floor(right) - 2), min(math.ceil(duration), math.ceil(right) + 2) + 1))
    def edge(t):
        sample = signal[max(0, int(t) - 1):min(len(signal), int(t) + 1)]
        return sum(sample) / max(1, len(sample))
    choices = [(s, e) for s in starts for e in ends
               if 0 <= s <= max(0, a - min(2, a)) and min(duration, b + min(2, duration - b)) <= e <= duration
               and max(1, minimum - 2) <= e - s <= cap]
    if not choices:
        return left, right, False
    start, end = min(choices, key=lambda pair: (
        edge(pair[0]) + edge(pair[1]) + .025 * (abs(pair[0] - left) + abs(pair[1] - right)), pair))
    return start, end, False


def choose_candidates(motion, energy, duration, length, count):
    duration, target = float(duration), float(length)
    if not math.isfinite(duration) or not math.isfinite(target) or duration < 1 or target < 1:
        raise ValueError('Choose a valid recording and clip length.')
    target = min(target, duration, 180.)
    n = math.ceil(duration)
    def channel(values):
        return [max(0., min(1., float(values[i]))) if i < len(values) and math.isfinite(float(values[i])) else 0.
                for i in range(n)]
    motion, energy = channel(motion), channel(energy)
    mw, aw = (.58, .42) if any(motion) and any(energy) else (1., 1.)
    activity = [round(mw * m + aw * e, 4) for m, e in zip(motion, energy)]
    if count <= 0:
        return [], activity
    combined, audio, visual = smooth(activity), smooth(energy), smooth(motion)
    limits, alimits, mlimits = thresholds(combined), thresholds(audio), thresholds(visual)
    groups = []
    if limits:
        _, low, high = limits
        active = [v >= low or bool(alimits and audio[i] >= alimits[1]) for i, v in enumerate(combined)]
        seeds = [v >= high or bool(alimits and audio[i] >= alimits[2]) for i, v in enumerate(combined)]
        groups = episodes(active, seeds)
    # An audio response can follow a short quiet pause after visual action.
    # Join it only when it is audio-led, rather than another visual burst.
    joined = []
    for a, b in groups:
        reaction = bool(joined and alimits and mlimits and a - joined[-1][1] <= 5
            and max(audio[a:b]) >= alimits[2] and max(visual[a:b]) < mlimits[2]
            and max(visual[joined[-1][0]:joined[-1][1]]) >= mlimits[2])
        if reaction:
            joined[-1][1] = b
        else:
            joined.append([a, b])
    # Short source: retain the whole recording for manual review, including a
    # silent test upload. Do not invent multiple peaks to meet the requested count.
    if duration <= target:
        joined = [[0, n]]
    proposals = []
    for a, b in joined:
        b = min(b, n)
        if duration <= target:
            start, end, limited = 0., duration, False
        else:
            start, end, limited = context_window(a, b, combined, duration, target)
        # The thumbnail/peak belongs to the selected episode, not an unrelated
        # flash that happens to fall in its context padding.
        first, last = max(a, int(start)), min(b, n, math.ceil(end))
        peak = max(range(first, last), key=lambda i: activity[i])
        floor = limits[0] if limits else 0.
        excess = sum(max(0., v - floor) for v in combined[a:b])
        support = sum(activity[i] > (limits[2] if limits else 0.) or bool(alimits and energy[i] > alimits[2])
                      for i in range(a, b))
        score = (.45 * min(1., excess / (.25 * math.sqrt(max(1, b - a))))
            + .25 * sum(activity[a:b]) / (b - a) + .15 * activity[peak] + .15 * min(1., support / 5))
        isolated = support <= 1 and b - a <= 4
        if isolated:
            score *= .55
        buildup, aftermath = max(0., a - start), max(0., end - min(duration, b))
        at_edge = a == 0 or b >= duration
        review = limited or at_edge or isolated or not limits or min(buildup, aftermath) < 2
        if review:
            score *= .75
        if not limits:
            score = 0.
        reason = f'Groups nearby activity with {buildup:g}s of lead-in and {aftermath:g}s after it.'
        if limited:
            reason += ' Action continues beyond this window; review the cut or choose a longer target.'
        elif at_edge:
            reason += ' The source boundary limits context; review the start and finish.'
        elif isolated:
            reason += ' Brief isolated spike; review whether it is a useful moment.'
        elif min(buildup, aftermath) < 2:
            reason += ' Context is limited; review the cut.'
        else:
            reason += ' Cuts favor quieter points around the sequence.'
        if not limits:
            reason = 'Short recording kept whole for review; no distinct activity rise was established.'
        kind = 'Full recording for review' if not limits else 'Activity sequence' if support > 1 else 'Brief activity'
        proposals.append(dict(id=uuid.uuid4().hex[:12], title=kind, start=round(start, 3), end=round(end, 3),
            peak=max(start, min(float(peak), end - .001)), activity=round(activity[peak] * 100), moment_score=round(score * 100),
            label='Context score' if limits else 'Unranked review', selected=True, reason=reason, needs_review=review,
            selection_version=VERSION, event_start=a, event_end=round(min(duration, b), 3),
            buildup=round(buildup, 3), aftermath=round(aftermath, 3), length_limited=limited))
    selected = []
    for clip in sorted(proposals, key=lambda c: (-c['moment_score'], c['start'])):
        if any(max(0, min(clip['end'], c['end']) - max(clip['start'], c['start']))
               > .25 * min(clip['end'] - clip['start'], c['end'] - c['start']) for c in selected):
            continue
        clip['title'] += f' {len(selected) + 1}'
        selected.append(clip)
        if len(selected) >= count:
            break
    return selected, activity
