"""Unchanged candidates must not republish successful builds on every scan."""

import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'retry_component_build', ROOT / 'scripts/retry_component_build.py')
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)
SHA = 'a' * 40
REPO = 'sima-neat/model-compiler'


class RetryTests(unittest.TestCase):
    def run_record(self, **overrides):
        return dict(head_branch='daily-master', head_sha=SHA,
                    event='workflow_dispatch', status='completed',
                    conclusion='failure', **overrides)

    def run_retry(self, pages, *, branch='daily-master', dry_run=False, next_sha=SHA):
        calls = []

        def gh(*args):
            calls.append(args)
            if args[0] == 'workflow':
                return ''
            if '/git/ref/' in args[-1]:
                sha = next_sha if len(calls) > 1 else SHA
                return json.dumps({'object': {'sha': sha}})
            return json.dumps(pages)

        with patch.object(M, 'gh', side_effect=gh):
            message = M.retry(REPO, branch, dry_run=dry_run)
        return message, calls

    def pages(self, *runs):
        return [{'total_count': len(runs), 'workflow_runs': list(runs)}]

    def test_success_on_later_page_prevents_repeat_even_after_a_newer_failure(self):
        failed = self.run_record()
        success = {**failed, 'conclusion': 'success'}
        pages = [{'total_count': 2, 'workflow_runs': [failed]},
                 {'total_count': 2, 'workflow_runs': [success]}]
        message, calls = self.run_retry(pages)
        self.assertIn('successful Build; skipping', message)
        self.assertFalse(any(c[0] == 'workflow' for c in calls))
        query = calls[1]
        self.assertIn('--paginate', query)
        self.assertIn('--slurp', query)
        self.assertIn(f'head_sha={SHA}', query)
        self.assertIn('branch=daily-master', query)
        self.assertIn(f'repos/{REPO}/actions/workflows/build.yml/runs', query)

    def test_active_build_does_not_get_a_duplicate_dispatch(self):
        for status in ('queued', 'in_progress', 'waiting', 'pending', 'requested'):
            with self.subTest(status=status):
                run = {**self.run_record(), 'status': status, 'conclusion': None}
                message, calls = self.run_retry(self.pages(run))
                self.assertIn('active Build; skipping', message)
                self.assertEqual(len(calls), 2)

    def test_missing_or_unsuccessful_build_is_retried(self):
        for conclusion in (None, 'failure', 'cancelled', 'timed_out', 'skipped'):
            runs = [] if conclusion is None else [
                {**self.run_record(), 'conclusion': conclusion}]
            with self.subTest(conclusion=conclusion):
                message, calls = self.run_retry(self.pages(*runs))
                self.assertIn('Requested Build', message)
                self.assertEqual(calls[-1], (
                    'workflow', 'run', 'build.yml', '--repo', REPO,
                    '--ref', 'daily-master'))

    def test_success_for_other_commit_branch_or_event_does_not_suppress_retry(self):
        success = {**self.run_record(), 'conclusion': 'success'}
        for difference in ({'head_sha': 'b' * 40}, {'head_branch': 'daily'},
                           {'event': 'pull_request'}):
            with self.subTest(difference=difference):
                message, _ = self.run_retry(self.pages({**success, **difference}))
                self.assertIn('Requested Build', message)

    def test_push_success_also_prevents_repeat(self):
        success = {**self.run_record(), 'event': 'push', 'conclusion': 'success'}
        message, _ = self.run_retry(self.pages(success))
        self.assertIn('successful Build; skipping', message)

    def test_daily_is_scoped_independently(self):
        run = {**self.run_record(), 'head_branch': 'daily', 'conclusion': 'success'}
        message, calls = self.run_retry(self.pages(run), branch='daily')
        self.assertIn('daily at', message)
        self.assertIn('branch=daily', calls[1])
        self.assertEqual(len(calls), 2)

    def test_branch_advance_prevents_dispatch_of_a_different_candidate(self):
        message, calls = self.run_retry(self.pages(), next_sha='b' * 40)
        self.assertIn('advanced', message)
        self.assertEqual(len(calls), 3)

    def test_dry_run_never_dispatches(self):
        message, calls = self.run_retry(self.pages(), dry_run=True)
        self.assertIn('Would retry', message)
        self.assertFalse(any(c[0] == 'workflow' for c in calls))

    def test_incomplete_history_fails_without_dispatch(self):
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.run_retry([{'total_count': 2, 'workflow_runs': [self.run_record()]}])

    def test_history_api_error_fails_without_dispatch(self):
        with patch.object(M, 'gh', side_effect=[
            json.dumps({'object': {'sha': SHA}}),
            subprocess.CalledProcessError(1, ['gh', 'api']),
        ]) as gh:
            with self.assertRaises(subprocess.CalledProcessError):
                M.retry(REPO, 'daily-master')
            self.assertEqual(gh.call_count, 2)

    def test_non_generated_branch_is_rejected_before_api_calls(self):
        with patch.object(M, 'gh') as gh:
            with self.assertRaises(ValueError):
                M.retry(REPO, 'develop')
            gh.assert_not_called()


if __name__ == '__main__':
    unittest.main()
