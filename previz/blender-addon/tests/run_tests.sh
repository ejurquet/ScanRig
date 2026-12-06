#!/usr/bin/env bash
# Run the ScanRig add-on end-to-end tests in Blender (no UI).
#
# Usage: tests/run_tests.sh
# The Blender executable can be set with the BLENDER environment variable.

set -u

if [ -z "${BLENDER:-}" ]; then
    if [ -x /Applications/Blender.app/Contents/MacOS/Blender ]; then
        BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
    else
        BLENDER=blender
    fi
fi

TEST_SCRIPT="$(cd "$(dirname "$0")" && pwd)/test_render.py"
OUT_ROOT="$(mktemp -d -t scanrig_tests)"
echo "Blender: $("$BLENDER" -b --factory-startup --version 2>/dev/null | head -1)"
echo "Outputs: $OUT_ROOT"

failed=0
# shape mode format
for case in "S AP PNG" "I A PNG" "U A PNG" "T ORBIT PNG" "T SPIRAL PNG" "T SPHERE PNG" "T RANDOM PNG" "T CUSTOM PNG" \
            "S A OPEN_EXR" "T SPHERE OPEN_EXR" "I A PNG16"; do
    set -- $case
    log="$OUT_ROOT/$1_$2_$3.log"
    if "$BLENDER" -b --factory-startup --python-exit-code 1 \
        --python "$TEST_SCRIPT" -- "$1" "$2" "$3" "$OUT_ROOT/$1_$2_$3" > "$log" 2>&1; then
        grep "PASSED" "$log"
    else
        echo "FAILED: shape=$1 mode=$2 format=$3 (log: $log)"
        grep -A3 "AssertionError\|Error" "$log" | head -20
        failed=1
    fi
done

exit $failed
