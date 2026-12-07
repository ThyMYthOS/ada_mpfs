# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-020
"""The files that a derived system is written to, below build/gen/<system>/.

  outputs(d, config, blocks, stable, pac, stamps)
                                    every output file of the derived system <d>: its path below the output
                                    directory and its text

System_Hash is the SHA-256 of the canonical system.json; the other stamps are emit/stamps.py.

The outputs are deterministic: the same inputs and stamps give the same bytes (sorted keys, a fixed order, hex
numbers with `_` groups, no time stamp, LF line ends). A dev image gets no PMP values (Protection.applied).
"""
import hashlib

from gen_ada import pacread, svdread

from ..derive import Derived
from ..model import MssConfiguration
from . import ada, boot_table, ld, readback, report, system_map
from . import config as config_
from . import hw_init
from . import json as json_
from .partition import DEFSYMS_NAME, PACKAGE_NAME
from .stamps import Stamps

SCRIPT = "config/gen/mpfs_gen"
SYSTEM_JSON = "system.json"
PLACEMENT_NAME = "partition.ld"


def outputs(d: Derived, config: MssConfiguration, blocks: dict[str, svdread.Block],
            stable: dict[tuple[str, str], int], pac: pacread.Pac, stamps: Stamps) -> dict[str, str]:
    """The output files of <d> (from the XML <config>; <blocks> the blocks of the SVD, <stable> the bits of its
    registers that read back what was written, <pac> the register package) by their path below the output
    directory, in a fixed order."""
    system = json_.content(d, config, blocks, stamps)
    text = json_.text(system)
    system_hash = hashlib.sha256(text.encode()).hexdigest()
    out = {SYSTEM_JSON: text}
    regs = config_.registers(d, config, pac)
    out.update(config_.packages(regs, stamps, system_hash))
    out[hw_init.HW_INIT_JSON] = json_.text(hw_init.content(regs, config, stamps, system_hash))
    out[system_map.ADS] = system_map.package(system, stamps, system_hash)
    out[boot_table.ADS] = boot_table.package(system, stamps, system_hash)
    checks = readback.checks(regs, stable)
    out[readback.ADS] = readback.package(checks, stamps, system_hash)
    out[readback.JSON] = json_.text(readback.json_content(checks, stamps, system_hash))
    out[report.MD] = report.text(system, checks, stamps, system_hash)
    for sp, dp in zip(d.system.partitions, d.partitions):
        data = ada.partition_data(d, sp, dp)
        out[f"{sp.name}/{PACKAGE_NAME}"] = ada.partition_package(d, sp, dp, data, stamps, system_hash)
        out[f"{sp.name}/{DEFSYMS_NAME}"] = ada.partition_defsyms(data)
        out[f"{sp.name}/{PLACEMENT_NAME}"] = ld.placement(d, sp, dp, stamps)
    return out
