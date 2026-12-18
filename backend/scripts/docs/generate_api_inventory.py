"""Endpoint inventory (docs/API_ENDPOINT_INVENTORY.md) generated from docs/openapi_full.json.

    python -I scripts/docs/generate_full_openapi.py . docs/openapi_full.json
    python -I scripts/docs/generate_api_inventory.py docs/openapi_full.json docs/API_ENDPOINT_INVENTORY.md

Columns are read from the OpenAPI document only (no guessing):
- Token: the `x-medmind-token` extension written by generate_full_openapi.py from each route's
  dependency tree: staff, patient, service, staff or service, staff or patient (FHIR), platform admin, none.
- Tenant: the route takes the X-Tenant-ID header.
- Paging: the query parameters limit/offset or _count/_offset the route declares.
"""
import json
import sys
from collections import Counter

spec = json.load(open(sys.argv[1], encoding="utf-8"))
rows = []
for path, item in sorted(spec["paths"].items()):
    for method, op in item.items():
        if method not in ("get", "post", "put", "patch", "delete"):
            continue
        names = [p["name"] for p in op.get("parameters", [])]
        token = op.get("x-medmind-token", "unknown")
        paging = ",".join(n for n in names if n in ("limit", "offset", "_count", "_offset"))
        rows.append((method.upper(), path, (op.get("tags") or ["-"])[0], token, "yes" if "X-Tenant-ID" in names else "",
                     "yes" if "Idempotency-Key" in names else "", paging, op.get("summary", "")))
counts = Counter(r[3] for r in rows)
lines = [
    "# API endpoint inventory (generated)",
    "",
    f"Generated from `docs/openapi_full.json` by `scripts/docs/generate_api_inventory.py`. {len(rows)} operations.",
    "Token types: " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) + ".",
    "Do not edit by hand; regenerate after route changes. The authoritative schema of every request and",
    "response is the OpenAPI document itself.",
    "",
    "| Method | Path | Tag | Token | X-Tenant-ID | Idempotency-Key | Paging | Summary |",
    "|---|---|---|---|---|---|---|---|",
]
lines += ["| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in rows]
open(sys.argv[2], "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(len(rows), dict(counts))
