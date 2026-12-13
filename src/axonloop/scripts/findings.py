"""CLI compatibility entry for AxonLoop's findings_manager."""
import sys,runpy
from pathlib import Path
CORE=Path(__file__).resolve().parents[1]/'core'
sys.path.insert(0,str(CORE))
if __name__=='__main__':
    runpy.run_path(str(CORE/'findings_manager.py'),run_name='__main__')
else:
    from findings_manager import *
