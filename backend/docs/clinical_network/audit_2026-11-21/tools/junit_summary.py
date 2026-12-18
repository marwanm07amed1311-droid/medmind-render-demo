import sys, re, xml.etree.ElementTree as ET
def load(path):
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    res = {}
    for s in suites:
        for case in s.iter("testcase"):
            name = re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "UUID", f"{case.get('classname')}::{case.get('name')}")
            kids = {c.tag for c in case}
            outcome = "error" if "error" in kids else "failed" if "failure" in kids else "skipped" if "skipped" in kids else "passed"
            res[name] = outcome
    tot = {k: sum(1 for v in res.values() if v == k) for k in ("passed", "failed", "error", "skipped")}
    attrs = {k: suites[0].get(k) for k in ("tests", "failures", "errors", "skipped", "time")}
    return res, tot, attrs
for p in sys.argv[1:]:
    r, t, a = load(p); print(p, "cases", len(r), t, "suite attrs", a)
if len(sys.argv) == 3:
    a, _, _ = load(sys.argv[1]); b, _, _ = load(sys.argv[2])
    worse = [k for k in b if b[k] in ("failed", "error") and a.get(k) == "passed"]
    newbad = [k for k in b if b[k] in ("failed", "error") and k not in a]
    better = [k for k in a if a[k] in ("failed", "error") and b.get(k) == "passed"]
    missing = [k for k in a if k not in b]
    print("regressions (passed->fail):", len(worse), worse[:10])
    print("new failing tests:", len(newbad), newbad[:10])
    print("fixed:", len(better), better[:5]); print("removed tests:", len(missing), missing[:5])
