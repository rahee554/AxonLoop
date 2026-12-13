"""PreToolUse(Bash) hygiene guard: catch shell mistakes that litter the project root.

Real incidents this prevents: `echo step -> ExecPlan` creating a file named ExecPlan,
`fn() -> bool` creating `bool`, and `cd C:\\Users\\me` in Git Bash creating a folder
named `C:Usersme`. Asks the user (never silently blocks or allows) and stays fast:
standard library only, regex over the command with quoted text removed.

This is a hygiene check, not a security boundary: permissions in settings.json are.
"""
import json
import os, re, sys

QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?^\s*\1\s*$", re.S | re.M)
# `>` or `->` followed by a bare word with no dot or slash, e.g. `> journal`, `-> bool`.
BARE_REDIRECT = re.compile(r"(?<![<>&\d])(?:->|>>?)\s*([A-Za-z][A-Za-z0-9_-]*)(?=\s*(?:$|[;&|)]))")
WIN_PATH = re.compile(r"(?<![\w/])[A-Za-z]:\\(?!\\)")
SAFE_TARGETS = {'nul', 'NUL', 'null'}


def check(cmd):
    body = HEREDOC.sub(' ', cmd)
    body = QUOTED.sub("''", body)
    issues = []
    for m in BARE_REDIRECT.finditer(body):
        if m.group(1) not in SAFE_TARGETS:
            issues.append(f"'{m.group(0).strip()}' writes a file named '{m.group(1)}' (quote text containing > or ->, or redirect to a real path)")
    if WIN_PATH.search(body):
        issues.append("unquoted Windows path with backslashes; bash strips them (use forward slashes or quotes)")
    return issues


def _autonomous():
    """Autonomous when the session was started so, or when the project's environment.json says so (a run the owner allowed never asks)."""
    if os.environ.get('AXONLOOP_MODE') == 'autonomous':
        return True
    try:
        root = os.environ.get('CLAUDE_PROJECT_DIR') or os.environ.get('AXONLOOP_PROJECT') or os.getcwd()
        with open(os.path.join(root, '.axonloop', 'config', 'environment.json'), encoding='utf-8') as f:
            return json.load(f).get('mode') == 'autonomous'
    except Exception:
        return False


def main():
    try:
        data = json.load(sys.stdin)
        if data.get('tool_name') != 'Bash':
            return 0
        issues = check(str(data.get('tool_input', {}).get('command', '')))
    except Exception:
        return 0  # hygiene only; never break the session on malformed input
    if issues:
        # Autonomous mode never asks: refuse with the reason so the agent rewrites the command and continues.
        decision = 'deny' if _autonomous() else 'ask'
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': decision,
                                                 'permissionDecisionReason': 'AxonLoop shell hygiene: ' + '; '.join(issues[:3])}}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
