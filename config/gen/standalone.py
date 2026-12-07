#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req RTS-019, RTS-022
"""The partition data of one image that is built without the configuration generator (standalone).

  standalone.py --hart e51|u54 [--profile P] [--harts SET | --mask N] [--role primary|secondary|N]
                [--memory lim|scratchpad|envm] [--console C] [--console-init 0|1]
                [--stack-size N] [--interrupt-stack-size N] [--secondary-stack-size N]
                [--cache-ways N] [--lim-ways N] [--scratchpad-ways N]
                [--itim-length N] [--dtim-length N] [--rtc-toggle-hz N]
                [--envm-origin A] [--lim-origin A] [--scratchpad-origin A] [--omit SYMBOL]
                [--check] [--output FILE] [--defsyms FILE]

Two files come out of the parameters of `./x build`:

  the package MPFS_Partition (--output, default build/partition/mpfs_partition.ads): the values of the
  partition as named numbers and the checks on them as flat static constants and `pragma
  Compile_Time_Error` (a non-static condition is silently ignored by GNAT, so there is none). The
  package is `pragma Pure` and has no body.

  the list of link symbols (--defsyms, default next to --output: mpfs_partition.defsyms), one
  NAME=VALUE per line: the --defsym values of the link, in a fixed order.

The format of both is the contract with the configuration generator, which writes the same two
files from a system description; this tool is the path that needs no description (config/README.md).
Both outputs are deterministic (no time stamp, a fixed order), so --check compares byte for byte.

The tool refuses what it cannot write: an unknown name, a value that is no number. It does NOT refuse a
value that violates a rule of the hardware (a mask of E51 and U54 harts, a stack size that is not a
multiple of 16, a console that needs more than one hart, more L2 ways than there are): that is the
job of the checks in the package, so that the build of the image fails in the compiler with the
message of the check, in the same way for every generator. --omit leaves one link symbol out, a test
seam of the negative builds (the link must fail); --envm-origin, --lim-origin and --scratchpad-origin move
the window of the image in its memory, a test seam of the checks of the windows (an image of this tool
takes its whole memory).

Exit status: 0 ok (with --check: current), 1 not current (--check), 2 invalid arguments.
"""
import argparse
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / "tools")]
from gen_ada import cli, errors
from mpfs_gen.emit import partition as format_

# The format of the partition data, shared with the emitters of the configuration generator, and the facts of
# the chip and the defaults of the runtime, shared with the reader of system.yaml.
from mpfs_gen.emit.partition import (  # noqa: F401 (LAYOUT_SYMBOLS: the contract, read by the tests)
    DEFSYMS_NAME,
    LAYOUT_SYMBOLS,
    VALUE_SYMBOLS,
    PartitionData,
    Span,
)
from mpfs_gen.target import (
    CONSOLE_CHOICES,
    CONSOLES,
    DEFAULT_STACK_SIZE,
    ENVM_LENGTH,
    ENVM_ORIGIN,
    HARTS,
    INTERRUPT_STACK,
    LIM_ORIGIN,
    MEMORY_PROFILES,
    MEMORY_WAYS,
    NUMBER_OF_HARTS,
    PROFILES,
    RUNTIME_CLOCK_HZ,
    SCRATCHPAD_ORIGIN,
    SECONDARY_STACK,
    WAY_SIZE,
    default_console,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "build" / "partition" / "mpfs_partition.ads"
TOOL = "standalone"
SCRIPT = "config/gen/standalone.py"

ROLES = {"primary": 1, "secondary": 0}

# The RTC clock, which mtime counts: the 125 MHz reference clock divided by RTC_CLOCK_CR.PERIOD (125).
# The runtime's Clock_Frequency (System.BB.Board_Parameters, Ada.Real_Time.Time_Unit = 1.0 / Clock_Frequency)
# is 1 MHz, and the package checks that the partition says the same. It is the nominal rate that is
# compared, not the measured one (the board counts 997,252 ticks per second, docs/lab/results/p1.md).
DEFAULT_RTC_TOGGLE_HZ = RUNTIME_CLOCK_HZ

def number(text: str) -> int:
    """A non-negative integer in decimal or with 0x (Python's int with base 0, underscores allowed)."""
    try:
        value = int(text, 0)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not an integer") from None
    if value < 0:
        raise argparse.ArgumentTypeError(f"{text!r} is negative")
    return value


def hart_set(text: str) -> int:
    """The mask of a set of harts 0 to 4: N, N-M or a comma list of those."""
    mask = 0
    for item in text.split(","):
        low, dash, high = item.partition("-")
        try:
            first, last = int(low), int(high) if dash else int(low)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{text!r} is not a set of harts (0-4, e.g. 1, 1-4 or 1,3)") from None
        if not 0 <= first <= last < NUMBER_OF_HARTS:
            raise argparse.ArgumentTypeError(f"{text!r} is not a set of harts 0 to 4 (e.g. 1, 1-4 or 1,3)")
        for hart in range(first, last + 1):
            mask |= 1 << hart
    return mask


def lowest_hart(mask: int) -> int:
    """The lowest hart of <mask>, 0 for none: the hart whose MMUART is the default console."""
    return next((hart for hart in range(NUMBER_OF_HARTS) if mask >> hart & 1), 0)


def role(text: str) -> int:
    """primary, secondary, or the number itself (the check in the package refuses a value above 1)."""
    return ROLES[text] if text in ROLES else number(text)


class Partition:
    """The values of one partition: what the parameters say, and what follows from them."""

    def __init__(self, args: argparse.Namespace):
        self.hart = args.hart
        self.profile = args.profile
        self.memory = args.memory
        if args.mask is not None:
            self.mask = args.mask
        elif args.harts is not None:
            self.mask = args.harts
        else:
            self.mask = 1 if args.hart == "e51" else 2
        self.role = args.role
        self.console_name = args.console or default_console(lowest_hart(self.mask))
        self.console_init = args.console_init
        self.stack_size = args.stack_size
        self.interrupt_stack_size = (INTERRUPT_STACK[args.profile] if args.interrupt_stack_size is None
                                     else args.interrupt_stack_size)
        self.secondary_stack_size = (SECONDARY_STACK[args.profile] if args.secondary_stack_size is None
                                     else args.secondary_stack_size)
        cache, lim, scratchpad = MEMORY_WAYS[args.memory]
        self.cache_ways = cache if args.cache_ways is None else args.cache_ways
        self.lim_ways = lim if args.lim_ways is None else args.lim_ways
        self.scratchpad_ways = scratchpad if args.scratchpad_ways is None else args.scratchpad_ways
        self.dtim_length = args.dtim_length
        self.itim_length = [args.itim_length if self.mask >> h & 1 else 0 for h in range(NUMBER_OF_HARTS)]
        self.rtc_toggle_hz = args.rtc_toggle_hz
        self.envm_origin = args.envm_origin
        self.lim_origin = args.lim_origin
        self.scratchpad_origin = args.scratchpad_origin
        self.omit = args.omit

    @property
    def lim_length(self) -> int:
        return self.lim_ways * WAY_SIZE

    @property
    def scratchpad_length(self) -> int:
        return self.scratchpad_ways * WAY_SIZE

    def data(self) -> PartitionData:
        """The partition data: the whole memories, the console of the table of target.py."""
        base, dlr, dfr = CONSOLES.get(self.console_name, (0, 22, 0))
        return PartitionData(
            mask=self.mask, role=self.role, console_name=self.console_name, console_base=base,
            console_init=self.console_init, console_divisor=dlr, console_fraction=dfr,
            stack_size=self.stack_size, interrupt_stack_size=self.interrupt_stack_size,
            secondary_stack_size=self.secondary_stack_size, cache_ways=self.cache_ways, lim_ways=self.lim_ways,
            scratchpad_ways=self.scratchpad_ways, envm=Span(self.envm_origin, ENVM_LENGTH),
            lim=Span(self.lim_origin, self.lim_length), scratchpad=Span(self.scratchpad_origin, self.scratchpad_length),
            dtim_length=self.dtim_length, itim_length=tuple(self.itim_length), rtc_toggle_hz=self.rtc_toggle_hz,
            omit=self.omit)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="standalone.py", description=__doc__.split("\n")[0])
    p.add_argument("--hart", required=True, choices=HARTS, help="hart class of the image")
    p.add_argument("--profile", choices=PROFILES, default="light", help="runtime profile (secondary stack default)")
    sel = p.add_mutually_exclusive_group()
    sel.add_argument("--harts", type=hart_set, help="the harts 0-4 of the partition (default: hart 0 for the E51, "
                     "hart 1 for the U54)")
    sel.add_argument("--mask", type=number, help="the mask itself (a test seam for masks the set cannot say)")
    p.add_argument("--role", type=role, default=1,
                   help="primary (the default; 1): the image sets the MSS up itself, however it is loaded, and a "
                        "console with init 1 clocks and releases its MMUART; secondary (0): the MSS is set up "
                        "already (by mpfs_boot, or in the lab by the stand-ins of ./x hw) and SYSREG is never "
                        "touched; or the number of __mpfs_boot_role")
    p.add_argument("--memory", choices=MEMORY_PROFILES, default="lim", help="memory profile (placement script)")
    p.add_argument("--console", choices=CONSOLE_CHOICES, help="default: the MMUART of the lowest hart of the mask (hart n: mmuartn)")
    p.add_argument("--console-init", type=int, choices=(0, 1), default=1,
                   help="1 the runtime brings the MMUART up (divisor, format, FIFOs, and on a primary image the clock "
                        "and the reset), 0 whoever set the MSS up has done all of it")
    p.add_argument("--stack-size", type=number, default=DEFAULT_STACK_SIZE)
    p.add_argument("--interrupt-stack-size", type=number, help="default: that of the profile")
    p.add_argument("--secondary-stack-size", type=number, help="default: that of the profile")
    p.add_argument("--cache-ways", type=number, help="L2 ways used as cache (default: by memory profile)")
    p.add_argument("--lim-ways", type=number, help="L2 ways used as LIM (default: 15 at reset)")
    p.add_argument("--scratchpad-ways", type=number, help="L2 ways used as scratchpad (default: by memory profile)")
    p.add_argument("--itim-length", type=number, default=0, help="bytes of ITIM of each hart of the partition")
    p.add_argument("--dtim-length", type=number, default=0, help="bytes of DTIM (E51)")
    p.add_argument("--rtc-toggle-hz", type=number, default=DEFAULT_RTC_TOGGLE_HZ,
                   help="frequency of the RTC clock (mtime) in Hz (default: 1 MHz; the runtime has to agree)")
    p.add_argument("--envm-origin", type=number, default=ENVM_ORIGIN,
                   help="the origin of the eNVM window (test seam; default: the base of the eNVM)")
    p.add_argument("--lim-origin", type=number, default=LIM_ORIGIN,
                   help="the origin of the LIM window (test seam; default: the base of the LIM)")
    p.add_argument("--scratchpad-origin", type=number, default=SCRATCHPAD_ORIGIN,
                   help="the origin of the scratchpad window (test seam; default: the base of the scratchpad)")
    p.add_argument("--omit", choices=VALUE_SYMBOLS, help="leave this link symbol out (test seam: the link must fail)")
    cli.add_check(p, "compare with the committed outputs instead of writing them")
    cli.add_output(p, DEFAULT_OUTPUT, "the package (default: build/partition/mpfs_partition.ads)")
    p.add_argument("--defsyms", type=Path, help=f"the list of link symbols (default: {DEFSYMS_NAME} next to --output)")
    return p


def render_package(part: Partition) -> str:
    """MPFS_Partition of <part>."""
    return format_.render_package(part.data(), SCRIPT, "the parameters of the build of this image (hart, profile, "
                                  "console, memory profile and stack sizes)")


def render_defsyms(part: Partition) -> str:
    """The list of link symbols of <part>."""
    return format_.render_defsyms(part.data(), SCRIPT)


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    part = Partition(args)
    package = render_package(part)
    defsyms = render_defsyms(part)
    list_path = args.defsyms or args.output.with_name(DEFSYMS_NAME)
    if args.check:
        status = cli.check_output(package, args.output, tool=TOOL, command=SCRIPT)
        return max(status, cli.check_output(defsyms, list_path, tool=TOOL, command=SCRIPT))
    cli.write_output(package, args.output)
    cli.write_output(defsyms, list_path)
    return errors.OK


if __name__ == "__main__":
    sys.exit(errors.run(main, TOOL, sys.argv[1:]))
