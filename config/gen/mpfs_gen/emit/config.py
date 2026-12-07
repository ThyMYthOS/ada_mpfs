# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-022
"""MPFS_Config: the register values of the MSS of a system as aggregates of the register package MPFS_Registers.

  registers(d, config, pac)   the registers of MPFS_Config: per child, each register of the XML that has a register
                              of the package to go to, and the values derived for the L2 and RAM_SHUTDOWN_CR
  packages(...)               the text of mpfs_config.ads and of each child by file name

A register of the XML gets the RW fields of the XML, as Microchip's generator composes the register (the value of
the reader), and every other component keeps the default of the package (`others => <>`). The register it goes to
is the one of the SVD that the reader checks its layout against, except for the three blocks that the XML describes
with the layout of another one: the MSS PLL (the layout of CFG_DDR_SGMII_PHY.PLL_*_MAIN, written to IOSCB_PLL_MSS,
mss_pll.c) and the clock multiplexers of the MSS and of the SGMII (written to IOSCB_CFM_MSS and IOSCB_CFM_SGMII,
mss_pll.c). The children and the sections of the XML in them:

  Clocks     mss_clocks/mss_sys (SYSREG), mss_clocks/mss_cfm, mss_clocks/sgmii_cfm
  PLL        mss_clocks/mss_pll
  IO         mss_io/io_mux (SYSREG and SCB_REGS)
  L2         WAY_ENABLE of the split of the derived system, the way masks of the XML
  APB        mss_memory_map/apb_split (APBBUS_CR)
  SGMII_Off  mss_sgmii/tip, the values of the SGMII block that the boot software writes (mss_sgmii.c)
  General    mss_general/mss_peripherals (GPIO_CR), RAM_SHUTDOWN_CR of the derived system

Left out: a register of the three blocks that the package does not have (IMIRROR_TRIM of mss_cfm, which
mss_pll.c does not write either), the registers the configurator keeps for the software only (the clock rates, the PMP and MPU tables,
which the boot table carries, CONFIGURED_PERIPHERALS), the alternative IO multiplexing of mss_io/io_mux_alt, the
DDR, and the bus error unit (no input gives its values).
"""
from dataclasses import dataclass

from gen_ada import ada, pacread

from ..derive import Derived
from ..model import MssConfiguration, XmlRegister
from .stamps import Stamps, ada_header, ada_stamps

ROOT_UNIT = "MPFS_Config"

# (child, section of the XML, the peripheral of the package its registers go to: None for that of the SVD name of
# the register, which the reader checks the layout against)
SECTIONS = (
    ("Clocks", "mss_clocks/mss_sys", None),
    ("Clocks", "mss_clocks/mss_cfm", "IOSCB_CFM_MSS"),
    ("Clocks", "mss_clocks/sgmii_cfm", "IOSCB_CFM_SGMII"),
    ("PLL", "mss_clocks/mss_pll", "IOSCB_PLL_MSS"),
    ("IO", "mss_io/io_mux", None),
    ("APB", "mss_memory_map/apb_split", None),
    ("SGMII_Off", "mss_sgmii/tip", None),
    ("General", "mss_general/mss_peripherals", None),
)
CHILDREN = ("Clocks", "PLL", "IO", "L2", "APB", "SGMII_Off", "General")
# A register of the XML whose register in the package has another name: mss_pll.c writes
# LIBERO_SETTING_SGMII_REFCLKMUX to MSS_SCB_CFM_SGMII_MUX->RFCKMUX.
RENAMED = {("mss_clocks/sgmii_cfm", "REFCLKMUX"): "RFCKMUX"}
# The way masks of the XML (derive/waymask.py) by the register of L2_CACHE they go to.
WAY_MASK = {"AXI4_PORT_0": "AXI4_SLAVE_PORT_0", "AXI4_PORT_1": "AXI4_SLAVE_PORT_1",
            "AXI4_PORT_2": "AXI4_SLAVE_PORT_2", "AXI4_PORT_3": "AXI4_SLAVE_PORT_3"}


@dataclass(frozen=True, slots=True)
class ConfigRegister:
    """A register of MPFS_Config: <child> the child package, <name> the name of the constant, <source> where the
    value comes from (section/name of the XML, or `derived ...`), <xml> the register of the XML (None for a derived
    value), <reg> the register of the package, <value> the value, <mask> the bits it gives (the RW fields)."""
    child: str
    name: str
    source: str
    xml: XmlRegister | None
    reg: pacread.Register
    value: int
    mask: int

    @property
    def target(self) -> str:
        return f"{self.reg.peripheral}.{self.reg.name}"


def rw_mask(reg: XmlRegister) -> int:
    """The bits of the RW fields of a register of the XML (the fields its value is made of)."""
    mask = 0
    for f in reg.fields:
        if f.value is not None:
            mask |= ((1 << f.bits.width) - 1) << f.bits.offset
    return mask


def _target(reg: XmlRegister, peripheral: str | None, pac: pacread.Pac) -> pacread.Register | None:
    if peripheral is not None:
        name = RENAMED.get((reg.section, reg.name), reg.name)
        return pac.registers.get((peripheral, name))
    if reg.svd is None:
        return None
    periph, _, name = reg.svd.partition(".")
    return pac.register(periph, name)


def registers(d: Derived, config: MssConfiguration, pac: pacread.Pac) -> list[ConfigRegister]:
    """The registers of MPFS_Config in the order of CHILDREN, within a child in the order of the XML."""
    found: dict[str, list[ConfigRegister]] = {child: [] for child in CHILDREN}
    for child, section, peripheral in SECTIONS:
        for reg in config.section(section):
            mask = rw_mask(reg)
            target = _target(reg, peripheral, pac)
            if target is None or mask == 0:
                continue
            found[child].append(ConfigRegister(child, reg.name, f"{reg.section}/{reg.name}", reg, target,
                                               reg.value, mask))
    l2 = pac.register("L2_CACHE", "WAY_ENABLE")
    found["L2"].append(ConfigRegister("L2", "WAY_ENABLE", "derived: the split of the L2", None, l2,
                                      d.l2.way_enable, (1 << l2.size) - 1))
    if d.way_masks is not None:
        for master, value in d.way_masks.masks:
            reg = pac.register("L2_CACHE", f"WAY_MASK_{WAY_MASK.get(master, master)}")
            found["L2"].append(ConfigRegister("L2", reg.name, f"mss_memory_map/cache/WAY_MASK_{master}", None, reg,
                                              value, _component_mask(reg)))
    ram = pac.register("SYSREG", "RAM_SHUTDOWN_CR")
    found["General"].append(ConfigRegister("General", "RAM_SHUTDOWN_CR", "derived: CONFIGURED_PERIPHERALS and "
                                           "DDRPHY_MODE (mss_peripherals.h)", None, ram, d.ram_shutdown,
                                           _component_mask(ram)))
    out: list[ConfigRegister] = []
    for child in CHILDREN:
        names = [r.name for r in found[child]]
        for r in found[child]:
            if names.count(r.name) > 1:
                r = ConfigRegister(r.child, f"{r.reg.peripheral}_{r.name}", r.source, r.xml, r.reg, r.value, r.mask)
            out.append(r)
    return out


def _component_mask(reg: pacread.Register) -> int:
    """Every bit of a register that is not reserved."""
    if reg.kind != pacread.RECORD:
        return (1 << reg.size) - 1
    mask = 0
    for comp in reg.components:
        if not comp.reserved:
            mask |= comp.mask
    return mask


def _declaration(r: ConfigRegister) -> list[str]:
    where = (f"{r.source} of the XML" if r.xml is not None and not r.source.startswith("derived") else r.source)
    text = f"{where}: {r.target} at {ada.based_literal(r.reg.address)}."
    if r.xml is not None and r.xml.defect:
        text += f" A known defect of the configurator: {r.xml.defect}"
    out = ada.comment(text)
    type_name = r.reg.type
    line = f"   {r.name} : constant {type_name} :="
    if len(line) <= ada.WIDTH + 1:
        out.append(line)
    else:
        out += [f"   {r.name} :", f"     constant {type_name} :="]
    try:
        value = pacread.aggregate(r.reg, r.value, r.mask, ada.WIDTH + 1 - 5)
    except ValueError as err:
        raise ValueError(f"{r.source}: {err}") from err
    out += [f"     {part}" for part in value[:-1]] + [f"     {value[-1]};", ""]
    return out


def packages(regs: list[ConfigRegister], stamps: Stamps, system_hash: str) -> dict[str, str]:
    """mpfs_config.ads and its children by file name."""
    out: dict[str, str] = {}
    root = ada_header(stamps, "The register values of the MSS of the system, as aggregates of the "
                                       "register package MPFS_Registers: one child per group of registers. Only the "
                                       "fields the inputs give are set; every other component keeps the default of "
                                       "the package. The boot loader writes them.")
    root += ["", "pragma Restrictions (No_Elaboration_Code);", "", f"package {ROOT_UNIT} is", "",
             "   pragma Preelaborate;", ""]
    root += ada_stamps(stamps, system_hash)
    root += ["", f"end {ROOT_UNIT};", ""]
    out["mpfs_config.ads"] = "\n".join(root)
    for child in CHILDREN:
        mine = [r for r in regs if r.child == child]
        if not mine:
            continue
        unit = f"{ROOT_UNIT}.{child}"
        units = sorted({r.reg.unit for r in mine})
        lines = ada_header(stamps, f"The registers of {child} (config/gen/mpfs_gen/emit/config.py names the "
                                      "sections of the XML that each child holds).")
        static = all(r.reg.static for r in mine)
        if static:
            lines += ["", "pragma Restrictions (No_Elaboration_Code);", ""]
        else:
            lines += ["", *ada.comment(
                "Without No_Elaboration_Code: GNAT builds a register with a field of equal parts that does not "
                "start and end on a byte boundary at elaboration time (" + ", ".join(
                    r.target for r in mine if not r.reg.static) + ").", ""), ""]
        lines += [f"with {u};" for u in units]
        lines += ["", f"package {unit} is", "", "   pragma Preelaborate;", "", "   use MPFS_Registers;", ""]
        for r in mine:
            lines += _declaration(r)
        lines[-1:] = ["", f"end {unit};", ""]
        out[f"mpfs_config-{child.lower()}.ads"] = "\n".join(lines)
    return out
