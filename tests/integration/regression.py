"""Optional local byte-for-byte regression check on the same scan and backend."""
import hashlib
import json
import os
from pathlib import Path


def compare(labels, lobes, mesh, surface, regions):
    path = os.getenv("LUNG_REFERENCE")
    if not path:
        return
    reference = Path(path)
    items = dict(labels=labels, lobes=lobes, mesh=mesh, surface=surface, regions=regions)
    current = {key: hashlib.sha256(data).hexdigest() for key, data in items.items()}
    if not reference.exists():
        with reference.open("x") as stream:
            json.dump(current, stream, indent=2)
        print("Created local reference", reference)
        return
    expected = json.loads(reference.read_text())
    changed = [key for key, value in current.items() if expected.get(key) != value]
    if changed:
        raise AssertionError("Reconstruction changed: " + ", ".join(changed))
    print("Both label volumes and all three GLBs match the local reference")
