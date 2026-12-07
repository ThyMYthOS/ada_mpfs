# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req RTS-019, RTS-022
"""The partition data of one image: the package MPFS_Partition and the list of its link symbols.

The format is the contract between the two paths that write partition data and what reads them (the runtime,
its linker scripts and start code, the build; config/README.md). config/gen/standalone.py writes it from the
parameters of `./x build` for an image without a system description, the emitters of the configuration
generator from a derived system (emit/ada.py). Both fill PartitionData and render it here, so that the two give
the same text for the same values.

  PartitionData                       the values of one partition
  symbols(part)                       the link symbols (name, value) in the order of VALUE_SYMBOLS
  render_defsyms(part, script)        the list mpfs_partition.defsyms
  render_package(part, script, inputs, system)
                                      the package; <system> are the lines of the sections that only a system
                                      description gives (emit/ada.py), placed before the checks
  hexa, constant, check               an Ada based literal, a named number, a check
"""
from collections.abc import Sequence
from dataclasses import dataclass

from gen_ada import ada, spdx

from ..target import (
    CONSOLE_MMUART,
    CONSOLE_NONE,
    CONSOLE_RAM_FIFO,
    DTIM_MAX,
    DTIM_ORIGIN,
    ENVM_LENGTH,
    ENVM_ORIGIN,
    ITIM_MAX,
    ITIM_ORIGIN,
    ITIM_WINDOW,
    LIM_ORIGIN,
    MAX_LIM_WAYS,
    NUMBER_OF_HARTS,
    SCRATCHPAD_ORIGIN,
    WAY_SIZE,
    WAYS,
)

PACKAGE_NAME = "mpfs_partition.ads"
DEFSYMS_NAME = "mpfs_partition.defsyms"

# The link symbols that the partition data set (this order is the order of the list), and the symbols
# that the placement script defines. The second list is the part of the interface that the data does
# not carry; it is here so that the contract has one list (config/README.md) and a test can check that
# the linker scripts still define each of them.
VALUE_SYMBOLS = (
    "__mpfs_harts_mask", "__mpfs_boot_role", "__stack_size", "__interrupt_stack_size",
    "__mpfs_console_base", "__mpfs_console_init", "__mpfs_console_dlr", "__mpfs_console_dfr",
    "MPFS_ENVM_ORIGIN", "MPFS_ENVM_LENGTH", "MPFS_DTIM_LENGTH",
    "MPFS_E51_ITIM_LENGTH", "MPFS_U54_1_ITIM_LENGTH", "MPFS_U54_2_ITIM_LENGTH",
    "MPFS_U54_3_ITIM_LENGTH", "MPFS_U54_4_ITIM_LENGTH",
    "MPFS_LOCAL_ITIM_ORIGIN", "MPFS_LOCAL_ITIM_LENGTH",
    "MPFS_LIM_ORIGIN", "MPFS_LIM_LENGTH", "MPFS_SCRATCHPAD_ORIGIN", "MPFS_SCRATCHPAD_LENGTH",
    "MPFS_DDR_CACHED_LENGTH", "MPFS_DDR_NC_LENGTH", "MPFS_DDR_WCB_LENGTH",
)
LAYOUT_SYMBOLS = (
    "__data_load", "__data_start", "__data_end", "__bss_start", "__bss_end", "__heap_start",
    "__heap_end", "__stack_end", "__interrupt_stack_start", "__interrupt_stack_end",
    "__global_pointer$", "__eh_frame_start", "__eh_frame_end",
)


@dataclass(frozen=True, slots=True)
class Span:
    """The origin and the length of a window in bytes."""
    origin: int
    length: int


@dataclass(frozen=True, slots=True)
class PartitionData:
    """The values of one partition. <envm>, <lim> and <scratchpad> are its windows in the memories that the
    partitions share (length 0 at the base of the memory for none); <itim_length> the length of its window in
    the ITIM of each hart (0 for a hart it does not have); <omit> a link symbol to leave out (a test seam)."""
    mask: int
    role: int
    console_name: str
    console_base: int
    console_init: int
    console_divisor: int
    console_fraction: int
    stack_size: int
    interrupt_stack_size: int
    secondary_stack_size: int
    cache_ways: int
    lim_ways: int
    scratchpad_ways: int
    envm: Span
    lim: Span
    scratchpad: Span
    dtim_length: int
    itim_length: tuple[int, ...]
    rtc_toggle_hz: int
    omit: str | None = None

    @property
    def console_kind(self) -> int:
        return {"none": CONSOLE_NONE, "ram_fifo": CONSOLE_RAM_FIFO}.get(self.console_name, CONSOLE_MMUART)

    @property
    def local_hart(self) -> int:
        """The lowest hart of the mask: the one whose ITIM the generic window `local_itim` stands for."""
        for hart in range(NUMBER_OF_HARTS):
            if self.mask >> hart & 1:
                return hart
        return 0

    @property
    def local_itim(self) -> Span:
        """The generic ITIM window. A window of length 0 keeps the origin of the E51 window, so that an image
        without ITIM does not depend on the hart (the length alone decides)."""
        length = self.itim_length[self.local_hart]
        if length == 0:
            return Span(ITIM_ORIGIN, 0)
        return Span(ITIM_ORIGIN + ITIM_WINDOW * self.local_hart, length)


def symbols(part: PartitionData) -> list[tuple[str, str]]:
    """(name, value) in the order of VALUE_SYMBOLS, without the one <part>.omit names."""
    local = part.local_itim
    values = {
        "__mpfs_harts_mask": str(part.mask),
        "__mpfs_boot_role": str(part.role),
        "__stack_size": str(part.stack_size),
        "__interrupt_stack_size": str(part.interrupt_stack_size),
        "__mpfs_console_base": hex(part.console_base),
        "__mpfs_console_init": str(part.console_init),
        "__mpfs_console_dlr": str(part.console_divisor),
        "__mpfs_console_dfr": str(part.console_fraction),
        "MPFS_ENVM_ORIGIN": hex(part.envm.origin),
        "MPFS_ENVM_LENGTH": hex(part.envm.length),
        "MPFS_DTIM_LENGTH": hex(part.dtim_length),
        "MPFS_E51_ITIM_LENGTH": hex(part.itim_length[0]),
        "MPFS_U54_1_ITIM_LENGTH": hex(part.itim_length[1]),
        "MPFS_U54_2_ITIM_LENGTH": hex(part.itim_length[2]),
        "MPFS_U54_3_ITIM_LENGTH": hex(part.itim_length[3]),
        "MPFS_U54_4_ITIM_LENGTH": hex(part.itim_length[4]),
        "MPFS_LOCAL_ITIM_ORIGIN": hex(local.origin),
        "MPFS_LOCAL_ITIM_LENGTH": hex(local.length),
        "MPFS_LIM_ORIGIN": hex(part.lim.origin),
        "MPFS_LIM_LENGTH": hex(part.lim.length),
        "MPFS_SCRATCHPAD_ORIGIN": hex(part.scratchpad.origin),
        "MPFS_SCRATCHPAD_LENGTH": hex(part.scratchpad.length),
        "MPFS_DDR_CACHED_LENGTH": "0",
        "MPFS_DDR_NC_LENGTH": "0",
        "MPFS_DDR_WCB_LENGTH": "0",
    }
    return [(name, values[name]) for name in VALUE_SYMBOLS if name != part.omit]


def hexa(value: int) -> str:
    """An Ada based literal, upper case, with digit groups of four."""
    digits = f"{value:X}"
    if len(digits) > 4:
        digits = digits.zfill((len(digits) + 3) // 4 * 4)
        digits = "_".join(digits[i:i + 4] for i in range(0, len(digits), 4))
    return f"16#{digits}#"


def render_defsyms(part: PartitionData, script: str) -> str:
    """The list of link symbols of <part>, written by <script>."""
    out = spdx.header("shell", "Apache-2.0")
    out += "#\n"
    out += "".join(f"# {line}\n" for line in (
        f"The link symbols of the partition, one NAME=VALUE per line, written by {script}.",
        "Each is a --defsym of the link. The layout symbols come from the placement script.",
        "Do not edit: run the generator (CI fails if a committed copy is not current)."))
    out += "".join(f"{name}={value}\n" for name, value in symbols(part))
    return out


def constant(name: str, value: str, text: str = "", width: int = 24) -> list[str]:
    """A named number, with a comment below it if <text>."""
    line = f"   {name:<{width}} : constant := {value};"
    return [line] + ada.comment(text, "   ") if text else [line]


def check(name: str, condition: str, message: str, width: int = 24) -> list[str]:
    """A check as a flat static constant and the pragma on it."""
    return [f"   {name:<{width}} : constant Boolean :=",
            f"     {condition};",
            "   pragma Compile_Time_Error",
            f"     ({name},",
            f"      \"{message}\");", ""]


def render_package(part: PartitionData, script: str, inputs: str, system: Sequence[str] = ()) -> str:
    """The package MPFS_Partition of <part>, generated by <script> from <inputs> (a noun phrase); <system> are
    the lines of the sections that only a system description gives, before the checks."""
    out = spdx.header("ada", "Apache-2.0").splitlines()
    out += ["--", *ada.comment(ada.generated_notice(script, inputs), "")]
    out += ["--", *ada.comment(
        "The partition data of one image and the checks on them. The package is pure and has no "
        "body: the values are named numbers, the checks are flat static constants, each with a "
        "Compile_Time_Error on it, because GNAT ignores one whose condition is not static. The "
        "linker scripts and the start code read the same values as link symbols, which the "
        "list mpfs_partition.defsyms carries.", "")]
    out += ["", *ada.comment(
        "The check on the clock reads Clock_Frequency of the runtime, of which Ada.Real_Time.Time_Unit is "
        "the reciprocal. It is read from System.BB.Board_Parameters (pure, in every variant) and not from "
        "Ada.Real_Time, which is not pure and which the light profile does not have.", "")]
    out += ["", "pragma Warnings (Off, \"*internal GNAT unit*\");",
            "pragma Warnings (Off, \"*non-portable*\");",
            "with System.BB.Board_Parameters;",
            "pragma Warnings (On, \"*internal GNAT unit*\");",
            "pragma Warnings (On, \"*non-portable*\");",
            "", "package MPFS_Partition is", "", "   pragma Pure;", ""]

    out += ada.banner("Harts")
    out += [""]
    out += constant("Harts_Mask", hexa(part.mask), "Bit n is hart n: bit 0 is the E51, bits 1 to 4 are the U54 cores.")
    out += constant("Boot_Role", str(part.role),
                    "1 primary (the image sets the MSS up), 0 secondary (it is set up) (__mpfs_boot_role).")
    out += constant("Hart_E51", "16#01#", "The E51 in a mask.")
    out += constant("Hart_U54", "16#1E#", "The U54 cores in a mask.")
    out += [""]

    out += ada.banner("Console")
    out += [""]
    out += constant("Console_None", str(CONSOLE_NONE))
    out += constant("Console_MMUART", str(CONSOLE_MMUART))
    out += constant("Console_RAM_FIFO", str(CONSOLE_RAM_FIFO))
    out += constant("Console_Kind", str(part.console_kind), f"The console is {part.console_name}.")
    out += constant("Console_Base", hexa(part.console_base), "The base of the MMUART; 0 without one.")
    out += constant("Console_Init", str(part.console_init),
                    "1 the runtime brings the port up (clock and reset too on a primary image); 0 it is done.")
    out += constant("Console_Divisor", str(part.console_divisor), "The integer divisor of the baud rate.")
    out += constant("Console_Fraction", str(part.console_fraction), "The fraction in 64ths of the divisor.")
    out += [""]

    out += ada.banner("Stacks")
    out += [""]
    out += constant("Stack_Size", str(part.stack_size), "Bytes, the stack of the environment task.")
    out += constant("Interrupt_Stack_Size", str(part.interrupt_stack_size), "Bytes, per hart.")
    out += constant("Secondary_Stack_Size", str(part.secondary_stack_size),
                    "Bytes, the secondary stack of the environment task. Not a link symbol: the "
                    "runtime takes the default of its profile, so only the check reads it.")
    out += [""]

    out += ada.banner("Memory")
    out += [""]
    out += constant("L2_Ways", str(WAYS), "The L2 is 16 ways of 128 KB.")
    out += constant("Cache_Ways", str(part.cache_ways))
    out += constant("LIM_Ways", str(part.lim_ways), "Ways used as LIM (L2 addressed as SRAM).")
    out += constant("Scratchpad_Ways", str(part.scratchpad_ways))
    out += constant("Max_LIM_Ways", str(MAX_LIM_WAYS), "At least one way stays cache.")
    out += constant("Way_Size", hexa(WAY_SIZE), "Bytes of one way, 128 KB.")
    out += [""]
    out += ada.comment("The windows of the partition: the origin and the length of each region it owns, a "
                       "length of 0 for one it does not own. The origins of the eNVM, the LIM and the "
                       "scratchpad are link symbols, the bases are those of the memories.")
    out += constant("ENVM_Base", hexa(ENVM_ORIGIN))
    out += constant("ENVM_Size", hexa(ENVM_LENGTH), "The eNVM above the reset vector.")
    out += constant("ENVM_Origin", hexa(part.envm.origin))
    out += constant("ENVM_Length", hexa(part.envm.length))
    out += constant("LIM_Base", hexa(LIM_ORIGIN))
    out += constant("LIM_Origin", hexa(part.lim.origin))
    out += constant("LIM_Length", hexa(part.lim.length))
    out += constant("Scratchpad_Base", hexa(SCRATCHPAD_ORIGIN))
    out += constant("Scratchpad_Origin", hexa(part.scratchpad.origin))
    out += constant("Scratchpad_Length", hexa(part.scratchpad.length))
    out += constant("DTIM_Origin", hexa(DTIM_ORIGIN))
    out += constant("DTIM_Length", hexa(part.dtim_length), "The E51 only.")
    out += constant("DTIM_Max", hexa(DTIM_MAX))
    for hart in range(NUMBER_OF_HARTS):
        out += constant(f"ITIM_Origin_{hart}", hexa(ITIM_ORIGIN + ITIM_WINDOW * hart),
                        f"The ITIM of hart {hart}." if hart in (0, 1) else "")
        out += constant(f"ITIM_Length_{hart}", hexa(part.itim_length[hart]))
    for hart in range(NUMBER_OF_HARTS):
        out += constant(f"ITIM_Max_{hart}", hexa(ITIM_MAX[hart]), "E51: 8 KB, U54: 28 KB." if hart == 0 else "")
    out += constant("SMP_Available", "0", "1 once the runtime has more than one CPU.")
    out += [""]

    out += ada.banner("Clocks")
    out += [""]
    out += ["   package Clocks is"]
    out += ada.comment("The frequency of the RTC clock in Hz, which is what mtime counts (the reference clock "
                       "divided by RTC_CLOCK_CR.PERIOD). The nominal rate, not a measured one.", "      ")
    out += [f"      Rtc_Toggle_Hz : constant := {part.rtc_toggle_hz:_};", "   end Clocks;", ""]

    out += list(system)
    out += ada.banner("Checks")
    out += [""]
    out += ada.comment("Each check is a flat static Boolean constant, then the pragma. A false condition "
                       "costs nothing; a true one stops the compilation with the message.")
    out += [""]
    out += check("Clock_Rate_Mismatch",
                 "System.BB.Board_Parameters.Clock_Frequency /= Clocks.Rtc_Toggle_Hz",
                 "Clock_Frequency of the runtime is not Clocks.Rtc_Toggle_Hz")
    out += check("Mask_Names_No_Hart",
                 "Harts_Mask = 0 or else Harts_Mask > 16#1F#",
                 "the harts mask names no hart or a hart above 4")
    out += check("Mask_Mixes_E51_And_U54",
                 "Harts_Mask mod 2 = 1 and then Harts_Mask / 2 /= 0",
                 "a partition mask must not mix the E51 and U54 harts")
    out += check("Boot_Role_Invalid", "Boot_Role > 1",
                 "__mpfs_boot_role must be 1 (primary) or 0 (secondary)")
    out += check("Stack_Size_Invalid", "Stack_Size = 0 or else Stack_Size mod 16 /= 0",
                 "the stack size must be a non-zero multiple of 16")
    out += check("Interrupt_Stack_Size_Invalid",
                 "Interrupt_Stack_Size = 0 or else Interrupt_Stack_Size mod 16 /= 0",
                 "the interrupt stack size must be a non-zero multiple of 16")
    out += check("Secondary_Stack_Size_Invalid",
                 "Secondary_Stack_Size = 0 or else Secondary_Stack_Size mod 16 /= 0",
                 "the secondary stack size must be a non-zero multiple of 16")
    out += check("Console_RAM_FIFO_Without_SMP",
                 "Console_Kind = Console_RAM_FIFO and then SMP_Available = 0",
                 "the console ram_fifo needs a second hart; SMP does not exist yet")
    out += check("L2_Way_Sum_Not_16",
                 "Cache_Ways + LIM_Ways + Scratchpad_Ways /= L2_Ways",
                 "the L2 ways (cache, LIM, scratchpad) must add up to 16")
    out += check("LIM_Ways_Above_15", "LIM_Ways > Max_LIM_Ways",
                 "at most 15 L2 ways can be LIM: one way stays cache")
    out += check("ENVM_Window_Outside",
                 "ENVM_Origin < ENVM_Base\n       or else ENVM_Origin + ENVM_Length > ENVM_Base + ENVM_Size",
                 "the eNVM window lies outside the eNVM")
    out += check("LIM_Window_Outside",
                 "LIM_Origin < LIM_Base\n       or else LIM_Origin + LIM_Length > LIM_Base + LIM_Ways * Way_Size",
                 "the LIM window lies outside the LIM ways of the L2")
    out += check("Scratchpad_Win_Outside",
                 "Scratchpad_Origin < Scratchpad_Base\n       or else Scratchpad_Origin + Scratchpad_Length >\n"
                 "         Scratchpad_Base + Scratchpad_Ways * Way_Size",
                 "the scratchpad window lies outside the scratchpad ways of the L2")
    out += check("DTIM_Not_On_E51",
                 "DTIM_Length /= 0 and then Harts_Mask mod 2 = 0",
                 "the DTIM exists on the E51 only")
    out += check("DTIM_Too_Large", "DTIM_Length > DTIM_Max",
                 "the DTIM of the E51 is 8 KB at most")
    for hart in range(NUMBER_OF_HARTS):
        kind = "E51" if hart == 0 else f"U54 hart {hart}"
        out += check(f"ITIM_{hart}_Too_Large", f"ITIM_Length_{hart} > ITIM_Max_{hart}",
                     f"the ITIM of {kind} is larger than the ITIM of that hart")
    out[-1:] = []
    out += ["", "end MPFS_Partition;", ""]
    return "\n".join(out)
