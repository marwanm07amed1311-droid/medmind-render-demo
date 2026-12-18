import json, os, sys
from pathlib import Path
root = Path(sys.argv[1]); os.chdir(root); sys.path[:0] = [str(root), str(root/'agent'), str(root/'tools/test_guard')]
import medmind_test_guard as guard
guard.apply_offline_environment(os.environ, root/'tools/test_guard', root)
guard.activate()
from fastapi import FastAPI
from app.api.clinical_network import clinical_network_routers
from app.api.routers import auth
app = FastAPI(title="MedMind clinical network API (P0.1-P1)", version="2026-11-21")
for r in [auth.router, *clinical_network_routers()]:
    app.include_router(r, prefix="/api/v1")
spec = app.openapi()
out = root / "docs/clinical_network/openapi_clinical_network.json"
old = json.loads(out.read_text())
ops = lambda s: {(m.upper(), p) for p, v in s["paths"].items() for m in v if m in ("get","post","put","patch","delete")}
print("ops before", len(ops(old)), "after", len(ops(spec)))
print("added", sorted(ops(spec) - ops(old))); print("removed", sorted(ops(old) - ops(spec)))
out.write_text(json.dumps(spec, indent=1, ensure_ascii=False, sort_keys=False))
