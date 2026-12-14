'''
    Drops and rebuilds the eval collection of one suite from its documents.
    Run: uv run python evals/ingest.py --suite corpus|poison
'''
import common

args, suite = common.setup()

from cortex.settings import settings

# this script deletes a collection: never let it near the real one
assert settings.COLLECTION.startswith("Eval"), f"refusing to touch collection {settings.COLLECTION}"

from cortex.ingestion.ingester import Ingester
from cortex.utils import store as store_module

ALLOWED = {".pdf", ".docx", ".txt", ".md"}

# importing the module created the collection if it was missing; delete it and build a clean one
store_module.store.client.collections.delete(settings.COLLECTION)
store_module.store.close()
store = store_module.Store()
ingester = Ingester(store)

total = 0
for path in sorted(suite["docs"].iterdir()):
    if path.suffix.lower() not in ALLOWED:
        continue
    try:
        n = ingester.ingest(str(path))
        total += n
        print(f"{n:4d} chunks  uploads/{path.name}")
    except Exception as e:
        print(f"FAILED      uploads/{path.name}: {e}")
print(f"{total} chunks in {settings.COLLECTION}")
store.close()
