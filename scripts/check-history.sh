#!/usr/bin/env bash
# Build and check the history fork without publishing or deploying it.
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -f Dockerfile.history --build-arg FORK_REVISION="$(git rev-parse HEAD)" -t square-hub/ma-history:candidate .
docker build -f Dockerfile.history-test -t square-hub/ma-history:test .
docker run --rm -v "$PWD:/src" square-hub/ma-history:test python -m pytest --confcutdir=tests/controllers/music tests/controllers/music/test_provider_history.py -q -o addopts=
docker run --rm -v "$PWD:/src" square-hub/ma-history:test sh -c 'git config --global --add safe.directory /src && pre-commit run --all-files'
