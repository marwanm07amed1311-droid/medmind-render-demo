"""Render the clinical-network upgrade/downgrade SQL offline (no database connection)."""
import io, os, sys
root = sys.argv[1]; os.chdir(root); sys.path.insert(0, root)
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
script = ScriptDirectory.from_config(Config("alembic.ini"))
chain = ["h2c4e6a8b0d1", "i3d5f7b9c1e2", "j4e6a8c0d2f3", "k5f7b9d1e3a4", "m6a8c0e2f4b5", "n7b9d1f3a5c6", "o8c0e2a4b6d7"]
def render(direction):
    buf = io.StringIO()
    ctx = MigrationContext.configure(dialect_name="mssql", opts={"as_sql": True, "output_buffer": buf, "literal_binds": True})
    with Operations.context(ctx):
        revs = chain if direction == "upgrade" else list(reversed(chain))
        for rev in revs:
            mod = script.get_revision(rev).module
            buf.write(f"-- Running {direction} {rev}\n\n")
            getattr(mod, direction)()
    return buf.getvalue()
out = os.path.join(root, "docs/clinical_network/sql")
open(os.path.join(out, sys.argv[2]), "w").write(render("upgrade"))
open(os.path.join(out, sys.argv[3]), "w").write(render("downgrade"))
