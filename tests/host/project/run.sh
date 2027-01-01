#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# Tests for tools/bin/mpfs-ada, the launcher for an application in a folder of its own outside the
# repository. In temporary folders outside the repository:
#
#   - after `. export.sh`, `mpfs-ada init` scaffolds a project (app.gpr, src/main.adb, example.conf)
#     whose app.gpr withs mpfs_rts.gpr, mpfs_link.gpr and mpfs_pac.gpr by name and names no folder
#     of the SDK; a second init and an init into a folder with a src/main.adb refuse and change nothing;
#   - `mpfs-ada build` builds the E51 image (soft-float ABI) and `build --hart u54` the U54 image
#     (double-float ABI) into bin-<hart>/ of the project; `mpfs-ada qemu` and `qemu --hart 1` run
#     them under QEMU and both print the line of the template on the console;
#   - the same project in a second folder of another name and length, built with -C DIR, without
#     export.sh (the launcher finds the SDK by its own location and sets GPR_PROJECT_PATH itself),
#     gives the same images byte for byte;
#   - `mpfs-ada mem` reports the sections of the image, `mpfs-ada clean` removes obj-* and bin-*;
#   - the build writes nothing into the repository but its caches in build/ (git status is the
#     same before and after, no partition data of the project in build/partition);
#   - outside a project the commands that need one fail and say so; an unknown command fails.
#
# Skipped without the pinned toolchain (QEMU cases without qemu-system-riscv64). Exits non-zero on
# any failure.
#
# @verifies BLD-004, BLD-005

set -u
export LC_ALL=C
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
LAUNCHER="$ROOT/tools/bin/mpfs-ada"
fails=0

pass () { echo "ok:   $1"; }
fail () { echo "FAIL: $1" >&2; fails=$((fails + 1)); }
skip () { echo "skip: $1"; }
check () { if [ "$1" -eq 0 ]; then pass "$2"; else fail "$2"; fi; }

# The QEMU runs end by their watchdog; the line of the template comes at once.
export QEMU_TIMEOUT="${PROJECT_QEMU_TIMEOUT:-8}"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
case "$work/" in "$ROOT"/*) echo "FAIL: the temporary folder $work is inside the repository" >&2; exit 1 ;; esac

# A shell as a user has it: nothing of the SDK in the environment (./x test host exports ADA_MPFS_SDK).
clean_env=(env -u ADA_MPFS_SDK -u GPR_PROJECT_PATH -u MPFS_RTS_ROOT)
# with_sdk <folder> <command...>: in <folder>, after sourcing export.sh
with_sdk () {
  local dir="$1"; shift
  "${clean_env[@]}" bash -c '. "$1/export.sh" >/dev/null && cd "$2" && shift 2 && "$@"' _ "$ROOT" "$dir" "$@"
}

# -- outside a project, and the commands ---------------------------------------------------------
mkdir -p "$work/empty"
out="$(with_sdk "$work/empty" mpfs-ada build 2>&1)"; rc=$?
[ $rc -ne 0 ] && case "$out" in *"no app.gpr"*) true ;; *) false ;; esac
check $? "build outside a project fails and says that there is no app.gpr"
out="$(with_sdk "$work/empty" mpfs-ada nosuch 2>&1)"; rc=$?
[ $rc -ne 0 ] && case "$out" in *"unknown command 'nosuch'"*) true ;; *) false ;; esac
check $? "an unknown command fails and names itself"
out="$(with_sdk "$work/empty" mpfs-ada help 2>&1)"; rc=$?
ok=$rc
for c in init build clean mem stack qemu "hw run" "hw debug"; do
  case "$out" in *"mpfs-ada $c"*) ;; *) ok=1 ;; esac
done
check $ok "help lists init, build, clean, mem, stack, qemu, hw run and hw debug"
out="$(with_sdk "$work/empty" mpfs-ada -C "$work/nosuch" build 2>&1)"
[ $? -ne 0 ] && case "$out" in *"no such folder"*) true ;; *) false ;; esac
check $? "-C with a missing folder fails"

# -- init ------------------------------------------------------------------------------------------
p1="$work/blinky"
with_sdk "$work" mpfs-ada init "$p1" >/dev/null 2>&1
check $? "init DIR after export.sh"
for f in app.gpr src/main.adb example.conf .gitignore; do
  [ -f "$p1/$f" ]; check $? "init wrote $f"
done
grep -qx 'with "mpfs_rts.gpr";' "$p1/app.gpr" && grep -qx 'with "mpfs_link.gpr";' "$p1/app.gpr" \
  && grep -qx 'with "mpfs_pac.gpr";' "$p1/app.gpr"
check $? "app.gpr withs mpfs_rts.gpr, mpfs_link.gpr and mpfs_pac.gpr by name"
! grep -qF "$ROOT" "$p1"/app.gpr "$p1"/example.conf "$p1"/src/main.adb && ! grep -q '"\.\./' "$p1/app.gpr"
check $? "no file of the project names the folder of the SDK"
grep -q SPDX "$p1"/app.gpr "$p1"/src/main.adb "$p1"/example.conf && r=1 || r=0
check $r "the project files carry no license header of the SDK"
sum_before="$(cd "$p1" && find . -type f | sort | xargs sha256sum)"
with_sdk "$p1" mpfs-ada init >/dev/null 2>&1 && r=1 || r=0
check $r "a second init in the project refuses"
mkdir -p "$work/has_main/src"; echo "-- mine" > "$work/has_main/src/main.adb"
with_sdk "$work" mpfs-ada init "$work/has_main" >/dev/null 2>&1 && r=1 || r=0
[ $r -eq 0 ] && [ "$(cat "$work/has_main/src/main.adb")" = "-- mine" ] && [ ! -e "$work/has_main/app.gpr" ]
check $? "init refuses a folder with a src/main.adb and writes nothing"
[ "$(cd "$p1" && find . -type f | sort | xargs sha256sum)" = "$sum_before" ]
check $? "the refused init changed nothing"

# -- build -----------------------------------------------------------------------------------------
. "$ROOT/tools/mpfs-env.sh"
if ! mpfs_toolchain_on_path >/dev/null 2>&1; then
  skip "build, QEMU and the images: the pinned toolchain is not installed (./x toolchain install gnat)"
  [ $fails -eq 0 ] && { echo "all ok"; exit 0; }
  echo "$fails failure(s)" >&2; exit 1
fi

status_before="$(git -C "$ROOT" status --porcelain 2>/dev/null)"
with_sdk "$p1" mpfs-ada build >"$work/b1.log" 2>&1; rc=$?
[ $rc -ne 0 ] && cat "$work/b1.log" >&2
[ $rc -eq 0 ] && [ -f "$p1/bin-e51/main.elf" ] && grep -q 'mpfs-ada: built bin-e51/main.elf' "$work/b1.log"
check $? "build (the HART of example.conf, e51) gives bin-e51/main.elf"
with_sdk "$p1" mpfs-ada build --hart u54 >"$work/b2.log" 2>&1; rc=$?
[ $rc -ne 0 ] && cat "$work/b2.log" >&2
[ $rc -eq 0 ] && [ -f "$p1/bin-u54/main.elf" ]
check $? "build --hart u54 gives bin-u54/main.elf"
riscv64-elf-readelf -h "$p1/bin-e51/main.elf" 2>/dev/null | grep -q 'soft-float ABI'
check $? "the E51 image has the soft-float ABI"
riscv64-elf-readelf -h "$p1/bin-u54/main.elf" 2>/dev/null | grep -q 'double-float ABI'
check $? "the U54 image has the double-float ABI"
[ -f "$p1/obj-partition/blinky-e51/mpfs_partition.ads" ] && [ -f "$p1/obj-partition/blinky-u54/mpfs_partition.ads" ]
check $? "the partition data are in obj-partition/ of the project"
[ -z "$(find "$ROOT/build/partition" -maxdepth 1 -name 'blinky*' 2>/dev/null)" ]
check $? "no partition data of the project in build/partition of the repository"
[ "$(git -C "$ROOT" status --porcelain 2>/dev/null)" = "$status_before" ]
check $? "the build changed nothing in the repository that git sees"

out="$(with_sdk "$p1" mpfs-ada mem --hart u54 2>&1)"
case "$out" in *"Loaded sections of blinky (u54)"*.text*) true ;; *) false ;; esac
check $? "mem --hart u54 reports the sections of the image"

# -- the same project elsewhere, without export.sh ----------------------------------------------------
p2="$work/a_folder_with_a_much_longer_name/app"
mkdir -p "$p2"
cp -R "$p1/app.gpr" "$p1/example.conf" "$p1/src" "$p2/"
"${clean_env[@]}" "$LAUNCHER" -C "$p2" build >"$work/b3.log" 2>&1 \
  && "${clean_env[@]}" "$LAUNCHER" -C "$p2" build --hart u54 >>"$work/b3.log" 2>&1; rc=$?
[ $rc -ne 0 ] && cat "$work/b3.log" >&2
check $rc "-C DIR without export.sh builds both images (SDK and GPR_PROJECT_PATH from the launcher)"
for h in e51 u54; do
  [ "$(sha256sum < "$p1/bin-$h/main.elf")" = "$(sha256sum < "$p2/bin-$h/main.elf" 2>/dev/null)" ]
  check $? "the $h image does not depend on the folder of the project"
done

# -- QEMU --------------------------------------------------------------------------------------------
if command -v qemu-system-riscv64 >/dev/null 2>&1; then
  out="$(with_sdk "$p1" mpfs-ada qemu 2>&1)"
  case "$out" in *"Hello from Ada on the PolarFire SoC"*) true ;; *) printf '%s\n' "$out" >&2; false ;; esac
  check $? "qemu runs the E51 image, which prints the line of the template"
  out="$(with_sdk "$p1" mpfs-ada qemu --hart 1 2>&1)"
  case "$out" in *"Hello from Ada on the PolarFire SoC"*) true ;; *) printf '%s\n' "$out" >&2; false ;; esac
  check $? "qemu --hart 1 runs the U54 image, which prints the line of the template"
else
  skip "QEMU: qemu-system-riscv64 is not installed"
fi

# -- clean -------------------------------------------------------------------------------------------
with_sdk "$p1" mpfs-ada clean >/dev/null 2>&1 \
  && [ -z "$(find "$p1" -maxdepth 1 \( -name 'obj-*' -o -name 'bin-*' \))" ] && [ -f "$p1/src/main.adb" ]
check $? "clean removes obj-* and bin-* and keeps the sources"

if [ $fails -eq 0 ]; then echo "all ok"; exit 0; fi
echo "$fails failure(s)" >&2
exit 1
