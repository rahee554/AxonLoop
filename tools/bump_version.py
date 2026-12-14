#!/usr/bin/env python3
"""Bump the AxonLoop version in every place that carries it (release rule: each change batch bumps the patch version).

    python tools/bump_version.py            # 0.7.22 -> 0.7.23
    python tools/bump_version.py 0.8.0      # an explicit version
    python tools/bump_version.py --check    # exit 1 if the places disagree (CI and tests use this)

Places: src/axonloop/VERSION (the source of truth), pyproject.toml, the README version badge, the top CHANGELOG heading.
Standard library only; maintainer tool, not shipped in the package.
"""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / 'src/axonloop/VERSION'
PYPROJECT = ROOT / 'pyproject.toml'
README = ROOT / 'README.md'
CHANGELOG = ROOT / 'CHANGELOG.md'
SEMVER = re.compile(r'^\d+\.\d+\.\d+$')
RE_PYPROJECT = re.compile(r'(?m)^version = "([^"]+)"')
RE_BADGE = re.compile(r'badge/version-([0-9.]+)-blue" alt="Version ([0-9.]+)"')
RE_CHANGELOG = re.compile(r'(?m)^## (\d+\.\d+\.\d+)\s*$')


def current():
    return VERSION_FILE.read_text(encoding='utf-8').strip()


def found():
    """Version as written in each place (None when a place has none)."""
    pj = RE_PYPROJECT.search(PYPROJECT.read_text(encoding='utf-8'))
    bd = RE_BADGE.search(README.read_text(encoding='utf-8'))
    cl = RE_CHANGELOG.search(CHANGELOG.read_text(encoding='utf-8'))
    return {'VERSION': current(), 'pyproject.toml': pj and pj.group(1), 'README badge': bd and bd.group(1),
            'README badge alt': bd and bd.group(2), 'CHANGELOG top heading': cl and cl.group(1)}


def check():
    places = found()
    return sorted(set(places.values()) - {places['VERSION']}, key=str) == [], places


def bump(new):
    if not SEMVER.match(new):
        raise SystemExit(f'Not a version: {new!r} (expected MAJOR.MINOR.PATCH)')
    VERSION_FILE.write_text(new + '\n', encoding='utf-8')
    PYPROJECT.write_text(RE_PYPROJECT.sub(f'version = "{new}"', PYPROJECT.read_text(encoding='utf-8'), count=1), encoding='utf-8')
    README.write_text(RE_BADGE.sub(f'badge/version-{new}-blue" alt="Version {new}"', README.read_text(encoding='utf-8'), count=1), encoding='utf-8')
    text = CHANGELOG.read_text(encoding='utf-8')
    top = RE_CHANGELOG.search(text)
    if not top or top.group(1) != new:
        head, _, rest = text.partition('\n')
        CHANGELOG.write_text(f'{head}\n\n## {new}\n\n- \n{rest}', encoding='utf-8')  # fill the bullet in before committing


def main(argv):
    if argv[:1] == ['--check']:
        ok, places = check()
        print('\n'.join(f'{k:24} {v}' for k, v in places.items()))
        print('OK: every place agrees' if ok else 'MISMATCH: run python tools/bump_version.py to fix')
        return 0 if ok else 1
    old = current()
    if argv:
        new = argv[0]
    else:
        a, b, c = old.split('.')
        new = f'{a}.{b}.{int(c) + 1}'
    bump(new)
    print(f'{old} -> {new}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
