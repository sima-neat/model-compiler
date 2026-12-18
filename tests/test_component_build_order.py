import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('component_build_order', ROOT / 'scripts/update_component_versions.py')
M = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = M
SPEC.loader.exec_module(M)

PREFIX = '2.1.0.dev0+develop.'
MAIN = 'sima-ai :: mppe :: develop'


def wheel(build, started, *, job=MAIN, publisher='ci@example.invalid', platform='linux_aarch64', python='cp312-cp312'):
    properties = [{'key': 'pypi.name', 'value': 'sima-mppe'}]
    if job:
        properties += [{'key': 'build.name', 'value': job},
                       {'key': 'build.timestamp', 'value': str(started)}]
    return {'name': f'sima_mppe-{PREFIX}{build}-{python}-{platform}.whl',
            'created': f'2026-12-{started:02d}T00:00:00.000-08:00',
            'created_by': publisher, 'properties': properties}


class BuildOrderTests(unittest.TestCase):
    def source(self, build):
        return {
            'dependency_overrides': {'sima-mppe': f'{PREFIX}{build}'},
            'component-updates': {'python-packages': {'sima-mppe': {
                'version-prefix': PREFIX,
                'upstream': {'jenkins-job': ['sima-ai', 'mppe'], 'bitbucket-repository': 'sima-ai/mppe'},
            }}},
        }

    def resolve(self, pin, wheels):
        """Run scan and merge; return (updated build or None, summary)."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'source.json'
            source.write_text(json.dumps(self.source(pin)))
            with patch.object(M, 'curl_text', return_value=json.dumps({'results': wheels})), \
                    patch.object(M, 'wheel_is_available', return_value=True):
                M.scan(source, target_arch='aarch64', output=root / 'scan.json',
                       index_url='https://example.invalid/simple',
                       artifactory_url='https://example.invalid', max_candidates=0, newest_only=True)
            changed = M.merge(source, [root / 'scan.json'], output=root / 'out.json', summary=root / 'summary.md')
            version = json.loads((root / 'out.json').read_text())['dependency_overrides']['sima-mppe']
            if changed:
                M.summarize(source, root / 'out.json', root / 'pr.md')
            return (int(version.rsplit('.', 1)[1]) if changed else None), (root / 'summary.md').read_text()

    def test_ordinary_increment(self):
        self.assertEqual(self.resolve(96, [wheel(96, 1), wheel(97, 2), wheel(98, 3)])[0], 98)

    def test_counter_reset_advances_to_lower_number(self):
        self.assertEqual(self.resolve(96, [wheel(95, 1), wheel(96, 2), wheel(1, 3), wheel(2, 4)])[0], 2)

    def test_counter_reset_with_deleted_pin(self):
        build, summary = self.resolve(96, [wheel(1, 3), wheel(2, 4)])
        self.assertEqual(build, 2)
        self.assertIn(f'`{PREFIX}96` → `{PREFIX}2`', summary)

    def test_replacing_deleted_pin_with_older_build_is_reported(self):
        build, summary = self.resolve(96, [wheel(94, 1), wheel(95, 2)])
        self.assertEqual(build, 95)
        self.assertIn('Replaced unavailable pins', summary)
        self.assertIn('may be older', summary)

    def test_ordinary_update_reports_no_replacement(self):
        self.assertNotIn('Replaced unavailable pins', self.resolve(96, [wheel(96, 1), wheel(97, 2)])[1])

    def test_older_builds_are_not_updates(self):
        self.assertIsNone(self.resolve(2, [wheel(95, 1), wheel(96, 2), wheel(2, 4)])[0])

    def test_pin_from_parallel_job_does_not_block_main_job(self):
        wheels = [wheel(1474, 1, job='sima-ai_other :: mppe :: develop'), wheel(1227, 2), wheel(1258, 3)]
        self.assertEqual(self.resolve(1474, wheels)[0], 1258)

    def test_parallel_jobs_and_sandbox_are_never_selected(self):
        build, summary = self.resolve(96, [
            wheel(7, 9, job='sima-ai_nightly :: mppe :: develop'),
            wheel(1, 8, publisher='ci-sandbox@example.invalid'),
        ])
        self.assertIsNone(build)
        self.assertIn('Unavailable pins', summary)
        self.assertIn(f'{PREFIX}96', summary)

    def test_untrusted_pin_does_not_hold_back_earlier_trusted_build(self):
        for untrusted in ({'job': 'sima-ai_other :: mppe :: develop'}, {'publisher': 'ci-sandbox@example.invalid'}):
            with self.subTest(untrusted=untrusted):
                self.assertEqual(self.resolve(96, [wheel(96, 9, **untrusted), wheel(97, 8)])[0], 97)

    def test_trusted_wheel_for_other_python_does_not_vouch_for_version(self):
        sandbox = wheel(97, 2, publisher='ci-sandbox@example.invalid')
        wheels = [wheel(96, 1), wheel(97, 2, python='cp311-cp311'), sandbox]
        self.assertIsNone(self.resolve(96, wheels)[0])

    def test_mixed_publishers_for_one_version_are_rejected(self):
        generic = wheel(97, 2, python='py3-none', platform='any', publisher='ci-sandbox@example.invalid')
        for wheels in ([wheel(97, 2), generic], [generic, wheel(97, 2)]):
            self.assertIsNone(self.resolve(96, [wheel(96, 1), *wheels])[0])

    def test_untrusted_wheel_for_other_python_is_irrelevant(self):
        other = wheel(97, 2, python='cp311-cp311', publisher='ci-sandbox@example.invalid')
        self.assertEqual(self.resolve(96, [wheel(96, 1), wheel(97, 2), other])[0], 97)

    def test_wrong_architecture_is_ignored(self):
        self.assertIsNone(self.resolve(96, [wheel(96, 1), wheel(97, 2, platform='linux_x86_64')])[0])

    def test_job_without_build_metadata_uses_upload_time(self):
        self.assertEqual(self.resolve(128, [wheel(128, 1, job=None), wheel(3, 2, job=None)])[0], 3)

    def test_current_pin_reports_nothing_unavailable(self):
        build, summary = self.resolve(96, [wheel(96, 1)])
        self.assertIsNone(build)
        self.assertNotIn('Unavailable pins', summary)

    def test_invalid_search_result_fails_the_scan(self):
        component = M.collect_components(self.source(96), 'aarch64')[0]
        for body in ('<html>', '{"errors": []}'):
            with self.subTest(body=body), patch.object(M, 'curl_text', return_value=body), \
                    self.assertRaisesRegex(M.UpdateError, 'invalid search result'):
                M.published_python_builds(component, target_arch='aarch64', python_version='312',
                                          artifactory_url='https://example.invalid', repository='r')


if __name__ == '__main__':
    unittest.main()
