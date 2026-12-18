"""Environment variable reference generated from app.core.config.Settings (names, types, defaults).

    python -I scripts/docs/generate_env_reference.py . > /tmp/env_table.md

Secret-typed fields never print a default. A field marked "in .env.example: no" is optional and
uses its code default.
"""
import os
import re
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
os.chdir(root)
sys.path.insert(0, str(root))
for key in list(os.environ):  # document code defaults, not the caller's environment
    if key.isupper() and not key.startswith(("PATH", "HOME", "PYTHON", "LANG", "LC_")):
        os.environ.pop(key, None)

from app.core.config import Settings  # noqa: E402

example = (root / ".env.example").read_text(encoding="utf-8")
in_example = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", example, re.M))
print("| Variable | Type | Code default | In `.env.example` |")
print("|---|---|---|---|")
for name, field in Settings.model_fields.items():
    env = (field.alias or name).upper()
    annotation = (str(field.annotation).replace("typing.", "").replace("<class '", "").replace("'>", "")
                  .replace("pathlib._local.", "").replace("pathlib.", "").replace(" | ", " or "))
    secret = "SecretStr" in annotation
    default = field.default
    if secret:
        shown = "(secret — none)" if default is None else "(secret — set)"
    elif default is None:
        shown = "none"
    else:
        shown = f"`{default}`" if str(default) != "" else "empty"
    print(f"| `{env}` | {annotation} | {shown} | {'yes' if env in in_example else 'no'} |")
