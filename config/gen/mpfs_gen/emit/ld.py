# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-020
"""The placement script of a partition of a system: partition.ld.

It is what crates/mpfs_rts/ld/place-<memory>.ld is for an image without a system description: it includes
mpfs-memory.ld, binds the region names of sections.ld to the windows of the partition and includes sections.ld.
The windows themselves are the link symbols of mpfs_partition.defsyms (MPFS_<MEMORY>_ORIGIN and _LENGTH), so
the script asserts that the regions are the windows of the system, which stops a link with the list of another
partition.

  code in    data in      REGION_TEXT  REGION_DATA, _RAM  REGION_DATA_LOAD, REGION_FAST_LOAD
  M          M            M            M                  M      (code and data in one window)
  envm       lim          envm         l2lim              envm   (as place-envm.ld: start.S copies .data)
  M          N            M            N                  N, M   (.data is loaded where it runs)

REGION_FAST_TEXT is local_itim and REGION_FAST_DATA dtim, as in every placement script.
"""
from gen_ada import ada, spdx

from ..derive import Derived, DerivedPartition
from ..model import Partition
from .stamps import Stamps

SCRIPT = "config/gen/mpfs_gen"
REGION = {"envm": "envm", "lim": "l2lim", "scratchpad": "scratchpad"}
SYMBOL = {"envm": "ENVM", "lim": "LIM", "scratchpad": "SCRATCHPAD"}


def placement(d: Derived, sp: Partition, dp: DerivedPartition, stamps: Stamps) -> str:
    """partition.ld of the partition <sp> of <d>."""
    code = sp.memory.code.region
    data = sp.memory.data.region
    load = code if code == "envm" else data
    aliases = [("REGION_TEXT", REGION[code]), ("REGION_DATA", REGION[data]), ("REGION_DATA_LOAD", REGION[load]),
               ("REGION_RAM", REGION[data]), ("REGION_FAST_TEXT", "local_itim"), ("REGION_FAST_DATA", "dtim"),
               ("REGION_FAST_LOAD", REGION[code])]
    notice = ada.generated_notice(SCRIPT, f"the system description {stamps.yaml} and the MSS Configurator XML "
                                          f"{stamps.xml}")
    text = (f"The placement script of the partition {sp.name}: its code in its {code} window, its data, stacks "
            f"and heap in its {data} window. " + notice)
    out = spdx.header("ld", "Apache-2.0").splitlines()
    out += ["", "/*", *[" *" + line[3:] for line in ada.comment(text, "")], " */", "",
            "INCLUDE mpfs-memory.ld", ""]
    out += [f"REGION_ALIAS(\"{name}\", {' ' * (16 - len(name))}{region})" for name, region in aliases]
    out += [""]
    for w in dp.windows:
        if w.channel is not None or w.kind == "fast_text":
            continue
        region, symbol = REGION[w.memory], SYMBOL[w.memory]
        out += [f"ASSERT(ORIGIN({region}) == {w.origin:#010x} && LENGTH({region}) == {w.length:#x},",
                (f"       \"partition.ld: MPFS_{symbol}_ORIGIN and MPFS_{symbol}_LENGTH are not the {w.memory} "
                 f"window of {sp.name}\")")]
    out += ["", "INCLUDE sections.ld", ""]
    return "\n".join(out)
