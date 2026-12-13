"""python -m axonloop <command>; also runnable as a file path (used by the maintainer hooks)."""
import sys
if __package__ in (None, ''):
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from axonloop.cli import main

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
