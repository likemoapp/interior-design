"""Private filesystem objects. All identifiers used in paths originate from UUID fields."""
import hashlib
import io
import json
import os
import tempfile
from pathlib import Path
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT/"apps/web/public/samples"
MANIFEST = json.loads((ROOT/"fixtures/manifest.json").read_text())
ROOMS = MANIFEST["rooms"]
LIMIT = 15_000_000
PIXELS = 24_000_000
OBJECTS = Path(os.environ.get("D01_OBJECTS", ROOT/".runtime/objects")).resolve()

def check_store():
    # A cleanup run is only allowed inside this instance's designated object directory.
    runtime = Path(os.environ.get("D01_RUNTIME", ROOT/".runtime")).resolve()
    if OBJECTS != runtime/"objects" or (runtime/"objects").is_symlink():
        raise RuntimeError("Select the private objects directory belonging to this local runtime.")
    OBJECTS.mkdir(parents=True,mode=0o700,exist_ok=True)
    if OBJECTS.stat().st_uid != os.getuid() or OBJECTS.stat().st_mode & 0o077:
        raise RuntimeError("Object directory must be private to the local user.")

class Problem(Exception):
    def __init__(self, status, reason, current_rev=None):
        self.status, self.reason, self.current_rev = status, reason, current_rev

def check(test, status, reason):
    if not test:
        raise Problem(status, reason)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def atomic(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(tmp.name,path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)

def sample(name):
    data = (SAMPLES/name).read_bytes()
    check(digest(data)==MANIFEST["files"][name],503,"Sample library changed. Restore the bundled fixture.")
    return data

def decode(data, mime, fixture):
    check(len(data)<=LIMIT,413,"Image exceeds the local byte limit.")
    check(digest(data)==fixture["sha256"],422,"Choose the exact authorized sample bytes.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            check(image.format in ("PNG","JPEG","WEBP") and Image.MIME[image.format]==mime,422,"Image signature and declared type differ.")
            check(image.width*image.height<=PIXELS and getattr(image,"n_frames",1)==1,422,"Unsupported decoded image size or animation.")
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            raw_grid=list(image.size)
            orientation=int(image.getexif().get(274,1))
            rgb=ImageOps.exif_transpose(image).convert("RGB")
            check(list(rgb.size)==fixture["grid"],422,"Upright grid differs from the authorized sample.")
            clean=Image.frombytes("RGB",rgb.size,rgb.tobytes())
            output=io.BytesIO()
            clean.save(output,"PNG")
            normalized=output.getvalue()
            return normalized,dict(raw_sha256=digest(data),normalized_sha256=digest(normalized),raw_grid=raw_grid,grid=list(rgb.size),orientation=orientation,mime=mime,status="ready",colour="bundled RGB fixture",pixel_sha256=digest(clean.tobytes()))
    except (OSError,ValueError,Image.DecompressionBombError):
        raise Problem(422,"Image could not be safely decoded.")
