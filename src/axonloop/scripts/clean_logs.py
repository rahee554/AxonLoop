import argparse,json
from axonloop.scripts.quality import clean_logs
p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');a=p.parse_args();print(json.dumps(clean_logs(a.apply),indent=2))
