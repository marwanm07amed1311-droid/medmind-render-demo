import os, sys, json, collections
from pathlib import Path
root = Path(sys.argv[1]); os.chdir(root); sys.path[:0] = [str(root), str(root/'agent'), str(root/'tools/test_guard')]
import medmind_test_guard as guard
guard.apply_offline_environment(os.environ, root/'tools/test_guard', root)
guard.activate()
from app.api.clinical_network import clinical_network_routers
import collections
c=collections.Counter(); n=0
for r in clinical_network_routers():
    for rt in r.routes:
        for m in (getattr(rt,'methods',None) or []):
            if m in ('GET','POST','PUT','PATCH','DELETE'): n+=1; c[(r.prefix or rt.path).split('/')[1] if (r.prefix or rt.path) else '']+=1
print('registry ops',n); print(c)
from app.api.routers import auth
a=[(m,rt.path) for rt in auth.router.routes for m in rt.methods]; print('auth ops',len(a),a)
