import sys, os
sys.path.insert(0, sys.argv[1]); os.chdir(sys.argv[1])
import app.models  # noqa
from app.db.base import Base
print(len(Base.metadata.tables))
print("\n".join(sorted(Base.metadata.tables)))
