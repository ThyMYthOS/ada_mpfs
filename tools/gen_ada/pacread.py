# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
"""One reader of the generated register package MPFS_Registers (libs/mpfs_pac/src/generated) for the generators
that write Ada against it.

  generated(root, error=)         libs/mpfs_pac/src/generated of the repository at <root>, if it has the recorded
                                  hash
  read(directory, error=)         the Pac of the generated package: the registers of every peripheral instance,
                                  each with its package, its Ada type, its address and the bits and defaults of its
                                  components
  Pac.register(peripheral, name)  a register of an instance (MMUART0_LO, SYSREG, ...), or the error of the caller
  aggregate(reg, value, mask)     the Ada expression of the type of <reg> that holds <value> in the bits of <mask> and
                                  every other component at the default of the package
  value_of(reg, value, mask)      the bits that this aggregate sets from <value>

The reader knows the shapes that svd2ada writes with the options of tools/pac.sh (`--boolean --gen-uint-always
--no-uint-subtypes`): a register is a record of components (Boolean, MPFS_Registers.UIntN or Bit, or a field of
several equal parts as an unchecked union with a discriminant As_Array and the components Val and Arr), an
unchecked union of the whole register (Val and Arr), or a plain MPFS_Registers.UIntN. It reads the types, their
defaults and the representation clauses, not the comments. A register of another shape (an array of registers, a
cluster) is not among the registers; a component of another type keeps its default, and aggregate() refuses to give
it a value.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from . import digest
from .ada import based_literal as literal
from .errors import GenError, InputError

SCALAR = "scalar"   # MPFS_Registers.UIntN: the register is a number
UNION = "union"     # an unchecked union of the whole register: (As_Array => False, Val => ...)
RECORD = "record"   # a record of components

_UINT = re.compile(r"MPFS_Registers\.(?:UInt(\d+)|Bit)")
_BASE = re.compile(r"^\s+(\w+)_Base : constant System\.Address :=\s*System'To_Address \(16#([0-9A-Fa-f_]+)#\);",
                   re.MULTILINE)
_PACKAGE = re.compile(r"^package MPFS_Registers\.(\w+) is", re.MULTILINE)
_TYPE = re.compile(r"^   type (\w+)\s*(\(\s*As_Array : Boolean := False\s*\))?\s*is record\n(.*?)^   end record",
                   re.MULTILINE | re.DOTALL)
_REP = re.compile(r"^   for (\w+) use record\n(.*?)^   end record;", re.MULTILINE | re.DOTALL)
_AT = re.compile(r"^\s+(\w+)\s+at\s+(16#[0-9A-Fa-f_]+#|\d+)\s+range\s+(\d+)\s*\.\.\s*(\d+);", re.MULTILINE)
_COMPONENT = re.compile(r"^\s*(\w+)\s*:\s*(?:aliased\s+)?([\w.]+)\s*(?::=\s*(.*))?$", re.DOTALL)
_INSTANCE = re.compile(r"^   (\w+)_Periph : aliased (\w+)\s+with Import, Address => (\w+)_Base", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class Component:
    """A component of a register record: its name, its Ada type and its bits (the lowest one and how many).
    <union> is True for a field of equal parts (an unchecked union with Val and Arr); <default> is the expression
    of its default as the package writes it (empty for none)."""
    name: str
    type: str
    offset: int
    width: int
    union: bool = False
    default: str = ""

    @property
    def known(self) -> bool:
        """Whether aggregate() can write a value of the component: a Boolean, a number or a union of parts."""
        return self.type == "Boolean" or self.union or _uint(self.type) is not None

    @property
    def mask(self) -> int:
        return ((1 << self.width) - 1) << self.offset

    @property
    def reserved(self) -> bool:
        return self.name.startswith("Reserved")


@dataclass(frozen=True, slots=True)
class Register:
    """A register of a peripheral instance: <package> the child of MPFS_Registers it is declared in, <name> its
    name in the peripheral record, <type> its Ada type as declared there (qualified with the package where it is a
    type of the package), <kind> SCALAR, UNION or RECORD, <address> the base of the instance plus the offset,
    <size> its bits, <components> the components of a RECORD in the order of the type."""
    peripheral: str
    package: str
    name: str
    type: str
    kind: str
    address: int
    size: int
    components: tuple[Component, ...] = ()

    @property
    def unit(self) -> str:
        return f"MPFS_Registers.{self.package}"

    @property
    def static(self) -> bool:
        """Whether GNAT 15 initialises a constant of the register from the aggregate of aggregate() statically: not
        for a record with a field of equal parts that does not start and end on a byte boundary (such as the
        five-bit MMUART field of SYSREG.APBBUS_CR), which it builds at elaboration time."""
        return not any(c.union and (c.offset % 8 or c.width % 8) for c in self.components)


@dataclass(frozen=True, slots=True)
class Pac:
    """The generated register package: the registers of every peripheral instance by (instance, register)."""
    registers: dict[tuple[str, str], Register]
    error: type[GenError] = InputError

    def register(self, peripheral: str, name: str) -> Register:
        """The register <name> of the instance <peripheral>; the error of the reader if there is none."""
        try:
            return self.registers[(peripheral, name)]
        except KeyError:
            raise self.error(f"the register package has no register {peripheral}.{name}") from None


def generated(root: Path, *, error: type[GenError] = InputError) -> Path:
    """The generated register package of the repository at <root> (libs/mpfs_pac/src/generated) if it has the hash
    that libs/mpfs_pac/MPFS_Registers.sha256 records; otherwise <error>, which names `./x pac ensure` (the package is
    not committed, and only tools/pac.sh, with the pinned svd2ada, writes it)."""
    directory = root / "libs" / "mpfs_pac" / "src" / "generated"
    if not directory.is_dir() or not any(directory.glob("*.ads")):
        raise error(f"{directory} is missing; run ./x pac ensure")
    record = root / "libs" / "mpfs_pac" / "MPFS_Registers.sha256"
    try:
        recorded = record.read_text(encoding="utf-8").split()[0]
    except (OSError, IndexError) as err:
        raise error(f"{record}: cannot read the recorded hash ({err})") from err
    if digest.tree_digest(directory, "*.ads", error=error) != recorded:
        raise error(f"{directory} does not have the hash of libs/mpfs_pac/MPFS_Registers.sha256; run ./x pac ensure")
    return directory


def _number(text: str) -> int:
    """A decimal or a base-16 literal of Ada."""
    text = text.replace("_", "")
    return int(text[3:-1], 16) if text.startswith("16#") else int(text)


def _rep_clauses(text: str) -> dict[str, dict[str, tuple[int, int, int]]]:
    """The representation clauses of a file: per type, per component (byte offset, first bit, last bit)."""
    return {name: {m.group(1): (_number(m.group(2)), int(m.group(3)), int(m.group(4))) for m in _AT.finditer(body)}
            for name, body in _REP.findall(text)}


def _uint(type_name: str) -> int | None:
    """The bits of MPFS_Registers.UIntN (N) and of MPFS_Registers.Bit (1), None for another type."""
    m = _UINT.fullmatch(type_name)
    return (int(m.group(1)) if m.group(1) else 1) if m else None


def read(directory: Path, *, error: type[GenError] = InputError) -> Pac:
    """The Pac of the generated package in <directory> (mpfs_registers.ads and its children). A directory without
    the package, or a register of a shape the reader does not know, raises <error>."""
    root = directory / "mpfs_registers.ads"
    try:
        bases = {name: _number(f"16#{value}#") for name, value in _BASE.findall(root.read_text(encoding="utf-8"))}
    except OSError as err:
        raise error(f"{root}: cannot read the register package ({err}); run ./x pac ensure") from err
    registers: dict[tuple[str, str], Register] = {}
    for path in sorted(directory.glob("mpfs_registers-*.ads")):
        text = path.read_text(encoding="utf-8")
        package = _PACKAGE.search(text)
        if package is None:
            continue
        reps = _rep_clauses(text)
        types: dict[str, tuple[bool, list[tuple[str, str]]]] = {}
        for name, union, body in _TYPE.findall(text):
            lines = [line for line in body.splitlines() if not line.strip().startswith("--")]
            parts = []
            for statement in "\n".join(lines).split(";"):
                m = _COMPONENT.match(statement.strip())
                if m:
                    parts.append((m.group(1), m.group(2), " ".join((m.group(3) or "").split())))
            types[name] = (bool(union), parts)

        def describe(type_name: str, size: int, address: int, reg_name: str, peripheral: str,
                     pkg: str = package.group(1)) -> Register:
            if _uint(type_name) is not None:
                return Register(peripheral, pkg, reg_name, type_name, SCALAR, address, size)
            union, parts = types[type_name]
            qualified = f"{pkg}.{type_name}"
            if union:
                return Register(peripheral, pkg, reg_name, qualified, UNION, address, size)
            bits = reps.get(type_name, {})
            components = []
            for comp, comp_type, default in parts:
                if comp not in bits:
                    raise error(f"{path.name}: {type_name}.{comp} has no representation clause")
                _, first, last = bits[comp]
                is_union = comp_type in types and types[comp_type][0]
                components.append(Component(comp, comp_type if not is_union else f"{pkg}.{comp_type}",
                                            first, last - first + 1, is_union, default))
            return Register(peripheral, pkg, reg_name, qualified, RECORD, address, size, tuple(components))

        for instance, record, base in _INSTANCE.findall(text):
            if record not in types or base not in bases:
                continue
            offsets = reps.get(record, {})
            for reg_name, reg_type, _ in types[record][1]:
                if reg_name not in offsets:
                    continue
                byte, first, last = offsets[reg_name]
                if reg_type not in types and _uint(reg_type) is None:
                    continue  # an array of registers or a cluster: not a register the reader describes
                registers[(instance, reg_name)] = describe(reg_type, last - first + 1,
                                                           bases[base] + byte, reg_name, instance)
    if not registers:
        raise error(f"{directory}: no register in the register package; run ./x pac ensure")
    return Pac(registers, error)


def _union(type_name: str, value: str) -> str:
    """A value of a field of equal parts, qualified with its type: GNAT 15 initialises a record that holds an
    unqualified aggregate of an unchecked union at elaboration time, a qualified one statically."""
    return f"{type_name}'(As_Array => False, Val => {value})"


def associations(reg: Register, value: int, mask: int) -> list[tuple[str, str]]:
    """The named associations (component, expression) of an aggregate of <reg>, one per component in the order of
    the type: a component that holds a bit of <mask> gets the bits of <value> in it, every other one its default. A
    bit of <mask> that no component but a reserved one holds, a component without a default that <mask> does not
    reach, and a component of a type the reader cannot write raise ValueError."""
    out = []
    covered = 0
    for comp in reg.components:
        if comp.reserved or not comp.mask & mask:
            default = comp.default
            if not default:
                raise ValueError(f"{reg.peripheral}.{reg.name}.{comp.name} has no default")
            m = re.fullmatch(r"\(As_Array => False, Val => (.*)\)", default)
            out.append((comp.name, _union(comp.type, m.group(1)) if comp.union and m else default))
            continue
        if not comp.known:
            raise ValueError(f"{reg.peripheral}.{reg.name}.{comp.name}: type {comp.type} is not one the reader "
                             "can write")
        covered |= comp.mask
        bits = (value >> comp.offset) & ((1 << comp.width) - 1)
        if comp.type == "Boolean":
            out.append((comp.name, "True" if bits else "False"))
        elif comp.union:
            out.append((comp.name, _union(comp.type, literal(bits))))
        else:
            out.append((comp.name, literal(bits)))
    if mask & ~covered & value:
        raise ValueError(f"{reg.peripheral}.{reg.name}: the bits {mask & ~covered & value:#x} lie in no component")
    return out


def aggregate(reg: Register, value: int, mask: int, width: int = 74) -> list[str]:
    """The expression of type <reg>.type that holds the bits of <mask> of <value>: for a record every component
    named, those that <mask> reaches with the bits of <value> and the others with the default of the package; the
    value itself for the other kinds (where every bit is written). The lines are at most <width> characters with
    the indentation of the first one 0 (the caller indents them all alike); the last one has no semicolon.

    The defaults are written out rather than left to `others => <>`: GNAT 15 initialises a constant of a
    Volatile_Full_Access type from an aggregate with a box at elaboration time, which No_Elaboration_Code forbids,
    and from a complete aggregate statically."""
    if value >> reg.size:
        raise ValueError(f"{reg.peripheral}.{reg.name}: {value:#x} does not fit {reg.size} bits")
    if reg.kind == SCALAR:
        return [literal(value)]
    if reg.kind == UNION:
        return ["(As_Array => False,", f" Val      => {literal(value)})"]
    parts = associations(reg, value, mask)
    out = []
    for i, (name, expression) in enumerate(parts):
        lead = "(" if i == 0 else " "
        end = "," if i < len(parts) - 1 else ")"
        line = f"{lead}{name} => {expression}{end}"
        if len(line) <= width:
            out.append(line)
        elif len(f"   {expression}{end}") <= width:
            out += [f"{lead}{name} =>", f"   {expression}{end}"]
        else:
            head, _, tail = expression.partition("'")
            out += [f"{lead}{name} =>", f"   {head}'", f"     {tail}{end}"]
    return out


def value_of(reg: Register, value: int, mask: int) -> int:
    """The bits that the aggregate of <reg> for <value> and <mask> sets, where it sets them: the whole value for a
    SCALAR or UNION register, the components that hold a bit of <mask> for a RECORD."""
    if reg.kind != RECORD:
        return value
    covered = 0
    for comp in reg.components:
        if not comp.reserved and comp.mask & mask:
            covered |= comp.mask
    return value & covered
