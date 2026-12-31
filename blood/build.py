"""
Builds the Blood engine to WebAssembly and puts it in the dashboard.

    python blood/build.py           # writes blood/solver.wasm and the copy inside dashboard.html
    python blood/build.py --check   # builds again and fails if either committed copy differs

Needs Blood 0.0.28 (workspace.blood pins it), clang 16+ and wasm-ld. Set BLOOD to the compiler's
path if it isn't on PATH or in ~/.blood/bin. The committed file was built with clang 23.1.5;
another clang can produce different bytes from the same sources.
"""
import base64
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WASM = HERE / "solver.wasm"
STAMP = HERE / "solver.wasm.sources"
PAGE = HERE.parent / "dashboard.html"
LINE = re.compile(r'^const BLOOD_WASM = "([A-Za-z0-9+/=]*)";$', re.M)


def sources():
    """The files that decide what the engine does, and so what solver.wasm must be built from."""
    return sorted(p for p in HERE.rglob("*.blood") if not p.name.endswith("_tests.blood"))


def stamp(wasm: bytes) -> str:
    """Hashes of the sources and the wasm built from them, checkable without a Blood compiler."""
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(HERE).as_posix()}" for p in sources()]
    lines.append(f"{hashlib.sha256(wasm).hexdigest()}  {WASM.name}")
    return "\n".join(lines) + "\n"


def embedded() -> bytes:
    return base64.b64decode(LINE.search(PAGE.read_text(encoding="utf-8")).group(1))


def build() -> bytes:
    blood = os.environ.get("BLOOD") or shutil.which("blood") or str(Path.home() / ".blood/bin/blood")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "solver.wasm"
        # --opt 1: as fast here as 2 or 3, which Blood warns some clang versions miscompile.
        subprocess.run([blood, "build", "web", "--target", "wasm32-unknown-unknown", "--emit", "cdylib",
                        "--opt", "1", "-o", str(out)], cwd=HERE, check=True)
        return out.read_bytes()


def main():
    wasm = build()
    if "--check" in sys.argv[1:]:
        stale = [name for name, same in ((WASM.name, WASM.read_bytes() == wasm),
                                         (PAGE.name, embedded() == wasm),
                                         (STAMP.name, STAMP.read_text() == stamp(wasm))) if not same]
        if stale:
            sys.exit(f"Out of date: {', '.join(stale)}. Run: python blood/build.py")
        print(f"solver.wasm ({len(wasm):,} bytes) matches the sources and the dashboard.")
        return
    WASM.write_bytes(wasm)
    STAMP.write_text(stamp(wasm))
    page = PAGE.read_text(encoding="utf-8")
    line = f'const BLOOD_WASM = "{base64.b64encode(wasm).decode()}";'
    PAGE.write_text(LINE.sub(lambda _: line, page, count=1), encoding="utf-8")
    print(f"Wrote {len(wasm):,} bytes to solver.wasm and dashboard.html.")


if __name__ == "__main__":
    main()
