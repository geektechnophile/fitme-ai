"""Build stand-in shared libraries so `import bpy` works on a machine without a display.

The pip `bpy` wheel is linked against X11 and GL libraries that a headless server doesn't have.
The loader wants the files to exist and the symbols to resolve, so empty stand-ins with the right
soname and a dummy body per symbol are enough for imports and Cycles-on-CPU work (nothing calls
GL while rendering on the processor). Never name a stand-in so it could be mistaken for a
numerics stack: names starting `cu`, `hip` or `ze` would make programs believe there's a GPU.

Usage: `python tools/make_stubs.py [folder]` (default `~/stubs`), then run Python with
`LD_LIBRARY_PATH=<folder>`.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

STUB = "int __fitme_stub;\n"
SYMBOL = "void *{name}(void) {{ return 0; }}\n"


def bpy_root() -> Path | None:
    spec = importlib.util.find_spec("bpy")
    return Path(spec.origin).parent if spec and spec.origin else None


def not_found(elf: Path) -> list[str]:
    out = subprocess.run(["ldd", str(elf)], capture_output=True, text=True).stdout
    return [m.group(1) for line in out.splitlines()
            if (m := re.search(r"(\S+) => not found", line))]


def build(names: dict[str, list[str]], folder: Path) -> None:
    """One stand-in per library name, each defining its dummy symbols."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, symbols in sorted(names.items()):
        if name.lower().startswith(("cu", "hip", "ze")):
            print(f"refusing to stub {name}: it could be mistaken for a GPU library")
            continue
        source = folder / (name + ".c")
        source.write_text(STUB + "".join(SYMBOL.format(name=s) for s in sorted(set(symbols))))
        r = subprocess.run(["gcc", "-shared", "-fPIC", "-o", str(folder / name),
                            f"-Wl,-soname,{name}", str(source)], capture_output=True, text=True)
        if r.returncode:
            print(f"could not build {name}: {r.stderr.strip()}")


def try_import(folder: Path) -> str | None:
    """None when bpy imports; otherwise the loader's complaint."""
    import os

    env = os.environ | {"LD_LIBRARY_PATH": str(folder)}
    r = subprocess.run([sys.executable, "-c", "import bpy; print(bpy.app.version_string)"],
                       capture_output=True, text=True, env=env)
    return None if r.returncode == 0 else (r.stderr or r.stdout).strip()


def main(argv: list[str]) -> int:
    folder = Path(argv[1] if len(argv) > 1 else Path.home() / "stubs")
    root = bpy_root()
    if root is None:
        print("bpy is not installed in this Python")
        return 1
    local = {p.name for p in root.rglob("*")}  # real files the loader finds on its own
    wanted: dict[str, list[str]] = {}
    for so in sorted(root.rglob("*.so")):
        for lib in not_found(so):
            if lib not in local:
                wanted.setdefault(lib, [])
    build(wanted, folder)
    # the loader resolves symbols at load time: give each complaint a dummy body
    for _ in range(200):
        error = try_import(folder)
        if error is None:
            break
        m = re.search(r"undefined symbol: (\w+)", error)
        name = re.search(r"(\S+\.so[\w.]*)", error)
        if not m:
            if not name:
                print(error[-400:])
                return 1
            lib = Path(name.group(1)).name
            if lib not in local:
                wanted.setdefault(lib, [])
                build(wanted, folder)
            continue
        symbol = m.group(1)
        give = ("libGL.so.1" if symbol.startswith(("gl", "_gl", "__gl", "GL")) else
                "libX11.so.6" if symbol.startswith(("X", "_X")) else
                sorted(wanted)[0] if wanted else "libGL.so.1")
        wanted.setdefault(give, []).append(symbol)
        build(wanted, folder)
    else:
        print("gave up after 200 symbols")
        return 1
    print(f"stand-ins in {folder}: {' '.join(sorted(wanted))}")
    print(f"run python with LD_LIBRARY_PATH={folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
