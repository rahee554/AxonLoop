"""Convert Markdown task files with YAML-style frontmatter into AxonLoop migration JSON.

For adopting projects that tracked tasks as one Markdown file per task, e.g.

    ---
    id: SNX-API-001
    title: ...
    status: IN_REVIEW
    priority: HIGH
    category: api
    phase: 03-api
    depends_on: [SNX-API-000]
    evidence: ...
    ---
    ## Acceptance criteria
    - [x] ...
    ## Implementation files
    - `src/routes/api.rs`
    ## Verification
    ...

Usage:
  python .axonloop/axonloop.py import-markdown-tasks "plan/tasks" --out .axonloop/runtime/scratch/migrated.json
  python .axonloop/axonloop.py project migrate-import .axonloop/runtime/scratch/migrated.json --approved

Nothing is modified by this script; it only writes the JSON file and prints a report.
"""
import argparse, json, re
from pathlib import Path

STATUS = {'COMPLETED': 'done', 'DONE': 'done', 'IN_REVIEW': 'review', 'REVIEW': 'review', 'IN_PROGRESS': 'planned',
          'PLANNED': 'planned', 'TODO': 'planned', 'READY': 'planned', 'BLOCKED': 'blocked', 'CANCELLED': 'cancelled',
          'CANCELED': 'cancelled', 'DEFERRED': 'cancelled', 'WONTFIX': 'cancelled'}
PRIORITY = {'CRITICAL': 90, 'HIGH': 75, 'MEDIUM': 50, 'LOW': 25}
SAFE_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$')
PATH = re.compile(r'`([^`\s]+)`')
BULLET = re.compile(r'^\s*[-*]\s+(?:\[[ xX]\]\s*)?(.*\S)')


def frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != '---':
        return {}, text
    meta, key, end = {}, None, None
    for i, line in enumerate(lines[1:], 1):
        if line.strip() == '---':
            end = i; break
        m = re.match(r'^([A-Za-z_][\w-]*):\s*(.*)$', line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if val.startswith('[') and val.endswith(']'):
                meta[key] = [v.strip().strip('"\'') for v in val[1:-1].split(',') if v.strip()]
            else:
                meta[key] = val.strip('"\'') if val else []
        elif key and re.match(r'^\s+-\s+', line):
            if not isinstance(meta.get(key), list):
                meta[key] = []
            meta[key].append(line.split('-', 1)[1].strip().strip('"\''))
    return meta, '\n'.join(lines[(end or 0) + 1:])


def sections(body):
    out, name = {}, None
    for line in body.splitlines():
        if line.startswith('## '):
            name = line[3:].strip().lower(); out.setdefault(name, [])
        elif name:
            out[name].append(line)
    return out


def section(secs, *names):
    for n in names:
        for k, v in secs.items():
            if k.startswith(n):
                return v
    return []


def bullets(lines):
    return [m.group(1).strip() for l in lines if (m := BULLET.match(l)) and m.group(1).strip().lower() not in ('none', 'n/a', '-')]


def convert(root, model_by_category):
    tasks, report = [], {'files': 0, 'skipped': [], 'unknown_deps': [], 'no_files': [], 'status_map': {}}
    for f in sorted(Path(root).rglob('*.md')):
        meta, body = frontmatter(f.read_text(encoding='utf-8', errors='replace'))
        if not meta.get('id'):
            continue
        report['files'] += 1
        tid = str(meta['id'])
        if not SAFE_ID.match(tid) or not meta.get('title'):
            report['skipped'].append(str(f)); continue
        secs = sections(body)
        raw_status = str(meta.get('status', 'PLANNED')).upper()
        status = STATUS.get(raw_status, 'planned')
        report['status_map'][raw_status] = status
        accept = bullets(section(secs, 'acceptance')) or bullets(section(secs, 'requirements')) or ['Meets the objective: ' + meta['title']]
        files = []
        for l in section(secs, 'implementation files'):
            cands = PATH.findall(l) or re.findall(r'(?<![\w])([\w.-]+(?:/[\w.*-]+)+/?|[\w-]+\.(?:rs|toml|py|ps1|sh|md|html|css|js|json|yml|yaml|sql|conf))', l)
            files += [p.strip('/').rstrip('.,;:') for p in cands if ('/' in p or '.' in p) and not p.startswith('http')]
        files = list(dict.fromkeys(files))[:40]
        if not files:
            files = [f'.axonloop/unscoped/{tid}']  # placeholder scope: never conflicts, flagged for the coordinator
            report['no_files'].append(tid)
        verification = '\n'.join(section(secs, 'verification')).strip()
        evidence = []
        if isinstance(meta.get('evidence'), str) and meta['evidence']:
            evidence.append({'at': '', 'text': meta['evidence'][:2000]})
        if verification and status in ('done', 'review'):
            evidence.append({'at': '', 'text': ('Verification (migrated): ' + verification)[:3000]})
        deps = meta.get('depends_on') or []
        deps = [d for d in (deps if isinstance(deps, list) else [deps]) if d]
        blockers = []
        if status == 'blocked':
            reason = meta.get('blocked_by') or '; '.join(bullets(section(secs, 'blocker'))) or 'Blocked before migration (see notes)'
            blockers.append({'at': '', 'reason': str(reason if isinstance(reason, str) else ', '.join(reason))[:500], 'kind': 'owner-decision', 'resolved': False})
        notes = '\n'.join(section(secs, 'objective')).strip()
        cat = str(meta.get('category', '') or '')
        risk = 'high' if cat in ('security', 'licensing') or str(meta.get('priority', '')).upper() == 'CRITICAL' else 'normal'
        tasks.append({'id': tid, 'title': str(meta['title'])[:300], 'description': notes[:2000], 'why': f'Migrated from {f.as_posix()} ({raw_status})',
                      'phase': str(meta.get('phase') or cat or 'implementation'), 'deps': deps, 'files': files, 'acceptance': accept[:30],
                      'model': model_by_category.get(cat, 'sonnet'), 'risk': risk, 'priority': PRIORITY.get(str(meta.get('priority', '')).upper(), 50),
                      'status': status, 'evidence': evidence, 'blockers': blockers, 'migrated_from': f.as_posix(),
                      **({'phase_note': 'deferred'} if raw_status == 'DEFERRED' else {})})
    ids = {t['id'] for t in tasks}
    for t in tasks:
        missing = [d for d in t['deps'] if d not in ids]
        if missing:
            report['unknown_deps'].append({t['id']: missing})
            t['deps'] = [d for d in t['deps'] if d in ids]
    return tasks, report


FINDING = {'open': 'new', 'new': 'new', 'triaged': 'confirmed', 'confirmed': 'confirmed', 'fixing': 'fixing',
           'fixed': 'confirmed', 'verified': 'verified', 'closed': 'verified', 'dismissed': 'dismissed', 'wontfix': 'dismissed', 'deferred': 'confirmed'}


def convert_findings(root):
    out = []
    for f in sorted(Path(root).rglob('*.md')):
        meta, body = frontmatter(f.read_text(encoding='utf-8', errors='replace'))
        if not meta.get('id'):
            continue
        secs = sections(body)
        title = next((l[2:].split(':', 1)[-1].strip() for l in body.splitlines() if l.startswith('# ')), meta['id'])
        desc = '\n'.join(section(secs, 'description')).strip()
        raw = str(meta.get('status', 'open')).lower()
        sev = str(meta.get('severity', 'medium')).lower()
        notes = []
        if meta.get('fix_rev'): notes.append('fix_rev ' + str(meta['fix_rev']))
        if meta.get('review_evidence'): notes.append('review: ' + str(meta['review_evidence']))
        if raw == 'fixed': notes.append('Fixed before migration; needs independent verification.')
        out.append({'id': str(meta['id']), 'title': title[:300], 'severity': sev if sev in ('low', 'medium', 'high', 'critical') else 'medium',
                    'status': FINDING.get(raw, 'new'), 'source': str(meta.get('source') or 'migrated'),
                    'tasks': [str(meta['task'])] if isinstance(meta.get('task'), str) and meta['task'] else [],
                    'evidence': (desc + ('\n' + '; '.join(notes) if notes else ''))[:3000], 'created': str(meta.get('created') or ''),
                    'reviews': ([{'at': '', 'reviewer': str(meta.get('verified_by') or 'migrated'), 'verdict': 'verified', 'evidence': str(meta.get('review_evidence') or '')}] if raw in ('verified', 'closed') else []),
                    'migrated_from': f.as_posix()})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('root'); ap.add_argument('--out', required=True)
    ap.add_argument('--findings', help='directory of finding Markdown files'); ap.add_argument('--decisions', help='JSON array of {text, at} to include')
    ap.add_argument('--model', action='append', default=[], help='category=tier, e.g. security=opus (default sonnet)')
    a = ap.parse_args()
    models = dict(m.split('=', 1) for m in a.model)
    tasks, report = convert(a.root, models)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    findings = convert_findings(a.findings) if a.findings else []
    decisions = json.loads(Path(a.decisions).read_text(encoding='utf-8')) if a.decisions else []
    Path(a.out).write_text(json.dumps({'tasks': tasks, 'findings': findings, 'decisions': decisions}, indent=1, ensure_ascii=False), encoding='utf-8')
    counts = {}
    for t in tasks:
        counts[t['status']] = counts.get(t['status'], 0) + 1
    fc = {}
    for f in findings:
        fc[f['status']] = fc.get(f['status'], 0) + 1
    print(json.dumps({'tasks': len(tasks), 'findings': fc, 'decisions': len(decisions), 'by_status': counts, 'status_map': report['status_map'], 'skipped': report['skipped'],
                      'unknown_deps': report['unknown_deps'][:20], 'unknown_deps_total': len(report['unknown_deps']),
                      'without_files': len(report['no_files'])}, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
