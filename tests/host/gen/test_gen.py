# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @verifies GEN-020, GEN-021
"""`mpfs_gen gen`: the files of the four reference systems (config/README.md, "Emitted files").

Each system is generated through the command line, as a build does, with a fixed version stamp, into a
temporary directory. The compile and the link need the cross toolchain on PATH and the light runtimes in RTS
(run.sh builds them); the checker is PMP_CHECK."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path[:0] = [str(HERE.parent / "gen_ada"), str(ROOT / "config" / "gen"), str(ROOT / "tools")]

from gen_ada import svdread
from harness import case, finish
from mpfs_gen import derive, system_json, xml_reader, yaml_reader

SVD = svdread.ensure(ROOT)
BLOCKS = xml_reader.svd_blocks(SVD)
SYSTEMS = ROOT / "systems"
REFERENCE = ("amp_a", "amp_b", "amp_c", "amp_d")
CHECKER = Path(os.environ.get("PMP_CHECK", ROOT / "build" / "pmp_check" / "pmp_check"))
RTS = Path(os.environ.get("RTS", ROOT / "build" / "rts"))
VERSION = "test-version"
TMP = Path(tempfile.mkdtemp())
GEN = [sys.executable, "-I", str(ROOT / "config" / "gen" / "mpfs_gen"), "gen", "--svd", str(SVD),
       "--generator-version", VERSION]


def gen(name, out, *extra):
    return subprocess.run([*GEN, *extra, "--out", str(out), str(SYSTEMS / name / "system.yaml")],
                          capture_output=True, text=True, check=False)


def files(directory):
    return {str(p.relative_to(directory)): p.read_bytes() for p in sorted(directory.rglob("*")) if p.is_file()}


def derived(name):
    path = SYSTEMS / name / "system.yaml"
    system = yaml_reader.read(path)
    config = xml_reader.read(derive.xml_of(system, path), SVD)
    return system, config, derive.derive(system, config, SVD, strict=False)


OUT = {}
for _name in REFERENCE:
    _run = gen(_name, TMP / _name)
    assert _run.returncode == 0, (_name, _run.stdout, _run.stderr)
    OUT[_name] = TMP / _name


def contains(big, small, where="$"):
    """<big> holds every key of <small> with the same value, recursively; lists have the same length."""
    if isinstance(small, dict):
        assert isinstance(big, dict), where
        for key, value in small.items():
            assert key in big, f"{where}.{key} is missing"
            contains(big[key], value, f"{where}.{key}")
    elif isinstance(small, list):
        assert isinstance(big, list) and len(big) == len(small), where
        for i, (b, s) in enumerate(zip(big, small)):
            contains(b, s, f"{where}[{i}]")
    else:
        assert big == small, f"{where}: {big!r} != {small!r}"


def constant(ads, name):
    m = re.search(rf"^   {name}\s+: constant (?:String )?:=\s*\n?\s*\"?([^\";]+)\"?;", ads, re.MULTILINE)
    assert m, name
    return m.group(1).strip()


def defsyms(path):
    return dict(line.split("=", 1) for line in path.read_text().splitlines() if line and not line.startswith("#"))


@case("the reference systems: system.json and, per partition, mpfs_partition.ads, mpfs_partition.defsyms and "
      "partition.ld; two runs give the same bytes")
def _():
    for name in REFERENCE:
        system, _, _ = derived(name)
        expected = {"system.json"} | {f"{p.name}/{f}" for p in system.partitions
                                       for f in ("mpfs_partition.ads", "mpfs_partition.defsyms", "partition.ld")}
        first = files(OUT[name])
        assert set(first) == expected, (name, sorted(first))
        again = gen(name, TMP / f"{name}-again")
        assert again.returncode == 0, again.stderr
        assert files(TMP / f"{name}-again") == first, name


@case("--check accepts the current files and refuses a changed and a missing one (status 1)")
def _():
    copy = TMP / "check"
    shutil.copytree(OUT["amp_a"], copy)
    run = gen("amp_a", copy, "--check")
    assert run.returncode == 0 and "current" in run.stdout, run
    ads = copy / "app" / "mpfs_partition.ads"
    ads.write_text(ads.read_text().replace("Harts_Mask", "Harts_Mask ", 1))
    run = gen("amp_a", copy, "--check")
    assert run.returncode == 1 and "is not current" in run.stderr, run
    ads.unlink()
    run = gen("amp_a", copy, "--check")
    assert run.returncode == 1 and "is missing" in run.stderr, run
    assert not ads.exists()


@case("system.json holds the check input with every key and value of it; the checker gives the same verdict "
      "on both")
def _():
    for name in REFERENCE:
        _, config, d = derived(name)
        check = json.loads(system_json.text(system_json.check_input(d, config, BLOCKS)))
        path = OUT[name] / "system.json"
        full = json.loads(path.read_text())
        contains(full, check)
        assert set(full) > set(check), name
        small = TMP / f"{name}-check.json"
        small.write_text(system_json.text(check))
        verdicts = [subprocess.run([str(CHECKER), str(p)], capture_output=True, text=True, check=False)
                    for p in (small, path)]
        assert verdicts[0].returncode in (0, 1), verdicts[0]
        assert [v.returncode for v in verdicts] == [verdicts[0].returncode] * 2, (name, verdicts)
        assert verdicts[0].stdout == verdicts[1].stdout, name


@case("the stamps: the SHA-256 of the XML and of system.yaml, the version given, System_Hash the SHA-256 of "
      "system.json, the same in every partition")
def _():
    for name in REFERENCE:
        system, config, _ = derived(name)
        path = SYSTEMS / name / "system.yaml"
        data = (OUT[name] / "system.json").read_bytes()
        info = json.loads(data)["inputs"]
        assert info["yaml"]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert info["xml"]["sha256"] == config.sha256
        for p in system.partitions:
            ads = (OUT[name] / p.name / "mpfs_partition.ads").read_text()
            assert constant(ads, "System_Hash") == hashlib.sha256(data).hexdigest(), (name, p.name)
            assert constant(ads, "XML_SHA256") == config.sha256
            assert constant(ads, "YAML_SHA256") == info["yaml"]["sha256"]
            assert constant(ads, "Generator_Version") == VERSION
        assert VERSION.encode() not in data, "the version is not part of system.json"


@case("the windows of mpfs_partition.defsyms are those of the derived system; a region the partition does not "
      "own has the length 0")
def _():
    symbol = {"envm": "ENVM", "lim": "LIM", "scratchpad": "SCRATCHPAD"}
    for name in REFERENCE:
        system, _, d = derived(name)
        for sp, dp in zip(system.partitions, d.partitions):
            syms = defsyms(OUT[name] / sp.name / "mpfs_partition.defsyms")
            owned = {w.memory: w for w in dp.windows if w.channel is None and w.memory in symbol}
            for memory, sym in symbol.items():
                length = int(syms[f"MPFS_{sym}_LENGTH"], 0)
                if memory in owned:
                    assert int(syms[f"MPFS_{sym}_ORIGIN"], 0) == owned[memory].origin, (name, sp.name, memory)
                    assert length == owned[memory].length, (name, sp.name, memory)
                else:
                    assert length == 0, (name, sp.name, memory)
            assert int(syms["__mpfs_harts_mask"], 0) == dp.mask


@case("MPFS_Partition of every partition compiles with the light runtime of the E51 and of the U54 (-gnatc, "
      "-gnatwa -gnatwe -gnaty)")
def _():
    for name in REFERENCE:
        for part in sorted(p for p in OUT[name].iterdir() if p.is_dir()):
            for variant in ("light-e51-cpus1-m", "light-u54-cpus1-m"):
                work = Path(tempfile.mkdtemp(dir=TMP))
                shutil.copy(part / "mpfs_partition.ads", work)
                run = subprocess.run(["riscv64-elf-gcc", "-c", "-gnatc", "-gnat2022", "-gnatwa", "-gnatwe",
                                      "-gnaty", f"--RTS={RTS / variant}", "mpfs_partition.ads"],
                                     cwd=work, capture_output=True, text=True, check=False)
                assert run.returncode == 0, (name, part.name, variant, run.stderr)


START = ".section .text.start\n.globl _start\n_start: j _start\n.data\n.word 1\n"


def link(script, syms, obj, out):
    args = [f"--defsym={k}={v}" for k, v in syms.items()]
    return subprocess.run(["riscv64-elf-ld", "-o", str(out), "-L", str(ROOT / "crates" / "mpfs_rts" / "ld"),
                           *args, "-T", str(script), str(obj)], capture_output=True, text=True, check=False)


@case("partition.ld links an object with the list of its partition, _start at the origin of the code window; "
      "with the list of another partition the link fails")
def _():
    src, obj = TMP / "start.S", TMP / "start.o"
    src.write_text(START)
    subprocess.run(["riscv64-elf-gcc", "-c", "-march=rv64imac_zicsr", "-mabi=lp64", str(src), "-o", str(obj)],
                   check=True)
    for name in REFERENCE:
        system, _, d = derived(name)
        parts = [p.name for p in system.partitions]
        for sp, dp in zip(system.partitions, d.partitions):
            here = OUT[name] / sp.name
            elf = TMP / f"{name}-{sp.name}.elf"
            run = link(here / "partition.ld", defsyms(here / "mpfs_partition.defsyms"), obj, elf)
            assert run.returncode == 0, (name, sp.name, run.stderr)
            nm = subprocess.run(["riscv64-elf-nm", str(elf)], capture_output=True, text=True, check=True).stdout
            start = next(int(line.split()[0], 16) for line in nm.splitlines() if line.endswith(" _start"))
            code = next(w for w in dp.windows if w.channel is None and w.kind in ("code+data", "code"))
            assert start == code.origin, (name, sp.name, hex(start), hex(code.origin))
            other = OUT[name] / parts[(parts.index(sp.name) + 1) % len(parts)]
            run = link(here / "partition.ld", defsyms(other / "mpfs_partition.defsyms"), obj, elf)
            assert run.returncode != 0 and "are not the" in run.stderr, (name, sp.name, run.stderr)


shutil.rmtree(TMP, ignore_errors=True)
finish()
