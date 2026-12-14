"""Fast entry for the hook that runs on every tool call (`hook lifecycle`): it skips `axonloop.cli`, which pulls in shutil,
subprocess and runpy that this hook never uses (about 20 ms per call). Crash policy: this hook is advisory, so it never fails the
session: any error is swallowed (lifecycle.py itself logs it to hooks.log) and the exit code is 0, never 2."""
import os
import sys


def lifecycle(args=()):
    """Run the lifecycle hook (it does its work when its module is imported). Returns the process exit code."""
    d = os.environ.get('CLAUDE_PROJECT_DIR') or os.environ.get('AXONLOOP_PROJECT') or os.getcwd()
    if os.path.isdir(os.path.join(d, '.forgeloop')) and not os.path.exists(os.path.join(d, '.axonloop')):
        return 0  # an unmigrated project: hooks never block, the next real command migrates it
    try:
        import axonloop.integrations.claude.hooks.lifecycle  # noqa: F401  (runs on import)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) and exc.code != 2 else 0
    except BaseException:
        return 0
    return 0


if __name__ == '__main__':
    sys.exit(lifecycle(sys.argv[3:]))
