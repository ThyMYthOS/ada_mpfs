# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @verifies GEN-022
"""tools/gen_ada/pacread.py: the registers of a small package in the shapes of svd2ada, their aggregates, a shape it
does not know, the check of the recorded hash; ada.based_literal."""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path[:0] = [str(HERE), str(ROOT / "tools")]

from gen_ada import ada, digest, errors, pacread  # noqa: E402
from harness import case, finish, raises  # noqa: E402

ROOT_ADS = """package MPFS_Registers is
   type Bit is mod 2**1;
   DEV_Base : constant System.Address := System'To_Address (16#2000_2000#);
   OTHER_Base : constant System.Address := System'To_Address (16#3000_0000#);
end MPFS_Registers;
"""

DEV_ADS = """pragma Restrictions (No_Elaboration_Code);
package MPFS_Registers.DEV is
   pragma Preelaborate;

   --  A register of fields
   type CTRL_Register is record
      --  The period
      PERIOD         : MPFS_Registers.UInt12 := 16#64#;
      --  unspecified
      Reserved_12_15 : MPFS_Registers.UInt4 := 16#0#;
      ENABLE         : Boolean := True;
      FLAG           : MPFS_Registers.Bit := 16#0#;
      Reserved_18_31 : MPFS_Registers.UInt14 := 16#0#;
   end record
     with Volatile_Full_Access, Object_Size => 32;

   for CTRL_Register use record
      PERIOD         at 0 range 0 .. 11;
      Reserved_12_15 at 0 range 12 .. 15;
      ENABLE         at 0 range 16 .. 16;
      FLAG           at 0 range 17 .. 17;
      Reserved_18_31 at 0 range 18 .. 31;
   end record;

   type MUX_PAD_Field
     (As_Array : Boolean := False)
   is record
      case As_Array is
         when False =>
            Val : MPFS_Registers.UInt5;
         when True =>
            Arr : MUX_PAD_Field_Array;
      end case;
   end record
     with Unchecked_Union, Size => 5;

   for MUX_PAD_Field use record
      Val at 0 range 0 .. 4;
      Arr at 0 range 0 .. 4;
   end record;

   type MUX_Register is record
      PAD           : MUX_PAD_Field :=
                       (As_Array => False, Val => 16#3#);
      Reserved_5_31 : MPFS_Registers.UInt27 := 16#0#;
   end record
     with Volatile_Full_Access, Object_Size => 32;

   for MUX_Register use record
      PAD           at 0 range 0 .. 4;
      Reserved_5_31 at 0 range 5 .. 31;
   end record;

   type WHOLE_Register
     (As_Array : Boolean := False)
   is record
      case As_Array is
         when False =>
            Val : MPFS_Registers.UInt32;
         when True =>
            Arr : WHOLE_Field_Array;
      end case;
   end record
     with Unchecked_Union, Size => 32;

   for WHOLE_Register use record
      Val at 0 range 0 .. 31;
      Arr at 0 range 0 .. 31;
   end record;

   type DEV_Peripheral is record
      CTRL  : aliased CTRL_Register;
      MUX   : aliased MUX_Register;
      WHOLE : aliased WHOLE_Register;
      DATA  : aliased MPFS_Registers.UInt32;
   end record
     with Volatile;

   for DEV_Peripheral use record
      CTRL  at 16#C# range 0 .. 31;
      MUX   at 16#10# range 0 .. 31;
      WHOLE at 16#14# range 0 .. 31;
      DATA  at 16#18# range 0 .. 31;
   end record;

   DEV_Periph : aliased DEV_Peripheral
     with Import, Address => DEV_Base;

end MPFS_Registers.DEV;
"""


def package(tmp, dev=DEV_ADS):
    directory = Path(tmp)
    (directory / "mpfs_registers.ads").write_text(ROOT_ADS)
    (directory / "mpfs_registers-dev.ads").write_text(dev)
    return directory


@case("read: the registers of an instance with their type, kind, address, size and the bits and defaults of the "
      "components; MPFS_Registers.Bit is a number of one bit")
def _():
    with tempfile.TemporaryDirectory() as tmp:
        pac = pacread.read(package(tmp))
        ctrl = pac.register("DEV", "CTRL")
        assert (ctrl.kind, ctrl.type, ctrl.address, ctrl.size, ctrl.unit) == (
            pacread.RECORD, "DEV.CTRL_Register", 0x2000200C, 32, "MPFS_Registers.DEV")
        assert [(c.name, c.offset, c.width, c.default) for c in ctrl.components] == [
            ("PERIOD", 0, 12, "16#64#"), ("Reserved_12_15", 12, 4, "16#0#"), ("ENABLE", 16, 1, "True"),
            ("FLAG", 17, 1, "16#0#"), ("Reserved_18_31", 18, 14, "16#0#")]
        assert all(c.known for c in ctrl.components) and ctrl.static
        mux = pac.register("DEV", "MUX")
        assert mux.components[0].union and mux.components[0].type == "DEV.MUX_PAD_Field"
        assert mux.components[0].default == "(As_Array => False, Val => 16#3#)"
        assert not mux.static, "a field of equal parts that does not end on a byte boundary"
        assert pac.register("DEV", "WHOLE").kind == pacread.UNION
        data = pac.register("DEV", "DATA")
        assert (data.kind, data.type, data.address) == (pacread.SCALAR, "MPFS_Registers.UInt32", 0x20002018)
        raises(errors.InputError, lambda: pac.register("DEV", "NONE"), "no register DEV.NONE")


@case("aggregate: every component named, the bits of the mask from the value, the others with their defaults; a "
      "field of equal parts qualified; the value itself for a scalar and a union register")
def _():
    with tempfile.TemporaryDirectory() as tmp:
        pac = pacread.read(package(tmp))
        assert pacread.aggregate(pac.register("DEV", "CTRL"), 0x7D, 0xFFF) == [
            "(PERIOD => 16#7D#,", " Reserved_12_15 => 16#0#,", " ENABLE => True,", " FLAG => 16#0#,",
            " Reserved_18_31 => 16#0#)"]
        assert pacread.aggregate(pac.register("DEV", "CTRL"), 0x2_0000, 0x3_0000)[2:4] == [
            " ENABLE => False,", " FLAG => 16#1#,"]
        assert pacread.aggregate(pac.register("DEV", "MUX"), 0x15, 0x1F) == [
            "(PAD => DEV.MUX_PAD_Field'(As_Array => False, Val => 16#15#),", " Reserved_5_31 => 16#0#)"]
        assert pacread.aggregate(pac.register("DEV", "MUX"), 0, 0)[0] == \
            "(PAD => DEV.MUX_PAD_Field'(As_Array => False, Val => 16#3#),"
        assert pacread.aggregate(pac.register("DEV", "MUX"), 0x15, 0x1F, width=40) == [
            "(PAD =>", "   DEV.MUX_PAD_Field'", "     (As_Array => False, Val => 16#15#),",
            " Reserved_5_31 => 16#0#)"]
        assert pacread.aggregate(pac.register("DEV", "DATA"), 0x12345, 0) == ["16#0001_2345#"]
        assert pacread.aggregate(pac.register("DEV", "WHOLE"), 5, 0) == ["(As_Array => False,", " Val      => 16#5#)"]
        raises(ValueError, lambda: pacread.aggregate(pac.register("DEV", "CTRL"), 0x1000, 0x1000), "lie in no component")
        raises(ValueError, lambda: pacread.aggregate(pac.register("DEV", "DATA"), 1 << 32, 0), "does not fit")
        assert pacread.value_of(pac.register("DEV", "CTRL"), 0xFFFF_FFFF, 0xFFF) == 0xFFF


@case("a register of a type the reader does not know (an array of registers, a cluster) is not one of the registers: "
      "asking for it is the error of the caller; a component of such a type keeps its default and cannot take a "
      "value; a missing package names ./x pac ensure")
def _():
    with tempfile.TemporaryDirectory() as tmp:
        bad = DEV_ADS.replace("CTRL  : aliased CTRL_Register;", "CTRL  : aliased CTRL_Registers;").replace(
            "FLAG           : MPFS_Registers.Bit := 16#0#;", "FLAG           : FLAG_Kind := Off;")
        pac = pacread.read(package(tmp, bad), error=errors.NotCurrent)
        raises(errors.NotCurrent, lambda: pac.register("DEV", "CTRL"), "no register DEV.CTRL")
    with tempfile.TemporaryDirectory() as tmp:
        bad = DEV_ADS.replace("FLAG           : MPFS_Registers.Bit := 16#0#;", "FLAG           : FLAG_Kind := Off;")
        ctrl = pacread.read(package(tmp, bad)).register("DEV", "CTRL")
        assert not ctrl.components[3].known
        assert " FLAG => Off," in pacread.aggregate(ctrl, 0x7D, 0xFFF)
        raises(ValueError, lambda: pacread.aggregate(ctrl, 0, 0x2_0000), "FLAG_Kind")
    with tempfile.TemporaryDirectory() as tmp:
        raises(errors.InputError, lambda: pacread.read(Path(tmp)), "./x pac ensure")


@case("generated: the package of the repository only with the hash that MPFS_Registers.sha256 records")
def _():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        raises(errors.InputError, lambda: pacread.generated(root), "")
        gen = root / "libs" / "mpfs_pac" / "src" / "generated"
        gen.mkdir(parents=True)
        package(gen)
        record = root / "libs" / "mpfs_pac" / "MPFS_Registers.sha256"
        record.write_text("0" * 64 + "  src/generated\n")
        raises(errors.InputError, lambda: pacread.generated(root), "does not have the hash")
        record.write_text(digest.tree_digest(gen, "*.ads") + "  src/generated\n")
        assert pacread.generated(root) == gen


@case("ada.based_literal: upper case, digit groups of four from five digits on")
def _():
    assert [ada.based_literal(v) for v in (0, 0x7D, 0xFFFF, 0x1_2345, 0x2000_200C)] == [
        "16#0#", "16#7D#", "16#FFFF#", "16#0001_2345#", "16#2000_200C#"]


finish()
