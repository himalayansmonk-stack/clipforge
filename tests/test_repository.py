"""Persistence contracts: migration, immutable snapshots, fencing and restart recovery."""
import json
from pathlib import Path
import tempfile
import unittest
import uuid
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from repository import Repository, Conflict
from jobs import Scheduler


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = Repository(self.root)
        self.repo.initialize()
        self.pid = uuid.uuid4().hex
        self.repo.save_project(dict(id=self.pid, created=1, title='Test', clips=[], media=None))
        self.publish()

    def tearDown(self):
        self.temp.cleanup()

    def publish(self, preserve=False):
        name = 'source-' + uuid.uuid4().hex + '.mp4'
        (self.root / self.pid / name).write_bytes(b'fixture')
        self.repo.adopt_source(self.pid, name, dict(duration=20, has_audio=True), 'test', preserve_edits=preserve)
        p = self.repo.get_project(self.pid, enriched=False)
        p['clips'] = [dict(id='a' * 12, start=0, end=15, title='A', source_revision=p['source_revision'])]
        self.repo.save_project(p)
        return p

    def save(self, revision=0, start=1, end=5):
        return self.repo.save_edit(self.pid, 'a' * 12, dict(start=start, end=end, format='square', expected_revision=revision))

    def test_edits_survive_reopen_and_reanalysis(self):
        saved = self.save()
        p = self.repo.get_project(self.pid, enriched=False)
        p['clips'] = []
        self.repo.save_project(p)
        reopened = Repository(self.root).get_project(self.pid)
        self.assertEqual(reopened['clips'][0]['revision_id'], saved['id'])
        self.assertEqual(reopened['clips'][0]['format'], 'square')
        self.assertEqual(reopened['clips'][0]['start'], 1)

    def test_phone_crop_format_survives_saved_revision_and_export_recipe(self):
        saved = self.repo.save_edit(self.pid, 'a' * 12,
            dict(start=1, end=5, format='vertical_crop', expected_revision=0))
        recipe = self.repo.export_recipe(self.pid, {'revision_id': saved['id']})
        self.assertEqual(recipe['format'], 'vertical_crop')
        self.assertEqual((recipe['start'], recipe['end']), (1, 5))

    def test_concurrent_edits_rejected_and_repeat_save_idempotent(self):
        first = self.save()
        self.assertEqual(self.save(revision=1)['id'], first['id'])
        with self.assertRaises(Conflict):
            self.save(revision=0, start=2)

    def test_export_snapshot_keeps_previous_revision_and_source(self):
        saved = self.save()
        recipe = self.repo.export_recipe(self.pid, {'revision_id': saved['id']})
        job = self.repo.enqueue('export_clip', {'args': [self.pid, recipe]}, self.pid, recipe=recipe)
        self.save(revision=1, start=2)
        self.publish()
        record = self.repo.export_for_job(job['id'])
        self.assertEqual(record['recipe']['start'], 1)
        self.assertEqual(record['revision_id'], saved['id'])
        self.assertNotEqual(record['source_id'], self.repo.get_project(self.pid)['source_revision'])
        self.assertTrue((self.root / self.pid / record['recipe']['source_file']).is_file())

    def test_audio_upgrade_preserves_edits_as_new_revision(self):
        saved = self.save()
        old = self.repo.get_project(self.pid)['clips'][0]['source_revision']
        self.publish(preserve=True)
        edited = self.repo.get_project(self.pid)['clips'][0]
        self.assertEqual(edited['revision'], 2)
        self.assertEqual(edited['start'], 1)
        self.assertNotEqual(edited['source_revision'], old)
        self.assertEqual(self.repo.export_recipe(self.pid, {'revision_id': saved['id']})['source_revision'], old)

    def test_restart_marks_attempt_interrupted_and_keeps_checkpoint(self):
        job = self.repo.enqueue('analyze', {'args': []}, self.pid)
        jid, token = self.repo.claim()
        self.repo.update_job(jid, token, checkpoint={'prepared': True})
        scheduler = Scheduler(self.repo, lambda *args: None, inline=True)
        scheduler.shutdown()
        recovered = self.repo.get_job(jid)
        self.assertEqual(recovered['state'], 'interrupted')
        self.assertTrue(recovered['checkpoint']['prepared'])
        self.repo.retry(jid)
        jid2, token2 = self.repo.claim()
        self.assertNotEqual(token, token2)
        self.assertEqual(self.repo.get_job(jid)['attempt'], 2)
        with self.assertRaises(Conflict):
            self.repo.save_project(self.repo.get_project(self.pid), job=(jid, token))

    def test_cancel_and_duplicate_project_submission(self):
        j = self.repo.enqueue('analyze', {}, self.pid)
        with self.assertRaises(Conflict):
            self.repo.enqueue('analyze', {}, self.pid)
        self.assertEqual(self.repo.cancel(j['id'])['state'], 'cancelled')
        self.repo.retry(j['id'])
        jid, token = self.repo.claim()
        self.repo.cancel(jid)
        with self.assertRaises(Conflict):
            self.repo.update_job(jid, token, progress=90)
        self.repo.finish_job(jid, 'done', 'Ready', token=token)
        self.assertEqual(self.repo.get_job(jid)['state'], 'cancelled')

    def test_legacy_migration_does_not_modify_original_files(self):
        pid = uuid.uuid4().hex
        folder = self.root / pid
        folder.mkdir()
        document = dict(id=pid, title='Old', created=1, clips=[], media={'duration': 20, 'has_audio': False})
        manifest = json.dumps(document).encode()
        (folder / 'project.json').write_bytes(manifest)
        (folder / 'source.mp4').write_bytes(b'legacy-source')
        (folder / 'clip-123456abcdef.mp4').write_bytes(b'legacy-export')
        self.repo.initialize()
        self.repo.initialize()
        p = self.repo.get_project(pid)
        self.assertEqual((folder / 'project.json').read_bytes(), manifest)
        self.assertEqual((folder / 'source.mp4').read_bytes(), b'legacy-source')
        self.assertEqual(len(p['exports']), 1)
        self.assertEqual(p['exports'][0]['state'], 'legacy')
        self.assertEqual(p['exports'][0]['recipe'], {})

    def test_history_does_not_recursively_embed_project_results(self):
        j = self.repo.enqueue('analyze', {}, self.pid)
        jid, token = self.repo.claim()
        self.repo.finish_job(jid, 'done', 'Ready', result=self.repo.get_project(self.pid), token=token)
        self.assertNotIn('result', self.repo.get_project(self.pid)['jobs'][0])

    def test_migration_resumes_after_project_insert_before_source_adoption(self):
        pid = uuid.uuid4().hex
        p = dict(id=pid, title='Interrupted migration', created=1, clips=[], media={'duration':20, 'has_audio':False})
        self.repo.save_project(p)
        folder = self.root / pid
        (folder / 'project.json').write_text(json.dumps(p))
        (folder / 'source.mp4').write_bytes(b'original')
        self.repo.initialize()
        self.assertTrue(self.repo.get_project(pid)['source_revision'])
        self.assertEqual((folder / 'source.mp4').read_bytes(), b'original')

    def test_queued_job_resumes_after_scheduler_restart(self):
        import time
        j = self.repo.enqueue('analyze', {}, self.pid)
        def finish(jid, token):
            self.repo.finish_job(jid, 'done', 'Ready', token=token)
        scheduler = Scheduler(self.repo, finish, inline=True)
        try:
            deadline = time.monotonic() + 3
            while self.repo.get_job(j['id'])['state'] != 'done' and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertEqual(self.repo.get_job(j['id'])['state'], 'done')
        finally:
            scheduler.shutdown()


if __name__ == '__main__':
    unittest.main()
