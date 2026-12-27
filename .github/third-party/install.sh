#!/usr/bin/env bash
# Puts this checkout's pubfleet, and what it was tested with, on the Python on PATH, for
# third-party.yml. Everything comes from tests/requirements.lock, as wheels, by hash:
# nothing the pull request brings is installed, and no package's setup runs.
set -euo pipefail

here=$(cd "$(dirname "$0")/../.." && pwd)
python -m pip install --quiet --only-binary ':all:' --require-hashes -r "$here/tests/requirements.lock"
echo "$here/src" > "$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')/pubfleet-checkout.pth"
