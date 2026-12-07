# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-020
"""The Ada units of a derived system.

  partition_data(d, sp, dp)       the values of MPFS_Partition of a partition, in the format of the standalone path
  partition_package(...)          MPFS_Partition of a partition: the format of the standalone path (emit/partition.py)
                                  and the sections that only a system gives
  partition_defsyms(data)         its list of link symbols
  console_divisor(clock, baud)    the integer divisor and the fraction (64ths) of an MMUART

A partition of a system is a secondary image (the boot loader, or `./x hw initialize` in the lab, sets the MSS
up), so its runtime programs the divisor of its console and touches no SYSREG register. The divisor is that of
the AHB/APB clock of the XML, the clock the MSS runs on once it is switched to its PLL.
"""
from fractions import Fraction

from gen_ada import ada

from .. import target
from ..derive import Derived, DerivedPartition
from ..derive.placement import itim_name
from ..model import Partition
from .partition import PartitionData, Span, constant, hexa, render_defsyms, render_package
from .stamps import Stamps

SCRIPT = "config/gen/mpfs_gen"
BAUD = 115200
SECONDARY = 0
MEMORIES = {"envm": target.ENVM_ORIGIN, "lim": target.LIM_ORIGIN, "scratchpad": target.SCRATCHPAD_ORIGIN}


def console_divisor(clock: Fraction | int, baud: int = BAUD) -> tuple[int, int]:
    """The divisor of an MMUART for <baud> at the clock <clock> in Hz: the integer part and the fraction in
    64ths, rounded to the nearest 64th (the clock divided by 16 times the baud rate)."""
    sixty_fourths = round(Fraction(clock) * 64 / (16 * baud))
    return sixty_fourths // 64, sixty_fourths % 64


def mixed(name: str) -> str:
    """A name of system.yaml (lower case with underscores) as an Ada identifier in mixed case."""
    ada.identifier(name.upper(), f"the name {name!r}")
    return "_".join(part.capitalize() for part in name.split("_"))


def partition_data(d: Derived, sp: Partition, dp: DerivedPartition) -> PartitionData:
    """The values of MPFS_Partition of the partition <sp> of <d> (<dp> what is derived for it)."""
    spans = {memory: Span(base, 0) for memory, base in MEMORIES.items()}
    itim = [0] * target.NUMBER_OF_HARTS
    for w in dp.windows:
        if w.channel is not None:
            continue
        if w.kind == "fast_text":
            itim[next(h for h in range(target.NUMBER_OF_HARTS) if itim_name(h) == w.memory)] = w.length
        else:
            spans[w.memory] = Span(w.origin, w.length)
    console = next((b.base for b in dp.blocks if b.name == sp.console), 0)
    dlr, dfr = console_divisor(d.clocks.ahb) if console else (0, 0)
    ways = d.l2.ways
    return PartitionData(
        mask=dp.mask, role=SECONDARY, console_name=sp.console, console_base=console, console_init=1,
        console_divisor=dlr, console_fraction=dfr, stack_size=sp.stacks.main,
        interrupt_stack_size=sp.stacks.interrupt, secondary_stack_size=sp.stacks.secondary,
        cache_ways=ways.cache, lim_ways=ways.lim, scratchpad_ways=ways.scratchpad,
        envm=spans["envm"], lim=spans["lim"], scratchpad=spans["scratchpad"], dtim_length=0,
        itim_length=tuple(itim), rtc_toggle_hz=d.clocks.rtc_toggle)


def partition_defsyms(data: PartitionData) -> str:
    return render_defsyms(data, SCRIPT)


def _string(name: str, value: str) -> list[str]:
    return [f"   {name} : constant String :=", f"     \"{value}\";"]


def _system_sections(d: Derived, sp: Partition, dp: DerivedPartition, stamps_lines: list[str]) -> list[str]:
    """The sections of MPFS_Partition that only a system description gives."""
    out: list[str] = []
    out += ada.banner("System")
    out += [""]
    out += ada.comment(f"The partition {sp.name} of the system: its CPUs, its privilege and its AMP context.")
    out += constant("CPU_Count", str(len(dp.cpu_to_hart)), "CPU k (from 1) runs on hart CPU_To_Hart (k).")
    out += ["   CPU_To_Hart              : constant array (1 .. CPU_Count) of Natural :=",
            f"     [{', '.join(str(h) for h in dp.cpu_to_hart)}];"]
    out += constant("Privilege_User", "1" if sp.priv == "u" else "0",
                    "1 the application runs in U mode, 0 in M mode with the kernel.")
    out += constant("Monitor", "1" if sp.monitor else "0",
                    "1 the partition supervises the system; the PMP checks leave its M mode unrestricted.")
    out += constant("Context", {"": "0", "A": "1", "B": "2"}[dp.context],
                    "The AMP context of its harts: 0 none, 1 A, 2 B.")
    out += [""]

    out += ada.banner("Channels")
    out += [""]
    out += ada.comment("The channels the partition is an end of: origin and length of the window, whether the "
                       "other end has a doorbell. No linker script places them; the code addresses them.")
    channels = {ch.name: ch for ch in d.system.ipc}
    for w in dp.windows:
        if w.channel is None:
            continue
        name = f"IPC_{mixed(w.channel)}"
        peer = next(o for o in w.owners if o != sp.name) if len(set(w.owners)) > 1 else sp.name
        out += constant(f"{name}_Origin", hexa(w.origin), f"The channel {w.channel} with {peer}.")
        out += constant(f"{name}_Length", hexa(w.length))
        out += [f"   {name + '_Doorbell':<24} :",
                f"     constant Boolean := {'True' if channels[w.channel].doorbell else 'False'};"]
    out += [""]

    out += ada.banner("Peripherals")
    out += [""]
    out += ada.comment("The peripherals of the partition and its console at the address APBBUS_CR gives them "
                       "(the LO or the HI bus), in whole pages; the release masks of its clocks and resets.")
    for b in dp.blocks:
        out += constant(f"{b.name.upper()}_Base", hexa(b.base), f"{b.block}.")
        out += constant(f"{b.name.upper()}_Length", hexa(b.length))
    out += constant("Clock_Release_Mask", hexa(dp.peripherals.clock_mask), "The bits of SUBBLK_CLOCK_CR.")
    out += constant("Reset_Release_Mask", hexa(dp.peripherals.reset_mask), "The bits of SOFT_RESET_CR.")
    out += ["", "   type Address_Word is mod 2 ** 64;",
            "   type Address_Words is array (Positive range <>) of Address_Word;", "",
            "   Owned_Bases : constant Address_Words :=",
            "     [" + ", ".join(f"{b.name.upper()}_Base" for b in dp.blocks) + "];"]
    out += ada.comment("Whether the partition owns the peripheral at <Base>.")
    out += ["   function Owns (Base : Address_Word) return Boolean is",
            "     (for some Owned of Owned_Bases => Owned = Base);", ""]

    out += ada.banner("Interrupts")
    out += [""]
    out += ada.comment("The PLIC sources of the partition, enabled in the M-mode PLIC contexts of its harts; "
                       "the local interrupts of its harts.")
    for src in dp.interrupts.sources:
        out += constant(f"PLIC_{src.name}", str(src.number))
    out += constant("PLIC_Context_Count", str(len(dp.interrupts.contexts)))
    out += ["   PLIC_Contexts            :",
            "     constant array (1 .. PLIC_Context_Count) of Natural :=",
            "     [" + ", ".join(str(c) for c in dp.interrupts.contexts) + "];"]
    for name, number in dp.interrupts.local:
        out += constant(f"Local_{name}", str(number))
    out += [""]

    out += ada.banner("PMP")
    out += [""]
    pr = d.protection
    applied = bool(pr and pr.applied)
    out += ada.comment("The unlocked PMP entries of each hart of the partition, which its kernel sets in M mode "
                       "after the locked ones that the boot loader sets: the allow list of U mode. A dev image "
                       "sets no PMP register and has none.")
    out += [f"   PMP_Applied : constant Boolean := {'True' if applied else 'False'};", "",
            "   type PMP_Address is mod 2 ** 64;",
            "   type PMP_Entry is record",
            "      Index : Natural;",
            "      Cfg   : Natural;",
            "      Addr  : PMP_Address;",
            "   end record;",
            "   type PMP_Entries is array (Positive range <>) of PMP_Entry;", ""]
    for hart in dp.harts:
        entries = pr.hart(hart).unlocked if pr is not None and applied else ()
        if not entries:
            out += [f"   PMP_Hart_{hart} : constant PMP_Entries (1 .. 0) :=",
                    "     [others => (Index => 0, Cfg => 0, Addr => 0)];"]
            continue
        out += [f"   PMP_Hart_{hart} : constant PMP_Entries :="]
        for i, e in enumerate(entries):
            lead = "[" if i == 0 else " "
            end = "];" if i == len(entries) - 1 else ","
            out.append(f"     {lead}(Index => {e.index}, Cfg => {hexa(e.cfg)}, Addr => {hexa(e.addr)}){end}")
    out += [""]
    out += stamps_lines
    return out


def stamps_section(stamps: Stamps, system_hash: str) -> list[str]:
    """The section of the hash stamps."""
    out = ada.banner("Stamps")
    out += [""]
    out += ada.comment("The SHA-256 of the MSS Configurator XML and of system.yaml, the version of the "
                       "generator (git describe) and System_Hash, the SHA-256 of the canonical system.json.")
    out += _string("XML_SHA256", stamps.xml_sha256)
    out += _string("YAML_SHA256", stamps.yaml_sha256)
    out += _string("Generator_Version", stamps.generator_version)
    out += _string("System_Hash", system_hash)
    out += [""]
    return out


def partition_package(d: Derived, sp: Partition, dp: DerivedPartition, data: PartitionData, stamps: Stamps,
                      system_hash: str) -> str:
    """MPFS_Partition of the partition <sp> with the values <data> and the hash stamps."""
    inputs = (f"the system description {stamps.yaml} and the MSS Configurator XML {stamps.xml} "
              f"(partition {sp.name})")
    lines = _system_sections(d, sp, dp, stamps_section(stamps, system_hash))
    return render_package(data, SCRIPT, inputs, lines)
