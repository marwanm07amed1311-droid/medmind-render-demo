import os, sys
root=sys.argv[1]; os.chdir(root); sys.path.insert(0, root)
import app.models
from app.db.base import Base
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint, PrimaryKeyConstraint
for tname, cols in (("staff_audit_logs", ("user_id","membership_id")), ("lab_reports", ("diagnostic_attachment_id",))):
    t = Base.metadata.tables[tname]
    for c in t.constraints:
        names = [x.name for x in getattr(c, 'columns', [])]
        txt = str(getattr(c, 'sqltext', '')) if isinstance(c, CheckConstraint) else ''
        if any(col in names for col in cols) or any(col in txt for col in cols):
            print(tname, type(c).__name__, c.name, names or txt[:120])
    for i in t.indexes:
        if any(col in [x.name for x in i.columns] for col in cols):
            print(tname, 'Index', i.name, [x.name for x in i.columns])
