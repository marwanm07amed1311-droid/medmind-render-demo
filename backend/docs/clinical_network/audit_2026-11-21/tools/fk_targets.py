import os, sys
root=sys.argv[1]; os.chdir(root); sys.path.insert(0, root)
import app.models
from app.db.base import Base
from sqlalchemy import ForeignKeyConstraint, UniqueConstraint, PrimaryKeyConstraint
bad=[]; order=[]; n=0
for t in Base.metadata.tables.values():
    for c in t.constraints:
        if not isinstance(c, ForeignKeyConstraint): continue
        n+=1
        target=c.elements[0].column.table
        cols=[e.column.name for e in c.elements]
        keys=[]
        for k in target.constraints:
            if isinstance(k,(UniqueConstraint,PrimaryKeyConstraint)): keys.append([x.name for x in k.columns])
        for i in target.indexes:
            if i.unique and i.dialect_options['mssql'].get('where') is None: keys.append([x.name for x in i.columns])
        if cols in keys: continue
        if any(set(cols)==set(k) for k in keys): order.append((t.name,c.name,target.name,cols)); continue
        bad.append((t.name,c.name,target.name,cols,keys))
print('fks',n,'no matching key',len(bad),'order-only',len(order))
for b in bad: print('BAD',b)
for o in order: print('ORDER',o)
