"""Opt-in real-recording check; no video download, manual retiming or AI calls.

Run after analyzing your own linked project and before editing its suggestions:
python -B tests/verify_automatic_exports.py PROJECT_ID --out test-output/automatic
"""
import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from canvases import CANVASES
import wukong


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_id')
    parser.add_argument('--base', default='http://127.0.0.1:8787')
    parser.add_argument('--out', type=Path, default=Path('test-output/automatic'))
    parser.add_argument('--limit', type=int, default=2)
    parser.add_argument('--canvases', nargs='+', choices=tuple(CANVASES), default=['landscape', 'vertical_crop'])
    args = parser.parse_args()
    assert 1 <= args.limit <= 6
    def api(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        with urllib.request.urlopen(urllib.request.Request(args.base + path, data=data,
                headers={'Content-Type': 'application/json'}), timeout=30) as response:
            return json.load(response)
    def pcm(path, start):
        return array.array('f', server.run(['ffmpeg', '-v', 'error', '-ss', str(start), '-i', str(path),
            '-t', '2', '-vn', '-ac', '1', '-ar', '8000', '-f', 'f32le', 'pipe:1']))
    project_path = '/api/projects/' + args.project_id
    p = api(project_path)
    assert p['analysis_version'] == wukong.VERSION and p['analysis_profile'] == 'wukong'
    assert p['mode'] == 'activity', 'Disable optional AI review for this test.'
    assert p['source_kind'] == 'youtube' and p['media']['has_audio']
    clips = [c for c in p['clips'] if c.get('selection_version') == wukong.VERSION and not c.get('saved')][:args.limit]
    assert clips, 'Analyze a linked project first; use fresh, unedited automatic suggestions.'
    args.out.mkdir(parents=True, exist_ok=True)
    report = dict(profile=wukong.VERSION, project_id=p['id'], manual_timestamp_changes=0,
                  automatic_inputs=clips, results=[])
    (args.out / 'frozen-inputs.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    for index, clip in enumerate(clips, 1):
        for canvas in args.canvases:
            current = next(c for c in api(project_path)['clips'] if c['id'] == clip['id'])
            bounds = clip['start'], clip['end']
            assert (current['start'], current['end']) == bounds
            saved = api(project_path + '/clips/' + clip['id'], dict(start=bounds[0], end=bounds[1],
                format=canvas, expected_revision=current['revision']))
            jid = api(project_path + '/export', {'revision_id': saved['id']})['job_id']
            print(f'Exporting automatic candidate {index}: {canvas}, {bounds}', flush=True)
            done = None
            for _ in range(300):
                job = api('/api/jobs/' + jid)
                assert job['state'] not in ('error', 'interrupted', 'cancelled'), job
                if job['state'] == 'done':
                    done = job['result']
                    break
                time.sleep(1)
            assert done, 'Export deadline exceeded.'
            export = next(e for e in api(project_path)['exports'] if e['job_id'] == jid)
            assert (export['recipe']['start'], export['recipe']['end']) == bounds
            assert export['recipe']['selection_version'] == wukong.VERSION
            path = args.out / f'auto-{index}-{canvas}.mp4'
            with urllib.request.urlopen(args.base + done['url'], timeout=60) as response:
                assert response.headers.get_content_type() == 'video/mp4'
                expected_bytes = int(response.headers['Content-Length'])
                path.write_bytes(response.read())
            assert path.stat().st_size == expected_bytes
            folder = server.DATA / p['id']
            assert hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256((folder / done['filename']).read_bytes()).digest()
            duration = bounds[1] - bounds[0]
            media = server.verify_media(path, duration, True)
            correlations = []
            for offset in (.1, max(.1, duration / 2 - 1), max(.1, duration - 2.1)):
                a, b = pcm(folder / clip['source_file'], bounds[0] + offset), pcm(path, offset)
                n = min(len(a), len(b))
                assert n >= 15900
                source_energy, output_energy = sum(x * x for x in a[:n]), sum(y * y for y in b[:n])
                if min(source_energy, output_energy) < 1e-10:
                    assert max(source_energy, output_energy) < 1e-8, 'Only one audio window is silent.'
                    correlation = 1.  # Genuine source silence must remain silence.
                else:
                    correlation = sum(x * y for x, y in zip(a[:n], b[:n])) / math.sqrt(source_energy * output_energy)
                assert correlation > .95, 'Audio differs from the original source.'
                correlations.append(round(correlation, 5))
            report['results'].append(dict(candidate=index, canvas=canvas, bounds=bounds, media=media,
                source_audio_correlations=correlations, url=args.base + done['url'], file=str(path)))
            (args.out / 'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('PASS: unchanged automatic timestamps, complete MP4 downloads and matching source audio.', flush=True)
    print('Review the videos separately to judge combat context; this test does not establish game outcomes.')


if __name__ == '__main__':
    main()
