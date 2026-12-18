"""Generate the FULL application OpenAPI offline. torch / sentence_transformers are not installed in
the audit sandbox; they are stubbed here ONLY to import app.main for route metadata. Nothing runs:
no lifespan, no model load, no database connection."""
import json, os, sys, types
from pathlib import Path
root = Path(sys.argv[1]); out = Path(sys.argv[2])
os.chdir(root); sys.path[:0] = [str(root), str(root / "agent"), str(root / "tools/test_guard")]
import medmind_test_guard as guard
guard.apply_offline_environment(os.environ, root / "tools/test_guard", root)
guard.activate()
for name in ("torch", "sentence_transformers"):
    if name not in sys.modules:
        stub = types.ModuleType(name)
        stub.__getattr__ = lambda attr: type(attr, (), {})  # any attribute is an inert class
        sys.modules[name] = stub
from app.main import app  # noqa: E402

STAFF = ("get_current_staff", "require_permission.", "require_staff_roles.", "get_authorized_staff", "_mfa_enrollment_staff")
SERVICE = ("app.security.service_auth.", "app.security.booking_auth.", "require_conversation_credentials")


def _routes():
    for route in app.routes:
        if type(route).__name__ == "_IncludedRouter":
            yield from route.effective_route_contexts()
        elif hasattr(route, "dependant"):
            yield route


def _calls(dependant, acc):
    for dep in dependant.dependencies:
        if dep.call is not None:
            acc.add(f"{getattr(dep.call, '__module__', '')}.{getattr(dep.call, '__qualname__', repr(dep.call))}")
        _calls(dep, acc)
    return acc


def _token(calls):
    """Who must call the route, read from its dependency tree (not from its path)."""
    joined = " ".join(calls)
    if "get_fhir_actor" in joined:
        return "staff or patient"
    if "get_current_patient" in joined:
        return "patient"
    if "require_platform_admin" in joined:
        return "platform admin"
    staff = any(marker in joined for marker in STAFF)
    service = any(marker in joined for marker in SERVICE)
    if staff and service:
        return "staff or service"
    if staff or service:
        return "staff" if staff else "service"
    # The bearer scheme alone: the route decodes the staff token itself (e.g. /auth/logout).
    return "staff (token decoded in route)" if "fastapi.security.http." in joined else "none"


tokens = {}
for route in _routes():
    for method in route.methods or ():
        tokens[(method.lower(), route.path_format)] = _token(_calls(route.dependant, set()))

spec = app.openapi()
for path, item in spec["paths"].items():
    for method, operation in item.items():
        if isinstance(operation, dict) and (method, path) in tokens:
            operation["x-medmind-token"] = tokens[(method, path)]
out.write_text(json.dumps(spec, indent=1, ensure_ascii=False))
ops = [(m.upper(), p) for p, v in spec["paths"].items() for m in v if m in ("get", "post", "put", "patch", "delete")]
print("operations", len(ops), "paths", len(spec["paths"]))
