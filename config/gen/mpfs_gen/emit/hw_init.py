# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-023
"""hw/hw_init.json: the register values of MPFS_Config for `./x hw initialize --system` and `--values`.

  content(regs, config, stamps, system_hash)   the content of the file
  written(name, value)                         the value that the boot software writes for a register of the XML

hw/mss_init.py holds the sequence of mss_nwc_init up to the clock switch (the order, the read-modify-writes, polls,
delays, the test of the silicon revision and the values that no XML has); it takes the values of the XML from
this file instead of reading the XML. The file has every register of MPFS_Config that comes from the XML, also
those the sequence does not write (CLOCK_CONFIG_CR, ENVM_CR and MSSCLKMUX of the clock switch):

  registers   per register: name (section/name of the XML, the key hw/mss_init.py looks a value up by), register
              (the register of MPFS_Registers it is written to), address, value (the value written)
  defects     the known defects of the configurator in these registers (section/name: what the reader says)
  design      one line on the design of the XML, as hw/mss_init.py prints it
  xml, yaml   the inputs (file, sha256); system the name of the system; system_hash System_Hash

A value is the one of MPFS_Config, except where the boot software writes the register with a rule of its own; the
generator applies the same rule (written()). Canonical JSON like system.json: keys sorted, the registers by name.
"""
from typing import Any

from ..model import MssConfiguration
from .config import ConfigRegister
from .stamps import Stamps

HW_INIT_JSON = "hw/hw_init.json"
SGMII_MODE = "mss_sgmii/tip/SGMII_MODE"
REG_CDR_MOVE_STEP = 1 << 22   # CFG_DDR_SGMII_PHY.SGMII_MODE


def written(name: str, value: int) -> int:
    """The value the boot software writes for the register <name> (section/name) of the XML with the value <value>.
    setup_sgmii_rpc_per_config() of mss_sgmii.c writes LIBERO_SETTING_SGMII_MODE & ~REG_CDR_MOVE_STEP: SGMII_MODE
    with bit 22 cleared, a bit that every reference XML sets. Every other register is written as the XML has it."""
    if name == SGMII_MODE:
        return value & ~REG_CDR_MOVE_STEP
    return value


def content(regs: list[ConfigRegister], config: MssConfiguration, stamps: Stamps, system_hash: str) -> dict[str, Any]:
    """The content of hw/hw_init.json from the registers <regs> of MPFS_Config of the XML <config>."""
    d = config.design
    entries = sorted(({"name": r.source, "register": r.target, "address": r.reg.address,
                       "value": written(r.source, r.value)} for r in regs if r.xml is not None),
                     key=lambda e: e["name"])
    return {
        "system": stamps.name,
        "system_hash": system_hash,
        "xml": {"file": stamps.xml, "sha256": stamps.xml_sha256},
        "yaml": {"file": stamps.yaml, "sha256": stamps.yaml_sha256},
        "design": (f"design {d.design_name}, Libero {d.libero_version}, part {d.part_number}, "
                   f"format {d.format_version}"),
        "defects": {r.source: r.xml.defect for r in regs if r.xml is not None and r.xml.defect},
        "registers": entries,
    }
