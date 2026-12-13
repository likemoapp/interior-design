"""Restore the authorized local sample library by its committed checksums."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]

def restore(archive):
    manifest = json.loads((root / "fixtures/manifest.json").read_text())
    target = root / "apps/web/public/samples"
    with ZipFile(archive) as bundle:
        verified = {}
        for name, digest in manifest["files"].items():
            data = bundle.read("apps/web/public/samples/" + name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Unexpected bytes for {name}")
            verified[name] = data
    target.mkdir(parents=True, exist_ok=True)
    for name, data in verified.items():
        with NamedTemporaryFile(dir=target, delete=False) as tmp:
            tmp.write(data)
        os.replace(tmp.name, target / name)
    print(f"Restored {len(verified)} verified local samples.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    restore(parser.parse_args().archive)
