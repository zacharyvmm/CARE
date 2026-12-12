"""Build a self-contained review archive from the committed tree."""

import hashlib
import io
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def build() -> Path:
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    paths = ["LICENSE", "README.md", "pyproject.toml", "care", "tests", "experiments"]
    archive = subprocess.check_output(["git", "archive", "--format=zip", revision, *paths], cwd=ROOT)
    destination = ROOT / "dist" / f"CARE-{revision[:12]}.zip"
    destination.parent.mkdir(exist_ok=True)
    checksums = []
    with ZipFile(io.BytesIO(archive)) as source, ZipFile(destination, "w") as output:
        for name in sorted(source.namelist()):
            if name.endswith("/") or name.endswith(".gitignore") or name == "experiments/package.py":
                continue
            data = source.read(name)
            if name == "README.md":
                introduction = data.decode().split("\n---\n", 1)[0]
                data = f"{introduction}\nSource revision `{revision}`. Verify with `sha256sum -c SHA256SUMS`.\n".encode()
            checksums.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
            output.writestr(ZipInfo(f"CARE/{name}"), data, compress_type=ZIP_DEFLATED)
        output.writestr(ZipInfo("CARE/SHA256SUMS"), "".join(checksums))
    return destination


if __name__ == "__main__":
    print(build())
