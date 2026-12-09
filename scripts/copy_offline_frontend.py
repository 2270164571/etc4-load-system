"""Copy the required packages from an existing local installation, without changing it."""
import json
from pathlib import Path
import shutil
import sys

source = Path(sys.argv[1]).resolve()
target = Path(__file__).resolve().parents[1] / 'web/node_modules'
pending = ['vue','vue-router','vite','@vitejs/plugin-vue','typescript','vue-tsc']
seen = set()
while pending:
    name = pending.pop()
    if name in seen:
        continue
    seen.add(name)
    folder = source / name
    if not (folder/'package.json').exists():
        continue  # Optional packages for other operating systems are not needed.
    destination = target / name
    if not destination.exists():
        shutil.copytree(folder,destination)
    data = json.loads((folder/'package.json').read_text(encoding='utf-8'))
    pending.extend(data.get('dependencies',{}))
    pending.extend(data.get('optionalDependencies',{}))
print('COPIED',len(seen),'dependency names; local source left unchanged')
