#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# Tests for the emitters of the configuration generator (`mpfs_gen gen`, config/gen/mpfs_gen/emit,
# config/README.md, "Emitted files"):
#
#   - test_gen.py: the four reference systems give the same files in two runs, byte for byte; --check
#     accepts them and refuses a changed or a missing file; system.json holds the check input of
#     tools/pmp_check with every key and value of it, and the checker gives the same verdict on both;
#     the hash stamps (the SHA-256 of the XML and of system.yaml, System_Hash the SHA-256 of system.json);
#     the windows of mpfs_partition.defsyms are those of the derived system; MPFS_Partition of every
#     partition compiles (-gnatc, warnings and style are errors) with the light runtime of the E51 and of the
#     U54; partition.ld links an object with the list of its partition, _start at the origin of the code
#     window, and refuses the list of another partition; MPFS_Config, MPFS_System_Map, Boot_Table and
#     Readback_Table compile with both runtimes, the static checks of the map fail on broken values, the boot
#     table, the read-back table, hw/hw_init.json and the report against system.json and the XML.
#
# Needs the pinned toolchain (./x toolchain install), the merged SVD, PyYAML and jsonschema. Builds
# tools/pmp_check and the light runtimes of the E51 and the U54 if they are missing. Exits non-zero on any
# failure.
#
# @verifies GEN-020, GEN-021, GEN-022, GEN-023, GEN-024, GEN-025, GEN-026, GEN-027

set -u
export LC_ALL=C
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
HERE="$ROOT/tests/host/gen"

. "$ROOT/tools/mpfs-env.sh"
mpfs_find_python
if ! mpfs_toolchain_on_path >/dev/null 2>&1; then
  echo "FAIL: the pinned toolchain is not installed (./x toolchain install)" >&2
  exit 1
fi

log="$(mktemp)"
trap 'rm -f "$log"' EXIT
echo "-- build tools/pmp_check and the light runtimes"
gprbuild -q -p -P "$ROOT/tools/pmp_check/pmp_check.gpr" >"$log" 2>&1 \
  || { cat "$log" >&2; echo "FAIL: tools/pmp_check does not build" >&2; exit 1; }
for hart in e51 u54; do
  bash "$ROOT/crates/mpfs_rts/gen_runtime.sh" light "$hart" 1 m >"$log" 2>&1 \
    || { cat "$log" >&2; echo "FAIL: gen_runtime.sh light $hart 1 m" >&2; exit 1; }
done

echo "-- test_gen.py"
PMP_CHECK="$ROOT/build/pmp_check/pmp_check" RTS="$ROOT/build/rts" "$MPFS_PYTHON" -I "$HERE/test_gen.py" \
  || { echo "FAIL: test_gen.py" >&2; exit 1; }
echo "all ok"
