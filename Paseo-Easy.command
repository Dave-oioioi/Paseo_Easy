#!/bin/sh
set -eu
cd "$(dirname "$0")"

if [ "$#" -eq 0 ]; then
    set -- --mode wizard
fi

for python in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 python; do
    if "$python" -B -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
        exec "$python" -B -X utf8 -m engine "$@"
    fi
done
echo "需要 Python 3.11 或更高版本。请检查 python3 --version。" >&2
exit 2
