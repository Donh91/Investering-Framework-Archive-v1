"""Synthetic R4 entrypoint controls; real Git snapshots, no external API."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch, Mock

from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import custody_readers_v1 as readers
from tests.oracle.test_custody_readers_v1 import history  # the PR's hermetic fast-import builder


class NativeCliCustodyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'checkout'
        self.home = Path(tmp.name).resolve() / 'home'
        self.root.mkdir()
        self.home.mkdir()
        # Mark 1 is the event commit on main; mark 2 is a later commit, used only by the drift tests.
        self.git('init', '-q', '-b', 'main', str(self.root))
        marks = Path(tmp.name).resolve() / 'marks'
        self.git('fast-import', '--quiet', '--done', '--export-marks=' + str(marks),
                 stdin=history([('refs/heads/main', None, {'README.md': b'event\n'}),
                                ('refs/heads/later', 1, {'README.md': b'later\n'})]))
        ids = dict(line.split() for line in marks.read_text().splitlines())
        self.sha, self.later = ids[':1'], ids[':2']
        self.git('update-ref', 'refs/remotes/origin/main', 'refs/heads/main')
        self.git('reset', '-q', '--hard', 'refs/heads/main')
        self.env = {'CN_ORACLE_RECEIPT_FOLLOWUP': '1', 'GITHUB_ACTIONS': 'true',
                    'GITHUB_REPOSITORY': scm.CN_RECEIPT_REPO,
                    'GITHUB_WORKFLOW': 'Official Compass Outcomes',
                    'GITHUB_WORKFLOW_REF': scm.CN_RECEIPT_REPO + '/.github/workflows/compass-outcomes.yml@refs/heads/main',
                    'GITHUB_REF': 'refs/heads/main', 'GITHUB_JOB': 'mature',
                    'GITHUB_EVENT_NAME': 'schedule', 'GITHUB_RUN_ATTEMPT': '1',
                    'GITHUB_RUN_ID': '123', 'GITHUB_SHA': self.sha,
                    'GITHUB_WORKSPACE': str(self.root), 'PATH': os.environ['PATH']}
        p = self.root / scm.ROOT / 'anchors' / 'SC-synthetic.json'
        p.parent.mkdir(parents=True)
        p.write_text('{}')
        self.reader = SimpleNamespace(api=object(), summary=lambda: 'ORACLE_CUSTODY_COUNTS synthetic')

    def git(self, *args, stdin=None):
        # Hermetic: no system or user configuration reaches the temporary repository.
        env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(self.home),
               'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull, 'LC_ALL': 'C'}
        proc = subprocess.run(['git', *args], cwd=self.root, env=env, input=stdin, capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors='replace'))
        return proc.stdout.decode().strip()

    def invoke(self, *, change=None, imported=False, supplied=None, factory=None, explicit=False, now_text='2026-12-17T00:00:00Z'):
        env = {**self.env, **(change or {})}
        out, err = io.StringIO(), io.StringIO()
        args = ['strategic_compass_outcomes.py', '--repo-root', str(self.root), '--now-utc', now_text]
        if explicit:
            args += ['--followup-freeze', '2026-W51:' + '0'*64]
        f = Mock(return_value=self.reader) if factory is None else factory
        with patch.dict(os.environ, env, clear=True), patch.object(sys, 'argv', args), \
             patch.object(readers, 'consumer_custody', f), \
             patch.object(scm, 'mature', return_value={'legacy': True}) as mature, \
             patch.object(scm, '_receipt_documents', return_value=['synthetic']) as census, \
             patch.object(scm, 'receipt_followup', return_value=[{'target_key': 'test'}]) as followup, \
             patch.object(scm, 'run_exact_targets', return_value=[{'target_key': 'diagnostic'}]) as diag, \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if imported:
                scm.main(authenticated_custody=supplied)
            else:
                scm.main(native_cli=True)
        self.assertEqual(mature.call_count, sum(map(len, scm.CHECKPOINTS.values())))
        return f, census, followup, diag, out.getvalue(), err.getvalue()

    def test_native_receives_exact_factory(self):
        f,c,h,_,out,err = self.invoke()
        f.assert_called_once_with(self.root,event_sha=self.sha,max_reads=60)
        c.assert_called_once(); self.assertIs(h.call_args.kwargs['authenticated_custody'],self.reader)
        self.assertEqual(h.call_args.kwargs['rotation_slot'], int(datetime(2026,12,17,tzinfo=timezone.utc).timestamp()) // 3600)
        self.assertIn('ORACLE_CUSTODY_COUNTS',err); self.assertIn('exact_targets_v2',json.loads(out))

    def test_default_off_identical_and_no_factory(self):
        native=self.invoke(change={'CN_ORACLE_RECEIPT_FOLLOWUP':'0'})
        old=self.invoke(change={'CN_ORACLE_RECEIPT_FOLLOWUP':'0'}, imported=True)
        for r in (native,old):
            for call in r[:4]:call.assert_not_called()
        self.assertEqual(native[4:],old[4:]);self.assertEqual(native[5],'')

    def test_imported_explicit_dependency_unchanged(self):
        f,c,h,_,_,err=self.invoke(imported=True,supplied=self.reader)
        f.assert_not_called();c.assert_called_once();self.assertIs(h.call_args.kwargs['authenticated_custody'],self.reader);self.assertEqual(err,'')
        self.assertNotIn('rotation_slot', h.call_args.kwargs)

    def test_wrong_context_each_field(self):
        for field,bad in {'GITHUB_ACTIONS':'false','GITHUB_REPOSITORY':'other/repo','GITHUB_WORKFLOW':'other',
                          'GITHUB_WORKFLOW_REF':'other','GITHUB_REF':'refs/heads/topic','GITHUB_JOB':'test',
                          'GITHUB_EVENT_NAME':'pull_request','GITHUB_RUN_ATTEMPT':'2','GITHUB_RUN_ID':'0',
                          'GITHUB_SHA':'main','GITHUB_WORKSPACE':'/not-the-repo'}.items():
            with self.subTest(field=field):
                f,c,h,_,out,err=self.invoke(change={field:bad})
                for call in (f,c,h):call.assert_not_called()
                self.assertIn('ORACLE_CUSTODY_NATIVE_CONTEXT_REFUSED',err);self.assertNotIn('exact_targets_v2',json.loads(out))

    def test_workflow_dispatch(self):
        f,c,h,*_=self.invoke(change={'GITHUB_EVENT_NAME':'workflow_dispatch'});f.assert_called_once();c.assert_called_once();h.assert_called_once()

    def test_snapshot_refusal_no_census(self):
        f,c,h,_,_,err=self.invoke(factory=Mock(return_value=SimpleNamespace(api=None, summary=lambda: 'ORACLE_CUSTODY_COUNTS refused')))
        f.assert_called_once();c.assert_not_called();h.assert_not_called();self.assertIn('ORACLE_CUSTODY_SNAPSHOT_REFUSED',err)

    def test_factory_error_no_leak_and_diagnostic_unchanged(self):
        f,c,h,d,out,err=self.invoke(factory=Mock(side_effect=RuntimeError('sensitive payload')),explicit=True)
        c.assert_not_called();h.assert_not_called();d.assert_called_once()
        self.assertNotIn('sensitive payload',err);self.assertIn('ORACLE_CUSTODY_NATIVE_UNAVAILABLE:RuntimeError',err)
        self.assertEqual(json.loads(out)['exact_targets_v2'],[{'target_key':'diagnostic'}])

    def test_real_snapshot_event_drift(self):
        # ref: main can move after the event. Do not weaken the original check.
        self.git('update-ref','refs/heads/main',self.later)
        self.git('update-ref','refs/remotes/origin/main',self.later)
        self.git('reset','-q','--hard','refs/heads/main')
        real=readers.consumer_custody
        f,c,h,_,_,err=self.invoke(factory=Mock(wraps=real))
        f.assert_called_once();c.assert_not_called();h.assert_not_called();self.assertIn('ORACLE_CUSTODY_SNAPSHOT_REFUSED',err)

    def test_real_snapshot_tracking_drift(self):
        self.git('update-ref','refs/heads/main',self.later)
        self.git('reset','-q','--hard','refs/heads/main')
        real=readers.consumer_custody
        f,c,h,_,_,err=self.invoke(factory=Mock(wraps=real))
        f.assert_called_once();c.assert_not_called();h.assert_not_called();self.assertIn('ORACLE_CUSTODY_SNAPSHOT_REFUSED',err)

    def test_real_snapshot_same_pin_no_http(self):
        # Construction of the original reader itself performs Git reads only.
        real=readers.consumer_custody
        f,c,h,_,_,err=self.invoke(factory=Mock(wraps=real))
        f.assert_called_once();c.assert_called_once();h.assert_called_once();self.assertIn('ORACLE_CUSTODY_COUNTS',err)

    def test_actual_script_entrypoint_rejects_wrong_job_and_preserves_legacy(self):
        empty = self.root / 'empty'
        empty.mkdir()
        child = '''import runpy, socket, sys
def tripwire(*args, **kwargs):
    raise RuntimeError('OFFLINE_TRIPWIRE')
socket.socket.connect = tripwire
socket.socket.connect_ex = tripwire
socket.create_connection = tripwire
socket.getaddrinfo = tripwire
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
'''
        for flag, expected in [('0', ''), ('1', 'ORACLE_CUSTODY_NATIVE_CONTEXT_REFUSED\n')]:
            env = {**self.env, 'CN_ORACLE_RECEIPT_FOLLOWUP':flag, 'GITHUB_JOB':'test',
                   'GITHUB_WORKSPACE':str(empty)}
            proc = subprocess.run([sys.executable, '-c', child, scm.__file__, '--repo-root',str(empty),
                                   '--now-utc','2026-12-17T00:00:00Z'], env=env,
                                   capture_output=True,text=True,timeout=30)
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertEqual(proc.stderr,expected)
            self.assertEqual(json.loads(proc.stdout),{'contract':'STRATEGIC_COMPASS_MATURITY_RUN_v1',
                             'generated_at_utc':'2026-12-17T00:00:00Z','results':[]})

    def test_future_native_cutoff_refused_without_census(self):
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        f,c,h,_,out,err = self.invoke(now_text=future)
        for call in (f,c,h):call.assert_not_called()
        self.assertIn('ORACLE_CUSTODY_NATIVE_CLOCK_REFUSED',err)
        self.assertNotIn('exact_targets_v2',json.loads(out))

    def test_default_off_script_imports_no_oracle_module(self):
        # Switch unset or not exactly "1": the native entrypoint loads nothing from scripts/oracle.
        child = '''import json, runpy, sys
sys.argv = sys.argv[1:]
try:
    runpy.run_path(sys.argv[0], run_name='__main__')
finally:
    print(json.dumps(sorted(m for m in sys.modules if m.startswith('scripts.oracle'))))
'''
        for flag in (None, '0', 'true'):
            with self.subTest(flag=flag):
                env = {k: v for k, v in self.env.items() if k != 'CN_ORACLE_RECEIPT_FOLLOWUP'}
                if flag is not None:
                    env['CN_ORACLE_RECEIPT_FOLLOWUP'] = flag
                proc = subprocess.run([sys.executable, '-c', child, scm.__file__, '--repo-root', str(self.root),
                                       '--now-utc', '2026-12-17T00:00:00Z'], env=env,
                                      capture_output=True, text=True, timeout=60)
                self.assertEqual((proc.returncode, proc.stderr), (0, ''))
                self.assertEqual(json.loads(proc.stdout.splitlines()[-1]), [])

    def test_unknown_flag_is_off(self):
        f,c,h,_,_,err=self.invoke(change={'CN_ORACLE_RECEIPT_FOLLOWUP':'true'})
        for call in (f,c,h):call.assert_not_called()
        self.assertEqual(err,'')


if __name__ == '__main__':
    unittest.main()
