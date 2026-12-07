# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-019, GEN-021
"""system.json: the machine-readable view of a derived system, for the packer, the PMP checker and the report.

It is the check input of tools/pmp_check (system_json.py, `derive --check-json`) with every key of it unchanged,
and more keys beside them, which the checker ignores:

  inputs              xml (file, sha256) and yaml (file, sha256): the MSS Configurator XML and the description
  system              the name of the system (its directory), the board
  clocks              reference, vco, system, cpu, axi, ahb (AHB/APB), rtc_toggle in Hz, rtc_period; a rate
                      that is not a whole number of Hz is {numerator, denominator}
  apbbus_cr           APBBUS_CR of the XML
  ram_shutdown_cr     RAM_SHUTDOWN_CR, with the blocks it shuts down (ram_shutdown_blocks)
  gpio_direct         the direct GPIO interrupts (source, line)
  ipc                 the channels of system.yaml (name, between, size, doorbell)
  boot                the boot sources of system.yaml (empty without a boot section)
  l2                  more: the split (ways: cache, lim, scratchpad) and override_reason, the reason of an
                      override of the XML's split (null for none)
  pmp                 more: applied (false for a dev image, which sets no PMP register)
  partitions          more, per partition: profile, mask, cpu_to_hart, console, context (A, B or empty),
                      stacks (main, interrupt, secondary), plic (sources: name, number; contexts; local: name,
                      number) and the release masks of SUBBLK_CLOCK_CR and SOFT_RESET_CR (clock_mask,
                      reset_mask)

Every number is a non-negative integer (the reader of the checker takes no other), every range base and length
in bytes. The text is canonical (system_json.text): keys sorted, an indent of one, a newline at the end, the
lists in a fixed order. The version of the generator is not in it, so that System_Hash, the SHA-256 of the text,
names the system and not the tool that wrote it.
"""
from fractions import Fraction
from typing import Any

from gen_ada import svdread

from .. import system_json
from ..derive import Derived
from ..model import MssConfiguration
from .stamps import Stamps


def _rate(value: Fraction | int) -> int | dict[str, int]:
    value = Fraction(value)
    if value.denominator == 1:
        return value.numerator
    return {"numerator": value.numerator, "denominator": value.denominator}


def content(d: Derived, config: MssConfiguration, blocks: dict[str, svdread.Block],
            stamps: Stamps) -> dict[str, Any]:
    """The content of system.json of <d>."""
    data = system_json.check_input(d, config, blocks)
    c, l2, s = d.clocks, d.l2, d.system
    data["inputs"] = {"xml": {"file": stamps.xml, "sha256": stamps.xml_sha256},
                      "yaml": {"file": stamps.yaml, "sha256": stamps.yaml_sha256}}
    data["system"] = {"name": stamps.name, "board": s.board}
    data["clocks"] = {"reference": _rate(c.reference), "vco": _rate(c.vco), "system": _rate(c.system),
                      "cpu": _rate(c.cpu), "axi": _rate(c.axi), "ahb": _rate(c.ahb), "rtc_toggle": c.rtc_toggle,
                      "rtc_period": c.rtc_period}
    data["apbbus_cr"] = d.protection.contexts.apbbus_cr if d.protection else 0
    data["ram_shutdown_cr"] = d.ram_shutdown
    data["ram_shutdown_blocks"] = list(d.ram_shutdown_blocks)
    data["gpio_direct"] = [{"source": source, "line": line} for source, line in d.gpio_aliases]
    data["ipc"] = [{"name": ch.name, "between": list(ch.between), "size": ch.size, "doorbell": ch.doorbell}
                   for ch in s.ipc]
    data["boot"] = {"sources": list(s.boot.sources) if s.boot else []}
    data["l2"].update({"ways": {"cache": l2.ways.cache, "lim": l2.ways.lim, "scratchpad": l2.ways.scratchpad},
                       "override_reason": l2.reason if l2.override else None})
    data["pmp"]["applied"] = bool(d.protection and d.protection.applied)
    for entry, sp, dp in zip(data["partitions"], s.partitions, d.partitions):
        irq, per = dp.interrupts, dp.peripherals
        entry.update({
            "profile": sp.profile, "mask": dp.mask, "cpu_to_hart": list(dp.cpu_to_hart), "console": sp.console,
            "context": dp.context,
            "stacks": {"main": sp.stacks.main, "interrupt": sp.stacks.interrupt, "secondary": sp.stacks.secondary},
            "plic": {"sources": [{"name": src.name, "number": src.number} for src in irq.sources],
                     "contexts": list(irq.contexts),
                     "local": [{"name": name, "number": number} for name, number in irq.local]},
            "clock_mask": per.clock_mask, "reset_mask": per.reset_mask,
        })
    return data


def text(data: dict[str, Any]) -> str:
    """<data> as canonical JSON (the format of the check input)."""
    return system_json.text(data)
