# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-026
"""The table of read-back registers: readback_table.ads and readback_table.json.

  checks(regs, stable)                  one check per register of MPFS_Config
  json_content(checks, stamps, hash)    the content of readback_table.json
  package(checks, stamps, hash)         the text of readback_table.ads (Readback_Table)

A check names the register of MPFS_Config (its source and the register of MPFS_Registers), its address and width,
the value expected after the boot software has written it (the value of hw/hw_init.json for a register of the XML,
the value of MPFS_Config for a derived one) and the mask of the bits to compare: the bits the value sets (the RW
fields of the XML, every component of a derived register) that also read back what was written (svdread.stable_bits:
read-write in the SVD, without readAction and modifiedWriteValues). The class is `exact` when the mask is the whole
register, `masked` when it is a part, `skip` when no bit is left (the register is listed, but not compared).

Both files list the checks by name, the order of hw/hw_init.json.
"""
from dataclasses import dataclass
from typing import Any

from gen_ada import ada

from .config import ConfigRegister
from .hw_init import written
from .stamps import Stamps, ada_header, ada_stamps

UNIT = "Readback_Table"
ADS = "readback_table.ads"
JSON = "readback_table.json"
EXACT, MASKED, SKIP = "exact", "masked", "skip"


@dataclass(frozen=True, slots=True)
class Check:
    """The read-back check of a register: <name> the source of its value in MPFS_Config (section/name of the XML,
    or the name of a derived register), <register> the register of MPFS_Registers, <address>, <width> in bits,
    <expected> the value, <mask> the bits compared, <cls> exact, masked or skip."""
    name: str
    register: str
    address: int
    width: int
    expected: int
    mask: int
    cls: str


def checks(regs: list[ConfigRegister], stable: dict[tuple[str, str], int]) -> list[Check]:
    """The checks of the registers <regs> of MPFS_Config; <stable> the bits of each register of the SVD that read
    back what was written (svdread.stable_bits)."""
    out = []
    for r in regs:
        full = (1 << r.reg.size) - 1
        name = r.source if r.xml is not None else f"derived/{r.name}"
        expected = written(r.source, r.value) if r.xml is not None else r.value
        mask = r.mask & stable.get((r.reg.peripheral, r.reg.name), 0) & full
        cls = SKIP if mask == 0 else EXACT if mask == full else MASKED
        out.append(Check(name, r.target, r.reg.address, r.reg.size, expected & full, mask, cls))
    return sorted(out, key=lambda c: c.name)


def json_content(found: list[Check], stamps: Stamps, system_hash: str) -> dict[str, Any]:
    return {
        "system": stamps.name,
        "system_hash": system_hash,
        "xml": {"file": stamps.xml, "sha256": stamps.xml_sha256},
        "yaml": {"file": stamps.yaml, "sha256": stamps.yaml_sha256},
        "registers": [{"name": c.name, "register": c.register, "address": c.address, "width": c.width,
                       "expected": c.expected, "mask": c.mask, "class": c.cls} for c in found],
    }


def package(found: list[Check], stamps: Stamps, system_hash: str) -> str:
    """readback_table.ads: the checks as a constant array of records, with the hash stamps."""
    lines = ada_header(stamps, "The registers of MPFS_Config with the value expected after the boot software has "
                               "written them and the bits to compare: Exact compares the whole register, Masked the "
                               "bits of Mask, Skip none (no bit the value sets reads back what was written).")
    lines += ["", "pragma Restrictions (No_Elaboration_Code);", "", "with Interfaces;", "",
              f"package {UNIT} is", "", "   pragma Preelaborate;", "", "   use Interfaces;", ""]
    lines += ada_stamps(stamps, system_hash)
    lines += ["", "   type Check_Class is (Exact, Masked, Skip);", "",
              "   type Check is record",
              "      Address  : Unsigned_64;",
              "      Width    : Positive;",
              "      Expected : Unsigned_64;",
              "      Mask     : Unsigned_64;",
              "      Class    : Check_Class;",
              "   end record;", "",
              "   type Check_Array is array (Positive range <>) of Check;", ""]
    lines += [f"   Check_Count : constant := {len(found)};", "",
              "   Checks : constant Check_Array (1 .. Check_Count) :="]
    for i, c in enumerate(found):
        lines += ada.comment(f"{c.name}: {c.register}", "     " if i == 0 else "      ")
        lead = "[" if i == 0 else " "
        end = "];" if i == len(found) - 1 else ","
        lines.append(f"     {lead}{i + 1} => ({ada.based_literal(c.address)}, {c.width}, "
                     f"{ada.based_literal(c.expected)},")
        lines.append(f"            {ada.based_literal(c.mask)}, {c.cls.capitalize()}){end}")
    lines += ["", f"end {UNIT};", ""]
    return "\n".join(lines)
