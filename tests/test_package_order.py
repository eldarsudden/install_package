"""Run actual role ordering with package operations replaced by observation."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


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
            ({'packages': []}, []),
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
            plays = []
            for variables, expected in cases:
                plays.append({
                    'hosts': 'localhost', 'connection': 'local', 'gather_facts': False,
                    'vars': dict(variables, ansible_facts={'os_family': 'RedHat'}),
                    'pre_tasks': [{'ansible.builtin.set_fact': {'observed': []}}],
                    'roles': [{'role': 'observed'}],
                    'tasks': [{'ansible.builtin.assert': {'that': ['observed == expected']}, 'vars': {'expected': expected}}],
                })
            playbook = root / 'play.json'
            playbook.write_text(json.dumps(plays))
            env = dict(os.environ, ANSIBLE_NOCOLOR='1', ANSIBLE_NOCOWS='1')
            result = subprocess.run(['ansible-playbook', '-i', 'localhost,', str(playbook)], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
