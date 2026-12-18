#!/opt/homebrew/bin/bash
# Builds the reference test objects, links them with cc, runs them and checks the signatures.
set -u
cd "$(dirname "$0")"
mkdir -p out
python3 build_test.py out/t.o || exit 1
python3 more_tests.py out || echo "ERROR CASES FAILED"
for name in t fail far; do
  cc out/$name.o -o out/$name || { echo "LINK FAILED: $name"; continue; }
  ./out/$name > out/$name.stdout; status=$?
  codesign -v out/$name && sign=ok || sign=FAILED
  echo "== $name: exit $status, codesign -v $sign, stdout:"
  cat out/$name.stdout
done
