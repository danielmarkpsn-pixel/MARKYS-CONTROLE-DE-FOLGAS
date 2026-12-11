#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p frontend/emulator/data/cores
cd "$tmp"
npm pack --ignore-scripts @emulatorjs/emulatorjs@4.2.3
npm pack --ignore-scripts @emulatorjs/core-snes9x@4.2.3
mkdir base core
tar -xzf emulatorjs-emulatorjs-4.2.3.tgz -C base
tar -xzf emulatorjs-core-snes9x-4.2.3.tgz -C core
cd "$OLDPWD"
cp -a "$tmp/base/package/data/." frontend/emulator/data/
find "$tmp/core/package" -type f \( -name '*.data' -o -name '*.wasm' -o -name '*.js' \) -exec cp {} frontend/emulator/data/cores/ \;
test -f frontend/emulator/data/loader.js
test -n "$(find frontend/emulator/data/cores -name '*snes9x*' -print -quit)"
