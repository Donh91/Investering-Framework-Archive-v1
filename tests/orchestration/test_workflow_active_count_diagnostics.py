"""Read-only census diagnostics; no provider calls or workflow dispatches."""
import contextlib
import datetime as dt
import io
import json
import unittest
from unittest.mock import patch

from scripts.orchestration import workflow_active_count_v1 as C


def row(i=1, status='queued', conclusion=None):
    return dict(id=i, status=status, conclusion=conclusion,
                created_at='2026-12-15T14:00:00Z')


def page(*rows, count=None):
    return dict(total_count=len(rows) if count is None else count,
                workflow_runs=list(rows))


class CensusDiagnostics(unittest.TestCase):
    def run_census(self, fixtures):
        calls = []

        def api(endpoint):
            calls.append(endpoint)
            stage = endpoint.split('status=', 1)[1].split('&', 1)[0] if 'status=' in endpoint else 'newest'
            value = fixtures.get(stage, page())
            if isinstance(value, Exception):
                raise value
            return value

        def count(workflow, now):
            return C.active_count_original(workflow, now, api)

        stdout, stderr = io.StringIO(), io.StringIO()
        original = C.active_count
        with patch.object(C, 'active_count_original', original, create=True), \
                patch.object(C, 'active_count', count), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = C.main(['--workflow', 'entry-signal-ledger.yml'])
        return rc, stdout.getvalue(), stderr.getvalue(), calls

    def assert_unread(self, fixtures, stage, reason):
        rc, out, err, calls = self.run_census(fixtures)
        self.assertEqual((rc, out), (2, ''))
        self.assertIn('WORKFLOW_ACTIVE_COUNT_UNREAD', err)
        self.assertIn('stage=' + stage, err)
        self.assertIn('reason=' + reason, err)
        self.assertNotIn('UNTRUSTED_PAYLOAD', err)
        self.assertTrue(all('/actions/workflows/' in c for c in calls))

    def test_bad_shape(self):
        self.assert_unread({'newest': []}, 'newest', 'WORKFLOW_RUNS_INVALID_SHAPE')

    def test_bad_row(self):
        self.assert_unread({'waiting': page({'id': 1})}, 'waiting', 'WORKFLOW_RUNS_INVALID_ITEM')

    def test_count_contradiction(self):
        self.assert_unread({'pending': page(count='UNTRUSTED_PAYLOAD')}, 'pending', 'WORKFLOW_RUNS_COUNT_CONTRADICTION')

    def test_duplicate(self):
        self.assert_unread({'queued': page(row(), row())}, 'queued', 'ACTIVE_PAGE_ID_CONTRADICTION')

    def test_wrong_filter(self):
        self.assert_unread({'queued': page(row(status='completed'))}, 'queued', 'ACTIVE_PAGE_FILTER_CONTRADICTION')

    def test_incomplete(self):
        self.assert_unread({'queued': page(*(row(i) for i in range(1,101)), count=101)}, 'queued', 'ACTIVE_CENSUS_INCOMPLETE')

    def test_invalid_json(self):
        self.assert_unread({'newest': json.JSONDecodeError('UNTRUSTED_PAYLOAD', '', 0)}, 'newest', 'INVALID_JSON')

    def test_unknown_value_error(self):
        self.assert_unread({'newest': ValueError('UNTRUSTED_PAYLOAD')}, 'newest', 'UNCLASSIFIED_VALUE_ERROR')

    def test_controls(self):
        for fixtures, expected in [({}, '0\n'), ({'newest': page(row()), 'queued': page(row())}, '1\n'),
                ({'action_required': page(row(status='completed', conclusion='action_required'))}, '0\n')]:
            with self.subTest(fixtures=fixtures):
                rc, out, err, calls = self.run_census(fixtures)
                self.assertEqual((rc, out, err, len(calls)), (0, expected, '', 7))

    def test_other_error_still_closed(self):
        rc, out, err, _ = self.run_census({'newest': RuntimeError('UNTRUSTED_PAYLOAD')})
        self.assertEqual((rc, out), (2, ''))
        self.assertIn('kind=RuntimeError', err)
        self.assertNotIn('UNTRUSTED_PAYLOAD', err)


if __name__ == '__main__':
    unittest.main()
