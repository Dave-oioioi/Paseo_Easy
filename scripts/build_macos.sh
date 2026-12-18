#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ "$(uname -s)" != Darwin ]; then
    echo "请在 macOS 上构建 Paseo-Easy.app。" >&2
    exit 2
fi
python3 -B -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
    echo "需要 Python 3.11 或更高版本。" >&2
    exit 2
}
python3 -B -m unittest discover -s tests -v
python3 -B -m PyInstaller --clean Paseo-Easy.spec
app=dist/Paseo-Easy.app/Contents
test -x "$app/MacOS/Paseo-Easy"
for file in engine/ui/wizard.html codex/AGENTS.template.md paseo/managed.json paseo/legacy.json; do
    test -s "$app/Resources/$file"
done
python3 -B - "$app/MacOS/Paseo-Easy" <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as folder:
    home = Path(folder).resolve()
    (home / ".codex").mkdir()
    (home / ".paseo").mkdir()
    (home / ".paseo/config.json").write_text('{"version":1}', encoding="utf-8")
    env = dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"),
               PASEO_HOME=str(home / ".paseo"))
    subprocess.run([sys.argv[1], "--offline", "--json"], env=env, check=True,
                   stdout=subprocess.DEVNULL, timeout=30)
    reports = home / "Library/Application Support/PaseoEasy/reports"
    report, = reports.glob("*.json")
    result = json.loads(report.read_bytes())
    if result["audit"]["paseo"].get("profiles_target") != 8 or result["written"]:
        raise SystemExit("应用离线检查失败，请核对打包资源。")
PY
echo "已构建 dist/Paseo-Easy.app"
