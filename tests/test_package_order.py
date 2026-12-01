"""Run actual role ordering with package operations replaced by observation."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml


ROLE = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('ansible-playbook'), 'ansible-playbook is required')
class PackageOrderTests(unittest.TestCase):
    def test_package_order(self):
        cases = [
            ({'packages': ['curl', {'name': 'a', 'source': 'url'}, {'name': 'local', 'source': 'local'}, {'name': 'b', 'source': 'url'}, 'git']}, ['a', 'b', 'curl', 'local', 'git']),
            ({'packages_defaults': ['base', {'name': 'base-url', 'source': 'url'}, 'override'], 'packages_merge_defaults': True, 'packages': [{'name': 'override', 'source': 'url'}, 'extra']}, ['base-url', 'override', 'base', 'extra']),
            ({'package_source': 'url', 'packages': [{'name': 'repo', 'source': 'repo'}, 'inherited', {'name': 'inherited-object'}, {'name': 'remove', 'state': 'absent'}]}, ['inherited', 'inherited-object', 'repo', 'remove']),
            ({'packages': [{'name': 'remove', 'source': 'url', 'state': 'absent'}, 'repo', {'name': 'install', 'source': 'url'}]}, ['install', 'remove', 'repo']),
            ({'packages': None, 'package_name': 'single', 'package_source': 'url'}, ['single']),
            ({'packages': []}, [], []),
            ({'packages': ['a', 'b', {'name': 'c', 'state': 'latest'}, {'name': 'd', 'state': 'latest'}, {'name': 'local', 'source': 'local'}, 'e', 'f', {'name': 'old', 'state': 'absent'}, 'g', 'g']},
             ['a', 'b', 'c', 'd', 'local', 'e', 'f', 'old', 'g', 'g'],
             [(['a', 'b'], 'present'), (['c', 'd'], 'latest'), (['e', 'f'], 'present'), (['g'], 'present'), (['g'], 'present')]),
            ({'packages': ['a', {'name': 'b', 'version': '2.el9'}, 'c'], 'package_version': '1.el9', 'package_repo_disabled': ['*'], 'package_repo_enabled': ['nexus']},
             ['a-1.el9', 'b-2.el9', 'c-1.el9'],
             [(['a-1.el9', 'b-2.el9', 'c-1.el9'], 'present')]),
            ({'packages': ['a', {'name': 'u', 'source': 'url'}, 'b']}, ['u', 'a', 'b'], [(['a', 'b'], 'present')]),
            ({'packages': None, 'package_name': 'single'}, ['single'], [(['single'], 'present')]),
            ({'packages_defaults': ['a', 'b'], 'packages_merge_defaults': True, 'packages': ['c']}, ['a', 'b', 'c'], [(['a', 'b', 'c'], 'present')]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            role = root / 'roles' / 'observed'
            (role / 'tasks').mkdir(parents=True)
            shutil.copytree(ROLE / 'defaults', role / 'defaults')
            shutil.copytree(ROLE / 'library', role / 'library')
            shutil.copyfile(ROLE / 'tasks/main.yml', role / 'tasks/main.yml')
            (role / 'tasks/package.yml').write_text(json.dumps([{
                'ansible.builtin.set_fact': {'observed': "{{ observed + [_package.name] }}"},
            }]))
            shutil.copyfile(ROLE / 'tasks/batch.yml', role / 'tasks/batch.yml')
            repo_tasks = yaml.safe_load((ROLE / 'tasks/repo.yml').read_text())
            install = repo_tasks[-1]
            arguments = install.pop('ansible.builtin.dnf')
            install['ansible.builtin.set_fact'] = {
                'observed': '{{ observed + _repo_names }}',
                'transactions': '{{ transactions + [transaction] }}',
            }
            install.setdefault('vars', {})['transaction'] = arguments
            (role / 'tasks/repo.yml').write_text(json.dumps(repo_tasks))
            plays = []
            for case in cases:
                variables, expected = case[:2]
                plays.append({
                    'hosts': 'localhost', 'connection': 'local', 'gather_facts': False,
                    'vars': dict(variables, ansible_facts={'os_family': 'RedHat'}),
                    'pre_tasks': [{'ansible.builtin.set_fact': {'observed': [], 'transactions': []}}],
                    'roles': [{'role': 'observed'}],
                    'tasks': [{'ansible.builtin.assert': {'that': ['observed == expected']}, 'vars': {'expected': expected}}],
                })
                if len(case) == 3:
                    expected_transactions = [
                        {'name': names, 'state': state,
                         'disablerepo': variables.get('package_repo_disabled', []),
                         'enablerepo': variables.get('package_repo_enabled', [])}
                        for names, state in case[2]
                    ]
                    plays[-1]['tasks'].append({
                        'ansible.builtin.assert': {'that': ['transactions == expected_transactions']},
                        'vars': {'expected_transactions': expected_transactions},
                    })
            playbook = root / 'play.json'
            playbook.write_text(json.dumps(plays))
            env = dict(os.environ, ANSIBLE_NOCOLOR='1', ANSIBLE_NOCOWS='1')
            result = subprocess.run(['ansible-playbook', '-i', 'localhost,', str(playbook)], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
