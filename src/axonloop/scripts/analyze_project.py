import json
from axonloop.core.task_manager import scan
print(json.dumps(scan(),indent=2))
