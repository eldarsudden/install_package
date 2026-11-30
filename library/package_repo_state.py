#!/usr/bin/python
"""Persist enabled flags in existing DNF/YUM repository definitions."""

DOCUMENTATION = r'''
---
module: package_repo_state
short_description: Persist enabled flags in existing repository files
description:
  - Updates existing repository sections by ID or glob pattern.
  - Enabling takes precedence when both selections match.
  - Does not create repository definitions or access the network.
options:
  disabled:
    description: Repository IDs or patterns to disable.
    type: list
    elements: str
    default: []
  enabled:
    description: Repository IDs or patterns to enable.
    type: list
    elements: str
    default: []
  reposdir:
    description: Directory containing existing repo files.
    type: path
    default: /etc/yum.repos.d
author:
  - install_package maintainers
'''

EXAMPLES = r'''
- name: Keep only Nexus repositories enabled
  package_repo_state:
    disabled: ['*']
    enabled: ['nexus-baseos', 'nexus-appstream']
'''

RETURN = r'''
files:
  description: Files changed or that would change in check mode.
  returned: always
  type: list
  elements: str
'''

import configparser
import fnmatch
from pathlib import Path
import re


def render(content, disabled, enabled):
    """Keep unrelated settings and comments; enabling wins over disabling."""
    parser = configparser.RawConfigParser(interpolation=None, strict=True)
    parser.read_string(content)
    header = re.compile(r'^\[([^\]\r\n]+)\][^\r\n]*(?:\r?\n|$)', re.MULTILINE)
    matches = list(header.finditer(content))
    result = content[:matches[0].start()] if matches else content
    for index, match in enumerate(matches):
        repo_id = match.group(1)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        section = content[match.start():end]
        target = None
        if any(fnmatch.fnmatchcase(repo_id, pattern) for pattern in disabled):
            target = False
        if any(fnmatch.fnmatchcase(repo_id, pattern) for pattern in enabled):
            target = True
        if target is not None:
            # Missing enabled means enabled by default.
            current = parser.getboolean(repo_id, 'enabled', fallback=True)
            if current != target:
                flag = '1' if target else '0'
                option = re.compile(r'^(\s*enabled\s*[=:]\s*)([^\r\n]*)(\r?)$', re.MULTILINE | re.IGNORECASE)
                if option.search(section):
                    section = option.sub(lambda m: m.group(1) + flag + m.group(3), section)
                else:
                    newline = '\r\n' if '\r\n' in section else '\n'
                    section = section.rstrip('\r\n') + newline + 'enabled=' + flag + newline
        result += section
    return result


def main():
    from ansible.module_utils.basic import AnsibleModule
    import os
    import tempfile

    module = AnsibleModule(
        argument_spec=dict(
            disabled=dict(type='list', elements='str', default=[]),
            enabled=dict(type='list', elements='str', default=[]),
            reposdir=dict(type='path', default='/etc/yum.repos.d'),
        ),
        supports_check_mode=True,
    )
    updates = []
    try:
        # Validate every file before modifying any of them.
        for path in sorted(Path(module.params['reposdir']).glob('*.repo')):
            content = path.read_bytes().decode('utf-8')
            desired = render(content, module.params['disabled'], module.params['enabled'])
            if desired != content:
                updates.append((path, desired))
        if not module.check_mode:
            for path, desired in updates:
                fd, temporary = tempfile.mkstemp(dir=module.tmpdir)
                try:
                    with os.fdopen(fd, 'wb') as stream:
                        stream.write(desired.encode('utf-8'))
                    module.atomic_move(temporary, str(path.resolve()))
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
    except (OSError, UnicodeError, configparser.Error, ValueError) as exc:
        module.fail_json(msg='Could not update repository configuration: %s' % exc)
    module.exit_json(changed=bool(updates), files=[str(path) for path, _ in updates])


if __name__ == '__main__':
    main()
