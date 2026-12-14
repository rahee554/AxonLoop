"""CLI compatibility entry for AxonLoop's findings_manager."""
import runpy
from pathlib import Path
CORE=Path(__file__).resolve().parents[1]/'core'
if __name__=='__main__':
    runpy.run_path(str(CORE/'findings_manager.py'),run_name='__main__')
else:
    from axonloop.core.findings_manager import *
