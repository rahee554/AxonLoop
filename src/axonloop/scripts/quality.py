"""CLI compatibility entry for AxonLoop's quality_gate."""
import runpy
from pathlib import Path
CORE=Path(__file__).resolve().parents[1]/'core'
if __name__=='__main__':
    runpy.run_path(str(CORE/'quality_gate.py'),run_name='__main__')
else:
    from axonloop.core.quality_gate import *
