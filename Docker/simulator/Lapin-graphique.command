#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"
mkdir -p sources
if [[ ! -d sources/pynab ]]; then
    snapshot=$(mktemp -d sources/pynab.XXXXXX)
    git -C ../.. archive 6a847d66f35daada99f995881b199d7ff7ffd911 | tar -xf - -C "$snapshot"
    mv "$snapshot" sources/pynab
fi
if [[ ! -d sources/enki ]]; then
    git clone --depth 1 --branch v1.0.1 https://github.com/NaoplayCBI/enki-nabaztag.git sources/enki
fi
printf '%s\n' 'f4a49e5087433e9370b00afd6f5b88a2d84faa914de8dbb10f625cdf0678b337  sources/enki/native/native_adapter.py' | shasum -a 256 -c
docker --context desktop-linux compose -p pynab-ear-simulator up --build -d
exec /usr/local/bin/python3.12 lapin.py
