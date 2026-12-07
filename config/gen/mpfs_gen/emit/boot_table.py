# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-025
"""Boot_Table: what the boot loader sets up for the partitions of a system (boot/boot_table.ads).

  package(system, stamps, system_hash)   the text of boot/boot_table.ads from the content of system.json

The table holds, from the content of system.json:

  harts        per hart whether it is started, its partition and its entry point: the origin of the code window
               of its partition (_start, partition.ld)
  PMP          stage 1 of each hart: the 16 entries of the XML (pmpcfg, pmpaddr) for a prod system; a dev system
               sets no PMP register, its entries are 0 (OFF) and PMP_Applied is False
  MPU          the entries of each master of the XML (up to 16), the partition that owns it, and MPU_Enabled
               (MEM_CONFIGS_ENABLED.MPU)
  way masks    the way mask of each master of the XML
  PLIC         the enables per context: each source of a partition in each PLIC context of its harts
  releases     per partition the masks of SUBBLK_CLOCK_CR and SOFT_RESET_CR that release its peripherals
  profile      the security profile, and System_Hash with the other stamps

Not in the table, because no input gives them: the slots of the images and their load order, and the priority of
each PLIC source. The table says so in a comment; the boot sources of system.yaml are named there too.
"""
from typing import Any

from gen_ada import ada

from .stamps import Stamps, ada_header, ada_stamps
from .system_map import HARTS, name

UNIT = "Boot_Table"
ADS = "boot/boot_table.ads"
PMP_ENTRIES = 16
MPU_ENTRIES = 16


def _enum(values: list[str]) -> list[str]:
    """The literals of an enumeration type, wrapped."""
    out, line = [], "     ("
    for i, v in enumerate(values):
        item = v + (", " if i < len(values) - 1 else ");")
        if len(line) + len(item.rstrip()) > ada.WIDTH:
            out.append(line.rstrip())
            line = "      "
        line += item
    out.append(line.rstrip())
    return out


def _array(items: list[str], first: str = "     [", rest: str = "      ") -> list[str]:
    """An array aggregate of <items>, wrapped (items joined by ", "), with room for three characters after it."""
    out, line = [], first
    for i, v in enumerate(items):
        item = v + (", " if i < len(items) - 1 else "]")
        if line.strip() not in ("[", "") and len(line) + len(item.rstrip()) > ada.WIDTH - 3:
            out.append(line.rstrip())
            line = rest
        line += item
    out.append(line.rstrip())
    return out


def package(system: dict[str, Any], stamps: Stamps, system_hash: str) -> str:
    """boot/boot_table.ads of the system with the content <system> of system.json."""
    parts = system["partitions"]
    lines = ada_header(stamps, "The boot table of the system: the harts to start and their entry points, the PMP of "
                               "each hart (stage 1), the MPU and the way mask of each master, the PLIC enables, the "
                               "peripheral releases of each partition and the security profile. The boot loader "
                               "applies it before it starts the partitions.")
    lines += ["", "pragma Restrictions (No_Elaboration_Code);", "", "with Interfaces;", "",
              f"package {UNIT} is", "", "   pragma Preelaborate;", "", "   use Interfaces;", ""]
    lines += ada_stamps(stamps, system_hash)
    prod = system["security_profile"] == "prod"
    lines += ["", "   type Security_Profile is (Dev, Prod);",
              f"   Profile : constant Security_Profile := {'Prod' if prod else 'Dev'};", ""]
    sources = ", ".join(system["boot"]["sources"]) or "none"
    lines += ada.comment("Not given by any input, so not in this table: the slots of the images, their load order "
                         f"and the priority of each PLIC source. The boot sources of system.yaml: {sources}.")
    lines += [""]

    lines += ada.banner("Partitions and harts") + [""]
    lines += [f"   Partition_Count : constant := {len(parts)};", "",
              "   type Partition_Index is range 0 .. Partition_Count - 1;"]
    lines += ada.comment(", ".join(f"{i}: {p['name']}" for i, p in enumerate(parts)) + ".")
    lines += ["", f"   type Hart_Index is range 0 .. {HARTS - 1};", "",
              "   type Hart_Boot is record",
              "      Started       : Boolean;",
              "      Partition     : Partition_Index;",
              "      Entry_Address : Unsigned_64;",
              "   end record;", ""]
    lines += ada.comment("A hart that no partition has is not started (partition 0, entry 0).")
    lines.append("   Harts : constant array (Hart_Index) of Hart_Boot :=")
    entries = []
    for h in range(HARTS):
        owner = next(((i, p) for i, p in enumerate(parts) if h in p["harts"]), None)
        if owner is None:
            entries.append(f"{h} => (False, 0, 0)")
            continue
        i, p = owner
        code = next(w for w in system["windows"] if p["name"] in w["owners"] and w["kind"] in ("code+data", "code"))
        entries.append(f"{h} => (True, {i}, {ada.based_literal(code['base'])})")
    lines += _lines_of(entries)

    lines += ["", *ada.banner("PMP, stage 1"), ""]
    applied = bool(system["pmp"]["applied"])
    lines += [f"   PMP_Applied : constant Boolean := {applied};", "",
              f"   type PMP_Index is range 0 .. {PMP_ENTRIES - 1};", "",
              "   type PMP_Entry is record",
              "      Cfg  : Unsigned_8;",
              "      Addr : Unsigned_64;",
              "   end record;", "",
              "   type PMP_Table is array (PMP_Index) of PMP_Entry;", ""]
    lines += ada.comment("The entries of the XML for each hart (pmpcfg, pmpaddr); all 0 (OFF) for a dev system, "
                         "which sets no PMP register.")
    lines.append("   PMP : constant array (Hart_Index) of PMP_Table :=")
    harts = {h["hart"]: h for h in system["pmp"]["harts"]}
    rows = []
    for h in range(HARTS):
        cfg = harts[h]["cfg"] if applied else [0] * PMP_ENTRIES
        addr = harts[h]["addr"] if applied else [0] * PMP_ENTRIES
        if not any(cfg) and not any(addr):
            rows.append([f"{h} => [others => (0, 0)]"])
            continue
        items = [f"({ada.based_literal(c)}, {ada.based_literal(a)})" for c, a in zip(cfg, addr)]
        rows.append([f"{h} =>", *_array(items, "        [", "         ")])
    lines += _rows(rows)

    lines += ["", *ada.banner("MPU"), ""]
    mpu = system["mpu"]
    masters = [m["master"] for m in mpu["masters"]]
    lines += [f"   MPU_Enabled : constant Boolean := {bool(mpu['enabled'])};", "",
              "   type MPU_Master is", *_enum([name(m) for m in masters]), "",
              f"   type MPU_Entries is array (0 .. {MPU_ENTRIES - 1}) of Unsigned_64;", "",
              "   type MPU_Setting is record",
              "      Owned   : Boolean;",
              "      Owner   : Partition_Index;",
              "      Count   : Natural;",
              "      Entries : MPU_Entries;",
              "   end record;", ""]
    lines += ada.comment("The entries of the XML for each master, the partition that owns it (none: Owned is "
                         "False, Owner 0) and the number of entries the master has (Count; the others are 0).")
    lines.append("   MPU : constant array (MPU_Master) of MPU_Setting :=")
    index = {p["name"]: i for i, p in enumerate(parts)}
    rows = []
    for m in mpu["masters"]:
        entries = sorted(m["entries"], key=lambda e: e["index"])
        values = {e["value"] for e in entries}
        owner = m["owner"]
        head = (f"{name(m['master'])} => ({owner is not None}, {index[owner] if owner is not None else 0}, "
                f"{len(entries)},")
        if len(entries) == MPU_ENTRIES and len(values) == 1:
            items = [f"others => {ada.based_literal(values.pop())}"]
        else:
            items = [f"{e['index']} => {ada.based_literal(e['value'])}" for e in entries]
            items += ["others => 0"] if len(entries) < MPU_ENTRIES else []
        rows.append([head, *_array(items, "         [", "          ")])
        rows[-1][-1] += ")"
    lines += _rows(rows)

    lines += ["", *ada.banner("Way masks"), ""]
    ways = system["l2"]["way_masks"]
    lines += ["   type Way_Master is", *_enum([name(w["master"]) for w in ways]), ""]
    lines += ada.comment("The way mask of each master of the XML (WAY_MASK_* of L2_CACHE).")
    lines.append("   Way_Masks : constant array (Way_Master) of Unsigned_16 :=")
    lines += _lines_of([f"{name(w['master'])} => {ada.based_literal(w['mask'])}" for w in ways])

    lines += ["", *ada.banner("PLIC"), ""]
    lines += ["   type PLIC_Enable is record",
              "      Context : Unsigned_8;",
              "      Source  : Unsigned_8;",
              "   end record;", "",
              "   type PLIC_Enables is array (Positive range <>) of PLIC_Enable;", ""]
    pairs = sorted({(c, s["number"]) for p in parts for c in p["plic"]["contexts"] for s in p["plic"]["sources"]})
    lines += ada.comment("Each source of a partition enabled in each PLIC context of its harts (context, source).")
    lines += [f"   Enable_Count : constant := {len(pairs)};", "",
              "   Enables : constant PLIC_Enables (1 .. Enable_Count) :="]
    if pairs:
        lines += _lines_of([f"{k} => ({c}, {s})" for k, (c, s) in enumerate(pairs, 1)])
    else:
        lines += ["     [];"]

    lines += ["", *ada.banner("Peripheral releases"), ""]
    lines += ["   type Release is record",
              "      Clock : Unsigned_32;",
              "      Reset : Unsigned_32;",
              "   end record;", ""]
    lines += ada.comment("The bits of SUBBLK_CLOCK_CR that each partition sets and of SOFT_RESET_CR that it clears.")
    lines.append("   Releases : constant array (Partition_Index) of Release :=")
    lines += _lines_of([f"{i} => ({ada.based_literal(p['clock_mask'])}, {ada.based_literal(p['reset_mask'])})"
                        for i, p in enumerate(parts)])
    lines += ["", f"end {UNIT};", ""]
    return "\n".join(lines)


def _lines_of(items: list[str]) -> list[str]:
    """A named array aggregate, one association per line, ended with ";"."""
    if len(items) == 1:
        return [f"     [{items[0]}];"]
    return [f"     {'[' if k == 0 else ' '}{item}{'];' if k == len(items) - 1 else ','}"
            for k, item in enumerate(items)]


def _rows(rows: list[list[str]]) -> list[str]:
    """A named array aggregate of associations of several lines each, ended with ";"."""
    out = []
    for k, row in enumerate(rows):
        first = ("     [" if k == 0 else "      ") + row[0]
        lines = [first, *row[1:]]
        lines[-1] += "];" if k == len(rows) - 1 else ","
        out += lines
    return out
