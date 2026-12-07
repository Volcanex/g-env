#!/usr/bin/env python3
"""Block installs of packages that do not exist in their registry (hallucinated names)."""
import json
import re
import shlex
import sys
import urllib.error
import urllib.request

REGISTRY = {
    'pypi': 'https://pypi.org/pypi/{}/json',
    'npm': 'https://registry.npmjs.org/{}',
    'crates': 'https://crates.io/api/v1/crates/{}',
}
COMMANDS = [
    (('pip', 'install'), 'pypi'), (('pip3', 'install'), 'pypi'), (('uv', 'add'), 'pypi'),
    (('uv', 'pip', 'install'), 'pypi'), (('pipx', 'install'), 'pypi'), (('poetry', 'add'), 'pypi'),
    (('npm', 'install'), 'npm'), (('npm', 'i'), 'npm'), (('npm', 'add'), 'npm'),
    (('pnpm', 'add'), 'npm'), (('yarn', 'add'), 'npm'), (('bun', 'add'), 'npm'),
    (('cargo', 'add'), 'crates'),
]


def names(tokens, registry):
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if tok in ('-r', '-c', '-e', '--requirement', '--constraint', '--editable', '--index-url',
                   '-i', '--extra-index-url', '--target', '-t', '--prefix', '--python', '-p',
                   '--features', '-F', '--git', '--path', '--registry', '--filter'):
            skip_next = True
            continue
        if tok.startswith('-') or '/' in tok and not tok.startswith('@') or tok.startswith('.') or ':' in tok:
            continue
        if registry == 'npm':
            name = re.match(r'(@[^/@]+/[^@]+|[^@]+)', tok)
            name = name.group(1) if name else None
        else:
            name = re.split(r'[\[<>=!~;@ ]', tok, 1)[0]
        if name and re.fullmatch(r'[@A-Za-z0-9._/-]+', name):
            yield name


def missing(name, registry):
    url = REGISTRY[registry].format(name.replace('/', '%2F') if registry == 'npm' else name)
    req = urllib.request.Request(url, headers={'User-Agent': 'package-gate/1'})
    try:
        urllib.request.urlopen(req, timeout=4)
    except urllib.error.HTTPError as err:
        return err.code == 404
    except Exception:
        return False
    return False


def main():
    event = json.load(sys.stdin)
    command = (event.get('tool_input') or {}).get('command', '')
    bad = []
    for part in re.split(r'&&|\|\||;|\||\n', command):
        try:
            tokens = shlex.split(part)
        except ValueError:
            continue
        while tokens and ('=' in tokens[0] or tokens[0] in ('sudo', 'python', 'python3', '-m')):
            tokens = tokens[1:]
        for prefix, registry in COMMANDS:
            if tuple(tokens[:len(prefix)]) == prefix:
                bad += [f'{n} ({registry})' for n in names(tokens[len(prefix):], registry) if missing(n, registry)]
                break
    if bad:
        print(json.dumps({'hookSpecificOutput': {
            'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
            'permissionDecisionReason': 'Not in the registry, likely a hallucinated name: ' + ', '.join(bad)
            + '. Search for the real package before installing.'}}))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
