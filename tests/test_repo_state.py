"""Repository selection tests that do not require Ansible or a RHEL host."""
import importlib.util
from pathlib import Path
import unittest


spec = importlib.util.spec_from_file_location(
    'package_repo_state', Path(__file__).resolve().parents[1] / 'library/package_repo_state.py'
)
repo_state = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repo_state)


class RepositoryStateTests(unittest.TestCase):
    def test_wildcard_with_exception_and_repeat(self):
        source = '# keep this comment\n[external]\nbaseurl=https://external/\nenabled=1\n\n[nexus-baseos]\nbaseurl=https://internal/\nenabled=0\n'
        expected = source.replace('[external]\nbaseurl=https://external/\nenabled=1', '[external]\nbaseurl=https://external/\nenabled=0').replace('[nexus-baseos]\nbaseurl=https://internal/\nenabled=0', '[nexus-baseos]\nbaseurl=https://internal/\nenabled=1')
        actual = repo_state.render(source, ['*'], ['nexus-*'])
        self.assertEqual(actual, expected)
        self.assertEqual(repo_state.render(actual, ['*'], ['nexus-*']), actual)

    def test_disable_missing_enabled(self):
        source = '[external]\nname=External\n'
        self.assertEqual(repo_state.render(source, ['external'], []), source + 'enabled=0\n')

    def test_default_enabled_is_unchanged(self):
        source = '[nexus]\nname=Nexus\n'
        self.assertEqual(repo_state.render(source, [], ['nexus']), source)

    def test_independent_flags(self):
        source = '[external]\nenabled=1\n[nexus]\nenabled=0\n'
        self.assertEqual(repo_state.render(source, ['*'], []), source.replace('enabled=1', 'enabled=0'))
        self.assertEqual(repo_state.render(source, [], ['nexus']), source.replace('enabled=0', 'enabled=1'))

    def test_unmatched_and_empty_selections(self):
        source = '[repo]\nenabled=yes\n'
        for disabled, enabled in [([], []), (['missing'], ['absent'])]:
            self.assertEqual(repo_state.render(source, disabled, enabled), source)

    def test_crlf_and_missing_final_newline(self):
        source = '[external]\r\nname=External'
        self.assertEqual(repo_state.render(source, ['*'], []), source + '\r\nenabled=0\r\n')

    def test_no_rewrite_for_equivalent_boolean(self):
        source = '[repo]\nenabled=no\n'
        self.assertEqual(repo_state.render(source, ['*'], []), source)

    def test_dotted_id_and_multiple_sections(self):
        source = '[repo.1]\nenabled=1\n[repoX1]\nenabled=1\n'
        self.assertEqual(repo_state.render(source, ['repo.1'], []), source.replace('enabled=1', 'enabled=0', 1))

# Exercise the actual Ansible module transport, check mode, and atomic file update.
import json
import os
import shutil
import subprocess
import tempfile


@unittest.skipUnless(shutil.which('ansible-playbook'), 'ansible-playbook is required')
class RepositoryModuleTests(unittest.TestCase):
    def test_check_apply_and_repeat(self):
        role = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / 'internal.repo'
            source = '[external]\nenabled=1\n[nexus-baseos]\nenabled=0\n'
            repo.write_text(source)
            repo.chmod(0o640)
            play = [{
                'hosts': 'localhost', 'connection': 'local', 'gather_facts': False,
                'module_defaults': {'package_repo_state': {'reposdir': str(root)}},
                'vars': {
                    'ansible_facts': {'os_family': 'RedHat'},
                    'packages': [],
                    'package_repo_disabled': ['*'],
                    'package_repo_enabled': ['nexus-*'],
                    'package_repo_disabled_keep': True,
                    'package_repo_enabled_keep': True,
                },
                'roles': [{'role': str(role)}],
            }]
            playbook = root / 'play.json'
            playbook.write_text(json.dumps(play))
            env = dict(os.environ, ANSIBLE_LIBRARY=str(role / 'library'), ANSIBLE_NOCOLOR='1', ANSIBLE_NOCOWS='1')
            for check, changed in [(True, True), (False, True), (False, False)]:
                command = ['ansible-playbook', '-i', 'localhost,', str(playbook)]
                if check:
                    command.append('--check')
                result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertRegex(result.stdout, r'changed=%s\s' % int(changed))
                expected = source if check else '[external]\nenabled=0\n[nexus-baseos]\nenabled=1\n'
                self.assertEqual(repo.read_text(), expected)
                self.assertEqual(repo.stat().st_mode & 0o777, 0o640)


if __name__ == '__main__':
    unittest.main()
