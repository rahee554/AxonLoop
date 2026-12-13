"""What a project is made of, and where to contribute: languages, tools, dependencies, their source repositories, open issues.

Everything is derived from the project's own manifests and one small cache file, `.axonloop/runtime/ecosystem.json`
(ignored by git, capped in size). Nothing is added to the project folder.

Network use is limited to public package names: crates.io, npm, PyPI, Packagist and the GitHub search API
(read-only; `GITHUB_TOKEN` is used when set to lift the rate limit). No project name, path or code is ever sent.
"""
import json, os, re, shutil, subprocess, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

SKIP = {'.git', '.axonloop', '.claude', 'node_modules', 'target', 'vendor', 'dist', 'build', '.venv', 'venv', '__pycache__', '.next', '.idea', '.vscode', 'storage'}
LANGS = {'.rs': 'Rust', '.py': 'Python', '.js': 'JavaScript', '.mjs': 'JavaScript', '.ts': 'TypeScript', '.tsx': 'TypeScript', '.jsx': 'JavaScript',
         '.php': 'PHP', '.go': 'Go', '.java': 'Java', '.kt': 'Kotlin', '.cs': 'C#', '.rb': 'Ruby', '.c': 'C', '.h': 'C', '.cpp': 'C++', '.hpp': 'C++',
         '.swift': 'Swift', '.dart': 'Dart', '.sh': 'Shell', '.ps1': 'PowerShell', '.sql': 'SQL', '.css': 'CSS', '.scss': 'CSS', '.html': 'HTML',
         '.vue': 'Vue', '.svelte': 'Svelte', '.lua': 'Lua', '.zig': 'Zig'}
# language -> (commands to check, permission rules that make it usable without prompts)
TOOLCHAIN = {
    'Rust': (['cargo', 'rustc', 'rustup'], ['Bash(cargo *)', 'Bash(rustc *)', 'Bash(rustup show*)']),
    'Python': (['python', 'pip'], ['Bash(python *)', 'Bash(pip *)', 'Bash(pytest *)']),
    'JavaScript': (['node', 'npm', 'pnpm', 'yarn'], ['Bash(node *)', 'Bash(npm *)', 'Bash(npx *)', 'Bash(pnpm *)', 'Bash(yarn *)']),
    'TypeScript': (['node', 'npm', 'tsc'], ['Bash(node *)', 'Bash(npm *)', 'Bash(npx *)', 'Bash(tsc *)']),
    'PHP': (['php', 'composer'], ['Bash(php *)', 'Bash(composer *)']),
    'Go': (['go'], ['Bash(go *)']),
    'Java': (['java', 'mvn', 'gradle'], ['Bash(java *)', 'Bash(mvn *)', 'Bash(gradle *)']),
    'C#': (['dotnet'], ['Bash(dotnet *)']),
    'Ruby': (['ruby', 'bundle'], ['Bash(ruby *)', 'Bash(bundle *)']),
    'Dart': (['dart', 'flutter'], ['Bash(dart *)', 'Bash(flutter *)']),
}
ALWAYS = (['git', 'docker'], ['Bash(git status*)', 'Bash(git diff*)', 'Bash(git log*)'])
UA = 'axonloop-ecosystem/1 (open source dependency lookup)'
MAX_DEPS = 24
TTL = {'repo': 7 * 86400, 'issues': 86400}
MAX_FILES = 6000


def _cache_path(root):
    return Path(root) / '.axonloop/runtime/ecosystem.json'


def _load(root):
    try:
        return json.loads(_cache_path(root).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _save(root, data):
    p = _cache_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    if len(text) > 60000:  # stay tiny: drop the oldest cached lookups first
        for k in ('issues', 'repos'):
            c = data.get(k, {})
            for key in sorted(c, key=lambda x: c[x].get('at', 0))[:max(0, len(c) - 20)]:
                c.pop(key, None)
        text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    p.write_text(text, encoding='utf-8', newline='\n')


def _get(url, timeout=12):
    h = {'User-Agent': UA, 'Accept': 'application/json'}
    if 'api.github.com' in url and os.environ.get('GITHUB_TOKEN'):
        h['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


# ---------------------------------------------------------------- detection (offline)

def _walk(root):
    root = Path(root)
    n = 0
    stack = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            if e.is_dir(follow_symlinks=False):
                if e.name not in SKIP and not e.name.startswith('.') and depth < 6:
                    stack.append((Path(e.path), depth + 1))
            else:
                n += 1
                if n > MAX_FILES:
                    return
                yield Path(e.path)


def _toml(path):
    try:
        import tomllib
        return tomllib.loads(Path(path).read_text(encoding='utf-8'))
    except ImportError:
        return _toml_lite(path)
    except (OSError, ValueError):
        return {}


def _toml_lite(path):  # Python 3.10: only the dependency tables are needed
    out, sec = {}, None
    try:
        lines = Path(path).read_text(encoding='utf-8').splitlines()
    except OSError:
        return {}
    for ln in lines:
        m = re.match(r'\s*\[([^\]]+)\]\s*$', ln)
        if m:
            sec = m.group(1).strip()
            continue
        m = re.match(r'\s*([A-Za-z0-9_.-]+)\s*=\s*(.*)', ln)
        if m and sec:
            cur = out
            for part in sec.split('.'):
                cur = cur.setdefault(part, {})
            cur[m.group(1)] = m.group(2).strip().strip('"')
    return out


def _deps_cargo(p):
    t = _toml(p)
    names = {}
    for tbl in (t.get('dependencies'), t.get('dev-dependencies'), t.get('build-dependencies'), (t.get('workspace') or {}).get('dependencies')):
        for k, v in (tbl or {}).items():
            real = v.get('package', k) if isinstance(v, dict) else k
            if isinstance(v, dict) and ('path' in v) and 'version' not in v:
                continue  # a local crate
            names[real] = 'crates'
    return names


def _deps_json(p, key_sets, kind):
    try:
        j = json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for k in key_sets:
        for name in (j.get(k) or {}):
            if kind == 'composer' and (name == 'php' or name.startswith('ext-')):
                continue
            out[name] = kind
    return out


def _deps_python(p):
    out = {}
    if p.name == 'pyproject.toml':
        t = _toml(p)
        for item in (t.get('project') or {}).get('dependencies', []) or []:
            m = re.match(r'[A-Za-z0-9_.-]+', str(item))
            if m:
                out[m.group(0)] = 'pypi'
        for name in ((t.get('tool') or {}).get('poetry') or {}).get('dependencies', {}) or {}:
            if name.lower() != 'python':
                out[name] = 'pypi'
    else:
        for ln in p.read_text(encoding='utf-8', errors='replace').splitlines():
            m = re.match(r'\s*([A-Za-z0-9_.-]+)', ln)
            if m and not ln.lstrip().startswith(('#', '-')):
                out[m.group(1)] = 'pypi'
    return out


def _deps_go(p):
    out = {}
    for ln in p.read_text(encoding='utf-8', errors='replace').splitlines():
        m = re.match(r'\s*(?:require\s+)?([a-z0-9.\-]+\.[a-z]+/[^\s]+)\s+v', ln)
        if m:
            out[m.group(1)] = 'go'
    return out


def detect(root):
    """Languages, manifests, direct dependencies and tool availability. Offline and fast."""
    root = Path(root)
    langs, manifests, deps = {}, [], {}
    for f in _walk(root):
        lang = LANGS.get(f.suffix.lower())
        if lang:
            langs[lang] = langs.get(lang, 0) + 1
        try:
            if f.name == 'Cargo.toml':
                deps.update(_deps_cargo(f)); manifests.append(f)
            elif f.name == 'package.json':
                deps.update(_deps_json(f, ('dependencies', 'devDependencies', 'peerDependencies'), 'npm')); manifests.append(f)
            elif f.name == 'composer.json':
                deps.update(_deps_json(f, ('require', 'require-dev'), 'composer')); manifests.append(f)
            elif f.name in ('pyproject.toml', 'requirements.txt'):
                deps.update(_deps_python(f)); manifests.append(f)
            elif f.name == 'go.mod':
                deps.update(_deps_go(f)); manifests.append(f)
        except OSError:
            pass
    total = sum(langs.values()) or 1
    languages = [{'name': k, 'files': v, 'share': round(100 * v / total)} for k, v in sorted(langs.items(), key=lambda kv: -kv[1])][:8]
    tools = {}
    wanted = list(ALWAYS[0])
    for L in languages:
        wanted += TOOLCHAIN.get(L['name'], ([], []))[0]
    for name in dict.fromkeys(wanted):
        path = shutil.which(name)
        tools[name] = {'found': bool(path), 'version': _version(name) if path else None}
    return {'languages': languages, 'manifests': [m.relative_to(root).as_posix() for m in manifests][:30],
            'dependencies': [{'name': k, 'registry': v} for k, v in sorted(deps.items())][:200], 'tools': tools}


def _version(cmd):
    try:
        r = subprocess.run([cmd, '--version'], capture_output=True, text=True, timeout=8)
        return (r.stdout or r.stderr).strip().splitlines()[0][:60] if (r.stdout or r.stderr).strip() else None
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


def permission_rules(det):
    """Rules that make the detected toolchains usable without prompts (a missing tool is skipped)."""
    rules = list(ALWAYS[1])
    for L in det['languages']:
        cmds, rs = TOOLCHAIN.get(L['name'], ([], []))
        if any(det['tools'].get(c, {}).get('found') for c in cmds):
            rules += rs
    return list(dict.fromkeys(rules))


# ---------------------------------------------------------------- source repositories (network)

def _github(url):
    m = re.search(r'github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/#?].*)?$', url or '')
    return f'{m.group(1)}/{m.group(2)}' if m else None


def _repo_of(name, registry):
    q = urllib.parse.quote
    try:
        if registry == 'crates':
            c = _get(f'https://crates.io/api/v1/crates/{q(name)}')['crate']
            return _github(c.get('repository') or '') or _github(c.get('homepage') or '')
        if registry == 'npm':
            j = _get(f'https://registry.npmjs.org/{q(name, safe="@")}/latest')
            r = j.get('repository')
            return _github((r.get('url') if isinstance(r, dict) else r) or '') or _github(j.get('homepage') or '')
        if registry == 'pypi':
            info = _get(f'https://pypi.org/pypi/{q(name)}/json')['info']
            for u in [*(info.get('project_urls') or {}).values(), info.get('home_page') or '']:
                g = _github(u or '')
                if g:
                    return g
            return None
        if registry == 'composer':
            j = _get(f'https://repo.packagist.org/p2/{name}.json')['packages'][name][0]
            return _github(j.get('source', {}).get('url') or '')
        if registry == 'go':
            return _github('https://' + name) if name.startswith('github.com/') else None
    except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError):
        return None
    return None


def resolve_repos(root, det, limit=MAX_DEPS):
    cache = _load(root)
    repos = cache.setdefault('repos', {})
    now = time.time()
    for d in det['dependencies'][:limit]:
        key = f"{d['registry']}:{d['name']}"
        c = repos.get(key)
        if c and now - c.get('at', 0) < TTL['repo']:
            continue
        repos[key] = {'repo': _repo_of(d['name'], d['registry']), 'at': now}
    cache['repos'] = repos
    _save(root, cache)
    out = []
    for d in det['dependencies'][:limit]:
        r = (repos.get(f"{d['registry']}:{d['name']}") or {}).get('repo')
        out.append({**d, 'repo': r, 'url': f'https://github.com/{r}' if r else None})
    return out


def _issues(q):
    return _get('https://api.github.com/search/issues?per_page=6&q=' + urllib.parse.quote(q))


def contribute(root, repos, per_repo=3, max_repos=None):
    """Open issues worth picking up in the repos we depend on, and whether a PR already covers each one.

    Unauthenticated GitHub search allows ~10 requests a minute, so one query per repository is used, and the
    PR check (pr_exists true/false) only runs with GITHUB_TOKEN; without it pr_exists is null (unknown)."""
    token = bool(os.environ.get('GITHUB_TOKEN'))
    max_repos = max_repos or (12 if token else 6)
    cache = _load(root)
    store = cache.setdefault('issues', {})
    now = time.time()
    found, errors = [], []
    for r in [x for x in repos if x.get('repo')][:max_repos]:
        c = store.get(r['repo'])
        if not (c and now - c.get('at', 0) < TTL['issues']):
            try:
                j = _issues(f'repo:{r["repo"]} is:issue is:open no:assignee label:"good first issue","help wanted"')
                rows = []
                for it in j.get('items', [])[:per_repo * 2]:
                    pr = None
                    if token:
                        try:
                            pr = _issues(f'repo:{r["repo"]} is:pr is:open {it["number"]} in:title,body').get('total_count', 0) > 0
                        except (urllib.error.URLError, OSError, ValueError):
                            pass
                    rows.append({'number': it['number'], 'title': it['title'][:120], 'url': it['html_url'], 'comments': it.get('comments', 0),
                                 'labels': [l['name'] for l in it.get('labels', [])][:4], 'pr_exists': pr})
                c = store[r['repo']] = {'items': rows, 'at': now}
            except (urllib.error.URLError, OSError, ValueError) as e:
                errors.append(f'{r["repo"]}: {e}')
                continue
        for row in c['items']:
            found.append({'repo': r['repo'], 'dependency': r['name'], **row})
    _save(root, cache)
    found.sort(key=lambda x: (bool(x['pr_exists']), x['comments']))
    return found, errors


def search(repos, text, max_repos=8):
    """Is there already an issue or PR about `text` in the repos we depend on?"""
    hits, errors = [], []
    for r in [x for x in repos if x.get('repo')][:max_repos]:
        try:
            for it in _issues(f'repo:{r["repo"]} {text}').get('items', [])[:3]:
                hits.append({'repo': r['repo'], 'kind': 'pr' if it.get('pull_request') else 'issue', 'state': it['state'], 'number': it['number'],
                             'title': it['title'][:120], 'url': it['html_url']})
        except (urllib.error.URLError, OSError, ValueError) as e:
            errors.append(f'{r["repo"]}: {e}')
    return hits, errors


def scan(root, network=True):
    det = detect(root)
    repos = resolve_repos(root, det) if network else [{**d, 'repo': None, 'url': None} for d in det['dependencies'][:MAX_DEPS]]
    opportunities, errors = contribute(root, repos) if network else ([], [])
    out = {'at': int(time.time()), **det, 'dependencies': repos, 'opportunities': opportunities[:20], 'errors': errors[:5],
           'rules': permission_rules(det)}
    cache = _load(root)
    cache['scan'] = out
    _save(root, cache)
    return out


def last(root):
    return _load(root).get('scan') or {}


def footprint(root):
    """What AxonLoop leaves in the project folder, so it can be kept small."""
    root = Path(root)
    rows = []
    for rel in ('AGENTS.md', 'axonloop.cmd', '.claude', '.axonloop', '.mcp.json'):
        p = root / rel
        if not p.exists():
            continue
        if p.is_file():
            rows.append({'path': rel, 'bytes': p.stat().st_size, 'files': 1})
        else:
            n = b = 0
            for f in p.rglob('*'):
                if f.is_file():
                    n += 1
                    try:
                        b += f.stat().st_size
                    except OSError:
                        pass
            rows.append({'path': rel, 'bytes': b, 'files': n})
    return {'areas': rows, 'total_bytes': sum(r['bytes'] for r in rows)}


# ---------------------------------------------------------------- research: similar projects, ranked, analysed

STOP = set('a an the and or of to for in on with by from is are be as at it its this that these those into over per via using use used new native reusable '
           'provide provides providing based support supports system tool tools project projects application app apps framework library crate package '
           'api apis server client data code file files plan agent agents ai manage management build builds built run runs running ensure each every all any'.split())


def keywords(text, n=6):
    words = [w for w in re.findall(r'[A-Za-z][A-Za-z0-9+#-]{2,}', text.lower()) if w not in STOP]
    freq = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))][:n]


def _text(url, timeout=12):
    h = {'User-Agent': UA, 'Accept': 'application/vnd.github.raw'}
    if os.environ.get('GITHUB_TOKEN'):
        h['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return r.read(60000).decode('utf-8', 'replace')


def _features(readme):
    """Bullet and heading lines that read like capabilities, short and de-duplicated."""
    out = []
    for ln in readme.splitlines():
        t = ln.strip()
        m = re.match(r'^(?:[-*+]|\d+\.|#{2,4})\s+(.{8,110})$', t)
        if not m:
            continue
        t = re.sub(r'[`*_\[\]]|\(https?://[^)]*\)|<[^>]+>|:[a-z_]+:', '', m.group(1)).strip(' .:-')
        if len(t) < 8 or re.match(r'(?i)(install|license|contribut|usage|getting started|table of contents|license|badge|build|test|quick|example|documentation|changelog|requirements|support|credits|acknowledg)', t):
            continue
        out.append(t)
    return list(dict.fromkeys(out))[:14]


def _score(r, kws, now):
    import math
    stars = math.log10(max(r.get('stargazers_count', 0), 1) + 1) / 5  # 100k stars ~ 1.0
    try:
        age_days = (now - time.mktime(time.strptime(r['pushed_at'][:10], '%Y-%m-%d'))) / 86400
    except (KeyError, ValueError):
        age_days = 9999
    fresh = 1.0 if age_days < 30 else 0.7 if age_days < 120 else 0.35 if age_days < 365 else 0.05
    hay = ' '.join([r.get('description') or '', ' '.join(r.get('topics') or []), r.get('name', '')]).lower()
    fit = sum(1 for k in kws if k in hay) / max(len(kws), 1)
    health = (0.0 if r.get('archived') else 0.5) + (0.0 if r.get('fork') else 0.5)
    total = round(100 * (0.25 * min(stars, 1) + 0.20 * fresh + 0.45 * fit + 0.10 * health))
    why = [f"{r.get('stargazers_count', 0)} stars", f'pushed {int(age_days)}d ago' if age_days < 9999 else 'push date unknown', f'{round(fit * 100)}% keyword fit']
    if r.get('archived'):
        why.append('archived')
    return total, why


def research(root, scope, language=None, own_repo=None, top=10, analyse=8):
    """Find the closest open source projects, rank them, read their READMEs and suggest features we lack.

    Only keywords from the project's scope are sent to GitHub search (public search, read-only)."""
    kws = keywords(scope)
    now = time.time()
    base = ' '.join(kws[:5])
    lang = f' language:{language}' if language else ''
    seen, repos, errors = {}, [], []
    for q, sort in ((f'{base}{lang} in:name,description,readme', 'stars'), (f'{base}{lang} in:name,description,readme pushed:>{time.strftime("%Y-%m-%d", time.gmtime(now - 180 * 86400))}', 'updated')):
        try:
            j = _get('https://api.github.com/search/repositories?per_page=20&sort=' + sort + '&q=' + urllib.parse.quote(q))
            for r in j.get('items', []):
                seen.setdefault(r['full_name'], r)
        except (urllib.error.URLError, OSError, ValueError) as e:
            errors.append(str(e)[:120])
    ranked = []
    for r in seen.values():
        if own_repo and r['full_name'].lower() == own_repo.lower():
            continue
        if 'awesome' in r['full_name'].lower() or 'awesome-list' in (r.get('topics') or []):
            continue  # curated lists are not comparable projects
        score, why = _score(r, kws, now)
        ranked.append({'repo': r['full_name'], 'url': r['html_url'], 'description': (r.get('description') or '')[:160], 'stars': r.get('stargazers_count', 0),
                       'language': r.get('language'), 'license': (r.get('license') or {}).get('spdx_id'), 'open_issues': r.get('open_issues_count'),
                       'pushed': (r.get('pushed_at') or '')[:10], 'topics': (r.get('topics') or [])[:6], 'score': score, 'why': why})
    ranked.sort(key=lambda x: -x['score'])
    close = [x for x in ranked if not x['why'][2].startswith('0%')]
    ranked = (close + [x for x in ranked if x not in close])[:top] if len(close) < top else close[:top]
    for r in ranked[:analyse]:
        try:
            r['features'] = _features(_text(f"https://api.github.com/repos/{r['repo']}/readme"))
        except (urllib.error.URLError, OSError, ValueError):
            r['features'] = []
    ours = set(w for w in re.findall(r'[a-z0-9+#-]{3,}', (scope + ' ' + _own_docs(root)).lower()) if w not in STOP)
    tally = {}
    for r in ranked:
        for f in r.get('features', []):
            toks = {w for w in re.findall(r'[a-z0-9+#-]{3,}', f.lower()) if w not in STOP}
            if len(toks) < 2:
                continue
            key = ' '.join(sorted(toks)[:4])
            t = tally.setdefault(key, {'feature': f, 'toks': toks, 'repos': []})
            if r['repo'] not in t['repos']:
                t['repos'].append(r['repo'])
    ideas = []
    for t in tally.values():
        if len(t['repos']) >= 2 and len(t['toks'] & ours) / len(t['toks']) < 0.5:
            ideas.append({'feature': t['feature'], 'seen_in': t['repos'][:4], 'count': len(t['repos'])})
    ideas.sort(key=lambda x: -x['count'])
    out = {'at': int(now), 'keywords': kws, 'language': language, 'top': ranked, 'ideas': ideas[:12], 'errors': errors[:3]}
    cache = _load(root)
    cache['research'] = out
    _save(root, cache)
    return out


def _own_docs(root):
    """Our own README/AGENTS text, so a feature we already describe is not suggested back to us."""
    txt = ''
    for n in ('README.md', 'AGENTS.md'):
        try:
            txt += (Path(root) / n).read_text(encoding='utf-8', errors='replace')[:20000] + '\n'
        except OSError:
            pass
    return txt


def last_research(root):
    return _load(root).get('research') or {}
