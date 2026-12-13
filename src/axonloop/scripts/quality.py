"""CLI compatibility entry for AxonLoop's quality_gate."""
import sys,runpy
from pathlib import Path
CORE=Path(__file__).resolve().parents[1]/'core'
sys.path.insert(0,str(CORE))
if __name__=='__main__':
    runpy.run_path(str(CORE/'quality_gate.py'),run_name='__main__')
else:
    from quality_gate import *
