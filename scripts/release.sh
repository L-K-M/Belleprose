#!/usr/bin/env bash
# Usage: scripts/release.sh X.Y.Z [--push] or scripts/release.sh --check
set -euo pipefail
cd "$(dirname "$0")/.."
export RELEASE_APP_NAME=Belleprose RELEASE_KIND=python
export RELEASE_VERSION_FILE=belleprose/__init__.py
export RELEASE_POST_BUMP='python3 scripts/update-version "$RELEASE_NEW_VERSION"'
export RELEASE_CI_NOTE='GitHub Actions tests, signs and publishes the Linux packages and update feeds.'
exec "${LKM_RELEASE_BIN:-lkm-release}" "$@"
