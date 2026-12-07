# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @verifies GEN-020, GEN-021, GEN-022, GEN-023, GEN-024, GEN-025, GEN-026, GEN-027, RTS-019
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

from gen_ada import ada, pacread, svdread
from harness import case, finish
from mpfs_gen import derive, presets, system_json, xml_reader, yaml_reader

sys.path.insert(0, str(ROOT / "hw"))
import mss_init  # noqa: E402

SVD = svdread.ensure(ROOT)
PAC_DIR = pacread.generated(ROOT)
PAC = pacread.read(PAC_DIR)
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


CONFIG_FILES = {name: {f"mpfs_config-{child}.ads" for child in ("clocks", "pll", "io", "l2", "apb", "sgmii_off",
                                                                 "general")} for name in REFERENCE}
SYSTEM_FILES = ("mpfs_system_map.ads", "boot/boot_table.ads", "readback_table.ads", "readback_table.json",
                "system-report.md")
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
        expected = {"system.json", "hw/hw_init.json", "mpfs_config.ads", *SYSTEM_FILES} | CONFIG_FILES[name] | {
            f"{p.name}/{f}" for p in system.partitions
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
        for part in sorted(p.parent for p in OUT[name].glob("*/mpfs_partition.ads")):
            for variant in ("light-e51-cpus1-m", "light-u54-cpus1-m"):
                work = Path(tempfile.mkdtemp(dir=TMP))
                shutil.copy(part / "mpfs_partition.ads", work)
                run = subprocess.run(["riscv64-elf-gcc", "-c", "-gnatc", "-gnat2022", "-gnatwa", "-gnatwe",
                                      "-gnaty", f"--RTS={RTS / variant}", "mpfs_partition.ads"],
                                     cwd=work, capture_output=True, text=True, check=False)
                assert run.returncode == 0, (name, part.name, variant, run.stderr)


def compile_units(directory, units, variant, *extra):
    """Compile <units> of <directory> against the runtime <variant> and the register package; the failures."""
    work = Path(tempfile.mkdtemp(dir=TMP))
    for path in directory.glob("*.ads"):
        shutil.copy(path, work)
    failed = []
    for unit in units:
        run = subprocess.run(["riscv64-elf-gcc", "-c", "-gnat2022", "-gnatwa", "-gnatwe", "-gnaty", *extra,
                              f"--RTS={RTS / variant}", f"-I{ROOT / 'libs' / 'mpfs_pac' / 'src'}", f"-I{PAC_DIR}",
                              unit], cwd=work, capture_output=True, text=True, check=False)
        if run.returncode != 0:
            failed.append((unit, run.stderr))
    return failed


@case("MPFS_Config and its children compile with the light runtime of the E51 and of the U54 (-gnatc and a full "
      "compile, -gnatwa -gnatwe -gnaty); a unit with No_Elaboration_Code needs none")
def _():
    for name in REFERENCE:
        units = ["mpfs_config.ads", *sorted(CONFIG_FILES[name])]
        for variant in ("light-e51-cpus1-m", "light-u54-cpus1-m"):
            assert not compile_units(OUT[name], units, variant, "-gnatc"), (name, variant)
            assert not compile_units(OUT[name], units, variant), (name, variant)
        restricted = [u for u in units if "pragma Restrictions (No_Elaboration_Code);" in (OUT[name] / u).read_text()]
        assert "mpfs_config-pll.ads" in restricted and "mpfs_config-io.ads" in restricted, restricted


ASSOCIATION = re.compile(r"(\w+) =>\s*((?:[\w.]+'\(As_Array => False, Val => )?(16#[0-9A-F_]+#|True|False)\)?)")


def aggregates(ads):
    """The constants of a child of MPFS_Config with the comment above each: (comment, type, {component: value}) or
    (comment, type, value)."""
    out = []
    for m in re.finditer(r"((?:^   --  [^\n]*\n)+)   \w+ :\s+constant ([\w.]+) :=\n(.*?);\n", ads, re.MULTILINE | re.DOTALL):
        comment = " ".join(line.strip()[3:].strip() for line in m.group(1).splitlines())
        body = m.group(3)
        if "=>" not in body or "As_Array => False,\n" in body:
            literal = re.search(r"16#([0-9A-F_]+)#", body).group(1)
            out.append((comment, m.group(2), int(literal.replace("_", ""), 16)))
            continue
        comps = {}
        for a in ASSOCIATION.finditer(body):
            text = a.group(3)
            comps[a.group(1)] = {"True": 1, "False": 0}.get(text) if text in ("True", "False") else \
                int(text[3:-1].replace("_", ""), 16)
        out.append((comment, m.group(2), comps))
    return out


@case("the aggregates of MPFS_Config hold the value of the XML in the bits of its RW fields, and every component "
      "that the XML does not give its default")
def _():
    for name in REFERENCE:
        _, config, _ = derived(name)
        checked = 0
        for child in sorted(CONFIG_FILES[name]):
            for comment, _, value in aggregates((OUT[name] / child).read_text()):
                m = re.match(r"(mss_\w+/\w+/\w+) of the XML: (\w+)\.(\w+) at", comment)
                if not m:
                    continue
                section, _, reg_name = m.group(1).rpartition("/")
                xml = config.register(section, reg_name)
                reg = PAC.register(m.group(2), m.group(3))
                mask = sum(((1 << f.bits.width) - 1) << f.bits.offset for f in xml.fields if f.value is not None)
                if reg.kind == pacread.RECORD:
                    word = 0
                    for comp in reg.components:
                        assert comp.name in value, (name, child, reg.name, comp.name)
                        word |= value[comp.name] << comp.offset
                        if not comp.mask & mask and comp.default in ("True", "False"):
                            assert value[comp.name] == (comp.default == "True"), (reg.name, comp.name)
                else:
                    word = value
                assert word & mask == xml.value & mask, (name, child, reg.name, hex(word), hex(xml.value))
                checked += 1
        assert checked > 50, (name, checked)


@case("hw/hw_init.json of a system with the Icicle Kit's reference XML has the values that hw/mss_init.py reads "
      "from that XML (SGMII_MODE with bit 22 cleared, as mss_sgmii.c writes it), each at the address the sequence "
      "writes it to, and System_Hash")
def _():
    system, config, _ = derived("amp_a")
    assert config.source.endswith("config/boards/icicle/ICICLE_MSS_mss_cfg.xml"), config.source
    data = json.loads((OUT["amp_a"] / "hw" / "hw_init.json").read_text())
    assert data["system_hash"] == hashlib.sha256((OUT["amp_a"] / "system.json").read_bytes()).hexdigest()
    assert data["xml"]["sha256"] == config.sha256
    entries = {e["name"]: e for e in data["registers"]}
    assert [e["name"] for e in data["registers"]] == sorted(entries)
    xml = mss_init.load(ROOT / "config" / "boards" / "icicle" / "ICICLE_MSS_mss_cfg.xml", SVD)
    for reg_name, value in xml.registers.items():
        expected = value & ~(1 << 22) if reg_name == "mss_sgmii/tip/SGMII_MODE" else value
        assert entries[reg_name]["value"] == expected, (reg_name, entries[reg_name]["value"], expected)
    assert entries["mss_sgmii/tip/SGMII_MODE"]["value"] != xml.registers["mss_sgmii/tip/SGMII_MODE"]
    writes = [s for s in mss_init.full(xml) + mss_init.refclk(xml) if isinstance(s, mss_init.Write) and s.xml]
    assert len({s.xml for s in writes}) == len(xml.registers), "every value of the XML is written"
    for step in writes:
        assert entries[step.xml]["address"] == step.address, (step.xml, hex(entries[step.xml]["address"]))
    assert set(data["defects"]) == set(xml.defects), data["defects"]


@case("./x hw initialize --dry-run prints the same steps with --xml of the reference XML and with --values of the "
      "generated file, for the full sequence, --minimal and --skip-io")
def _():
    xml = ROOT / "config" / "boards" / "icicle" / "ICICLE_MSS_mss_cfg.xml"
    values = OUT["amp_a"] / "hw" / "hw_init.json"
    env = {k: v for k, v in os.environ.items() if k != "LAB_CONF"}
    lab = ROOT / "hw" / "lab.conf.example"
    for extra in ([], ["--minimal"], ["--skip-io"]):
        runs = [subprocess.run([sys.executable, str(ROOT / "hw" / "initialize.py"), "--dry-run", "--lab", str(lab),
                                "--svd", str(SVD), *source, *extra], capture_output=True, text=True, env=env,
                               check=False) for source in (["--xml", str(xml)], ["--values", str(values)])]
        assert [r.returncode for r in runs] == [0, 0], runs
        steps = [[line for line in r.stdout.splitlines() if not line.startswith("#")] for r in runs]
        assert steps[0] == steps[1] and len(steps[0]) > 5, (extra, steps)
        assert f"# values of {values}" in runs[1].stdout, runs[1].stdout


TABLES = ("mpfs_system_map.ads", "boot_table.ads", "readback_table.ads")


def tables(name):
    """A directory with the system map, the boot table and the read-back table of <name>."""
    work = Path(tempfile.mkdtemp(dir=TMP))
    for unit in ("mpfs_system_map.ads", "boot/boot_table.ads", "readback_table.ads"):
        shutil.copy(OUT[name] / unit, work)
    return work


@case("MPFS_System_Map, Boot_Table and Readback_Table compile with the light runtime of the E51 and of the U54 "
      "(-gnatc and a full compile, -gnatwa -gnatwe -gnaty); the static checks of the map pass")
def _():
    for name in REFERENCE:
        work = tables(name)
        for variant in ("light-e51-cpus1-m", "light-u54-cpus1-m"):
            assert not compile_units(work, TABLES, variant, "-gnatc"), (name, variant)
            assert not compile_units(work, TABLES, variant), (name, variant)
        text = (work / "mpfs_system_map.ads").read_text()
        assert "pragma Pure;" in text and text.count("pragma Compile_Time_Error") > 10, name
        for unit in ("boot_table.ads", "readback_table.ads"):
            body = (work / unit).read_text()
            assert "pragma Preelaborate;" in body and "pragma Restrictions (No_Elaboration_Code);" in body, unit


def map_errors(name, *changes):
    """Compile the system map of <name> with the named numbers of <changes> (name, new value); the errors."""
    work = tables(name)
    path = work / "mpfs_system_map.ads"
    text = path.read_text()
    for ident, value in changes:
        text, count = re.subn(rf"^(   {ident} : constant := )[^;]+;", rf"\g<1>{value};", text, flags=re.MULTILINE)
        assert count == 1, ident
    path.write_text(text)
    failed = compile_units(work, ["mpfs_system_map.ads"], "light-e51-cpus1-m", "-gnatc")
    return failed[0][1] if failed else ""


@case("the static checks of MPFS_System_Map fail for two windows that overlap, a window outside its memory, windows "
      "beyond the length of their memory, a hart in two partitions, a peripheral of two partitions and ways of the "
      "L2 that do not add up to 16")
def _():
    windows = json.loads((OUT["amp_a"] / "system.json").read_text())["windows"]
    lim = [k for k, w in enumerate(windows, 1) if w["memory"] == "lim"]
    a, b = lim[0], lim[1]
    assert f"the windows {a} and {b} overlap" in map_errors("amp_a", (f"Window_{b}_Origin", f"Window_{a}_Origin"))
    assert f"window {a} is not in lim" in map_errors("amp_a", (f"Window_{a}_Origin", "16#0700_0000#"))
    assert "the windows need more than lim" in map_errors("amp_a", (f"Window_{a}_Length", "16#0100_0000#"))
    assert "hart 0 is in more than one partition" in map_errors("amp_a", ("Partition_Rt_Mask", "16#3#"))
    assert "mmuart0 is owned by more than one partition" in map_errors("amp_a", ("Partition_Rt_Owns_Mmuart0", 1))
    assert "the ways of the L2 do not add up to 16" in map_errors("amp_a", ("L2_Cache_Ways", 2))
    assert map_errors("amp_a") == ""


def boot_table(name):
    return (OUT[name] / "boot" / "boot_table.ads").read_text()


@case("Boot_Table: each hart of a partition is started at the origin of the code window of its partition and no "
      "other hart; the PMP of the XML for a prod system and none for a dev one; the PLIC enables, the releases and "
      "the profile of system.json; the values no input gives are named as absent")
def _():
    for name in REFERENCE:
        system = json.loads((OUT[name] / "system.json").read_text())
        text = boot_table(name)
        for h in range(5):
            owner = next((i for i, p in enumerate(system["partitions"]) if h in p["harts"]), None)
            m = re.search(rf"^      ?\[?{h} => \((True|False), (\d+), (16#[0-9A-F_]+#|0)\)", text, re.MULTILINE)
            assert m, (name, h)
            if owner is None:
                assert m.group(1) == "False", (name, h)
                continue
            part = system["partitions"][owner]
            code = next(w for w in system["windows"] if part["name"] in w["owners"] and w["kind"] == "code+data")
            assert (m.group(1), int(m.group(2))) == ("True", owner), (name, h)
            assert int(m.group(3)[3:-1].replace("_", ""), 16) == code["base"], (name, h)
        prod = system["security_profile"] == "prod"
        assert f"Profile : constant Security_Profile := {'Prod' if prod else 'Dev'};" in text, name
        assert f"PMP_Applied : constant Boolean := {prod};" in text, name
        pmp = text[text.index("   PMP : constant"):text.index("-- MPU --")]
        if not prod:
            assert pmp.count("[others => (0, 0)]") == 5, (name, pmp)
        else:
            assert pmp.count("(16#98#,") > 0, name
        pairs = {(c, s["number"]) for p in system["partitions"] for c in p["plic"]["contexts"]
                 for s in p["plic"]["sources"]}
        assert f"Enable_Count : constant := {len(pairs)};" in text, name
        for c, src in pairs:
            assert re.search(rf"\d+ => \({c}, {src}\)", text), (name, c, src)
        for i, p in enumerate(system["partitions"]):
            assert re.search(rf"{i} => \(16#{p['clock_mask']:X}#, 16#{p['reset_mask']:X}#\)", text), (name, i)
        assert "the slots of the images" in text and "priority of each PLIC source" in text, name


@case("readback_table.ads and .json: every register of MPFS_Config, expected the value of hw/hw_init.json for a "
      "register of the XML, the mask only bits the value sets that read back (SVD), the class from the mask")
def _():
    stable = svdread.stable_bits(svdread.load(SVD))
    for name in REFERENCE:
        data = json.loads((OUT[name] / "readback_table.json").read_text())
        init = {e["name"]: e for e in json.loads((OUT[name] / "hw" / "hw_init.json").read_text())["registers"]}
        regs = data["registers"]
        assert [r["name"] for r in regs] == sorted(r["name"] for r in regs), name
        assert {r["name"] for r in regs} >= set(init), name
        text = (OUT[name] / "readback_table.ads").read_text()
        assert f"Check_Count : constant := {len(regs)};" in text, name
        for r in regs:
            periph, _, reg_name = r["register"].partition(".")
            full = (1 << r["width"]) - 1
            assert r["mask"] & ~stable[(periph, reg_name)] == 0, (name, r["name"])
            assert r["class"] == ("skip" if r["mask"] == 0 else "exact" if r["mask"] == full else "masked"), r
            if r["name"] in init:
                assert (r["expected"], r["address"]) == (init[r["name"]]["value"], init[r["name"]]["address"]), r
            lit = f"({ada.based_literal(r['address'])}, {r['width']}, {ada.based_literal(r['expected'])},"
            assert lit in text, (name, lit)
        pll = next(r for r in regs if r["name"] == "mss_clocks/mss_pll/PLL_CTRL")
        assert pll["mask"] & (1 << 25) == 0, "the lock bit of PLL_CTRL is read-only"


@case("system-report.md: every memory with windows, window, partition, channel and master of the system, the "
      "clocks and the budget")
def _():
    for name in REFERENCE:
        system = json.loads((OUT[name] / "system.json").read_text())
        text = (OUT[name] / "system-report.md").read_text()
        for title in ("## Memory map", "## Domain map", "## Partitions", "## PMP", "## MPU", "## L2", "## Clocks",
                      "## Budget", "## Read-back", "## Not given by any input"):
            assert title in text, (name, title)
        for w in system["windows"]:
            assert f"`0x{ada.based_literal(w['base'])[3:-1]}`" in text, (name, w)
        for p in system["partitions"]:
            assert f"| {p['name']} |" in text, (name, p["name"])
        for ch in system["ipc"]:
            assert f"| {ch['name']} |" in text, (name, ch["name"])
        for m in system["mpu"]["masters"]:
            assert f"| {m['master']} |" in text, (name, m["master"])


WINDOW_NAMES = ("ENVM_Origin", "ENVM_Length", "LIM_Origin", "LIM_Length", "Scratchpad_Origin", "Scratchpad_Length",
                "DTIM_Origin", "DTIM_Length", *(f"ITIM_Origin_{h}" for h in range(5)),
                *(f"ITIM_Length_{h}" for h in range(5)))
USED = {"lim": ("LIM",), "scratchpad": ("Scratchpad",), "envm": ("ENVM", "LIM")}


@case("MPFS_Partition of the standalone path and of the system path carry the same windows for the same image: the "
      "windows of the memories the image uses, the ITIM and the DTIM; a memory it does not use is at its base in "
      "both (whole in the standalone path, of length 0 in the system path)")
def _():
    for hart, cpus in (("e51", 1), ("u54", 1), ("u54", 3)):
        for code, data, memory in (("lim", "lim", "lim"), ("scratchpad", "scratchpad", "scratchpad"),
                                   ("envm", "lim", "envm")):
            for itim in ((None, 8192) if hart == "u54" else (None,)):
                text = presets.preset_text(hart, cpus, "light", "m").replace(
                    "code: { region: lim }", f"code: {{ region: {code} }}").replace(
                    "data: { region: lim }", f"data: {{ region: {data} }}")
                if itim:
                    text += f"      fast_text: {{ region: itim, size: {itim} }}\n"
                case_dir = TMP / f"standalone-{hart}-{cpus}-{memory}-{itim}"
                case_dir.mkdir()
                (case_dir / "system.yaml").write_text(text)
                run = subprocess.run([*GEN, "--out", str(case_dir / "gen"), str(case_dir / "system.yaml")],
                                     capture_output=True, text=True, check=False)
                assert run.returncode == 0, (case_dir.name, run.stderr)
                system = yaml_reader.read(case_dir / "system.yaml")
                ways = derive.derive(system, xml_reader.read(derive.xml_of(system, case_dir / "system.yaml"), SVD),
                                     SVD).l2.ways
                args = presets.standalone_args(system) + ["--cache-ways", str(ways.cache), "--lim-ways",
                                                          str(ways.lim), "--scratchpad-ways", str(ways.scratchpad)]
                run = subprocess.run([sys.executable, "-I", str(ROOT / "config" / "gen" / "standalone.py"), *args,
                                      "--output", str(case_dir / "sa" / "mpfs_partition.ads")],
                                     capture_output=True, text=True, check=False)
                assert run.returncode == 0, (case_dir.name, run.stderr)
                ours = (case_dir / "gen" / "standalone" / "mpfs_partition.ads").read_text()
                theirs = (case_dir / "sa" / "mpfs_partition.ads").read_text()
                used = USED[memory]
                for window in WINDOW_NAMES:
                    a, b = constant(ours, window), constant(theirs, window)
                    if window.endswith("_Length") and window.split("_")[0] in ("ENVM", "LIM", "Scratchpad") \
                            and window.split("_")[0] not in used:
                        assert a == "16#0#", (case_dir.name, window, a)
                        continue
                    assert a == b, (case_dir.name, window, a, b)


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
