#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")"
export ANTT=${ANTT:-../../../build/cargo-mac/release/antt}
python3 -B masks.py
python3 -B compare.py
