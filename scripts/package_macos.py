"""Build a portable macOS ZIP on Windows or Mac with pinned standalone CPython."""
import hashlib
from pathlib import Path
import plistlib
import struct
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
CACHE = ROOT / "build/macos"
RELEASE = "20261215"
SOURCE = f"https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}"
RUNTIMES = {
    "aarch64": "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255",
    "x86_64": "c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995",
}
LAUNCH = b"""#!/bin/sh
set -eu
cd "$(/usr/bin/dirname "$0")/../Resources"
case "$(/usr/bin/uname -m)" in
    arm64) arch=aarch64 ;;
    x86_64) arch=x86_64 ;;
    *) exit 2 ;;
esac
exec "./$arch/bin/python3.12" -I -S -B -X utf8 -c '
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from engine.__main__ import main
raise SystemExit(main(["--mode", "wizard"]))
'
"""


def fetch(arch, suffix, expected):
    name = f"cpython-3.12.16+{RELEASE}-{arch}-apple-darwin-{suffix}"
    path = CACHE / name
    if path.exists():
        data = path.read_bytes()
    else:
        with urllib.request.urlopen(f"{SOURCE}/{name}", timeout=90) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA256 mismatch for {name}")
    if not path.exists():
        path.write_bytes(data)
    return path


def put(app, name, data, executable=False):
    item = zipfile.ZipInfo("Paseo-Easy.app/Contents/" + name)
    item.create_system = 3
    item.external_attr = (0o100755 if executable else 0o100644) << 16
    app.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)


def runtime(app, arch, digest):
    path = fetch(arch, "install_only_stripped.tar.gz", digest)
    with tarfile.open(path) as archive:
        for member in archive:
            if not member.isfile():
                continue
            name = member.name.removeprefix("python/")
            library = name.removeprefix("lib/python3.12/")
            if name != "bin/python3.12":
                if library == name or library.startswith(("site-packages/", "ensurepip/",
                        "idlelib/", "tkinter/", "lib-dynload/_tkinter.", "config-")):
                    continue
                if not library.endswith((".py", ".so", ".txt")):
                    continue
            binary = name == "bin/python3.12" or name.endswith(".so")
            data = archive.extractfile(member).read()
            if binary and struct.unpack_from("<II", data) != (0xfeedfacf,
                    0x100000c if arch == "aarch64" else 0x1000007):
                raise ValueError(f"Unexpected architecture in {name}")
            put(app, f"Resources/{arch}/{name}", data, binary)


def icon():
    ico = (ROOT / "assets/icon.ico").read_bytes()
    chunks = []
    for i in range(struct.unpack_from("<H", ico, 4)[0]):
        width, size, offset = struct.unpack_from("<B7xII", ico, 6 + 16*i)
        kind = {16: b"icp4", 32: b"icp5", 128: b"ic07"}.get(width)
        if kind:
            chunks.append(struct.pack(">4sI", kind, size + 8) + ico[offset:offset+size])
    data = b"".join(chunks)
    return struct.pack(">4sI", b"icns", len(data) + 8) + data


def build():
    CACHE.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(parents=True, exist_ok=True)
    output = DIST / "Paseo-Easy-macOS.zip"
    metadata = dict(CFBundleIdentifier="com.paseoeasy.wizard", CFBundleExecutable="Paseo-Easy",
                    CFBundleName="Paseo Easy", CFBundlePackageType="APPL", CFBundleVersion="1",
                    CFBundleShortVersionString="1.0.0", CFBundleIconFile="icon.icns",
                    LSMinimumSystemVersion="11.0", LSUIElement=True)
    with tempfile.TemporaryDirectory(dir=DIST) as tmp:
        path = Path(tmp) / output.name
        with zipfile.ZipFile(path, "w") as app:
            put(app, "Info.plist", plistlib.dumps(metadata))
            put(app, "MacOS/Paseo-Easy", LAUNCH, True)
            put(app, "Resources/icon.icns", icon())
            for name in ("LICENSE", "engine/ui/wizard.html", "codex/AGENTS.template.md",
                         "paseo/managed.json", "paseo/legacy.json",
                         *(f"engine/{m}.py" for m in ("__init__", "__main__", "codex", "paseo",
                                                       "plan", "probe", "storage", "wizard"))):
                put(app, "Resources/" + name, (ROOT / name).read_bytes())
            for arch, digest in RUNTIMES.items():
                runtime(app, arch, digest)
            # The install-only archives omit the third-party license directory.
            full = fetch("aarch64", "pgo+lto-full.tar.zst",
                         "048c169011966390a1532ff083434b22a8e2fbbf8d70d8a315f4ed1b65152ba2")
            subprocess.run(["tar", "-xf", str(full), "-C", tmp, "python/licenses"], check=True)
            licenses = Path(tmp) / "python/licenses"
            for file in sorted(licenses.iterdir()):
                put(app, "Resources/licenses/" + file.name, file.read_bytes())
            put(app, "Resources/licenses/runtime.txt",
                f"CPython 3.12.16 from {SOURCE}\nRuntime subset without pip and Tk.\n".encode())
        with zipfile.ZipFile(path) as app:
            if app.testzip():
                raise ValueError("Invalid ZIP")
        path.replace(output)
    print(output, hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    build()
