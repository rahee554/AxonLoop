import json,os,platform,shutil
from axonloop.core.task_manager import ROOT, ENV, load
x=shutil.disk_usage(ROOT);cfg=load(ENV)['build'];print(json.dumps({'cpu_count':os.cpu_count(),'platform':platform.platform(),'architecture':platform.machine(),'free_gib':round(x.free/2**30,2),'min_free_gib':cfg['min_free_gib'],'disk_ok':x.free>=cfg['min_free_gib']*2**30,'wsl':bool(os.environ.get('WSL_DISTRO_NAME')),'container':os.path.exists('/.dockerenv')},indent=2))
