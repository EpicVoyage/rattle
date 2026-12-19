#!/bin/bash
# M4.1: what Bazel's //bazel:linux_logic gives a proof step, without Bazel.
#   logic-env.sh RATTLE_DIR OUT
# RATTLE_DIR is the repository's rattle/ folder (with ../antt and ../x86-model beside it). It writes
#   OUT/call-table/src   the call table from the model of x86 (bootstrap/steps.sh's write_call_table)
#   OUT/logic.hashes     one line per library, as bazel/logic.bzl writes it (bazel/hash_library.sh)
#   OUT/logic.args       the --logic-hashes and --logic NAME=FOLDER words, one per line, dependencies first
# The libraries are those of the logic() blocks compiler_logic, stated_logic, logic and linux_logic of
# bazel/BUILD.bazel, in that order (each adds to the one before). An //antt:NAME label takes its folder
# from antt/BUILD.bazel; //logic/linux/table is the generated call table.
set -euo pipefail
rattle=$(cd "$1" && pwd)
mkdir -p "$2"
out=$(cd "$2" && pwd)
cd "$rattle"
export LC_ALL=C

# write_call_table and model_header/model_body, from upstream's steps.sh (nothing else of it runs).
eval "$(sed -n '/^model_header() {/,/^}/p; /^model_body() {/,/^}/p; /^write_call_table() {/,/^}/p' bootstrap/steps.sh)"
rm -rf "$out/call-table" "$out/HEADERS"
X86_MODEL=${X86_MODEL:-../x86-model} write_call_table "$out/call-table/src"

antt_folder() {
  grep -A3 'antt_own_library(' antt/BUILD.bazel | grep -o 'name = "[^"]*"\|folder = "[^"]*"' | paste - - |
    sed -E 's/name = "([^"]*)"\tfolder = "([^"]*)"/\1 \2/' | awk -v n="$1" '$1 == n { print "antt/" $2 }'
}

: > "$out/logic.hashes"
echo "--logic-hashes" > "$out/logic.args"
echo "$out/logic.hashes" >> "$out/logic.args"
for set in compiler_logic stated_logic logic linux_logic; do
  sed -En "/^    name = \"$set\",/,/^\)/ { s|.*\"//([^\"]*)\": \"([^\"]*)\".*|\1 \2|p }" bazel/BUILD.bazel
done | while read -r label name; do
  case $label in
    antt:*) folder=$(antt_folder "${label#antt:}") ;;
    logic/linux/table) folder=$out/call-table ;;
    *) folder=$label ;;
  esac
  [ -n "$folder" ] && [ -d "$folder/src" ] || { echo "error: no src/ for $label ($name)" >&2; exit 1; }
  files=$(find -L "$folder/src" -name '*.antt' -printf '%P\n' | sort)
  bash bazel/hash_library.sh "$name" "$folder/src" $files >> "$out/logic.hashes"
  case $folder in /*) abs=$folder ;; *) abs=$rattle/$folder ;; esac
  printf -- '--logic\n%s=%s/src\n' "$name" "$abs" >> "$out/logic.args"
done
echo "$(wc -l < "$out/logic.hashes") libraries" >&2
