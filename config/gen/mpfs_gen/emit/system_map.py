# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-024
"""MPFS_System_Map: the system as a whole, for the boot loader and for the static checks of the compiler.

  package(system, stamps, system_hash)   the text of mpfs_system_map.ads from the content of system.json

The package is Pure and holds named numbers and Boolean constants only, so that every check is a static
Compile_Time_Error of the compiler, on the values of the package itself (a second check of the rules of the
generator, independent of its code):

  memories      base and length of each memory of the map
  partitions    index, mask of harts, U mode, monitor, AMP context, profile (comment)
  domains       per hart the partition it belongs to (No_Partition for none) and whether U mode runs on it; a
                domain is a mode of a hart, Domain_Count their number (M mode of every hart of a partition, and its
                U mode where the partition runs in U mode)
  windows       origin and length of each window, numbered in the order of system.json, with its kind, memory
                and owners in the comment
  channels      the window of each channel, its doorbell and the partitions at its two ends
  peripherals   base and length of each peripheral a partition owns, and per partition and peripheral of the
                system whether it owns it (1 or 0)
  L2            the ways of the cache, the LIM and the scratchpad

The checks: two windows of one memory do not overlap, a window lies in its memory, the windows of a memory fit
into it (budget), a hart belongs to one partition at most, a peripheral to one partition at most, the ways of the
L2 add up to 16.
"""
from itertools import combinations
from typing import Any

from gen_ada import ada

from .stamps import Stamps, ada_header, ada_stamps

UNIT = "MPFS_System_Map"
ADS = "mpfs_system_map.ads"
HARTS = 5
L2_WAYS = 16
KIND = {"code+data": "Code_Data", "code": "Code", "data": "Data", "fast_text": "Fast_Text", "ipc": "Channel"}


def name(text: str) -> str:
    """A name of system.yaml (lower case, digits, underscores) as the part of an Ada identifier."""
    return "_".join(part.capitalize() for part in text.replace("-", "_").split("_") if part)


def _pragma(terms: list[str], message: str) -> list[str]:
    """pragma Compile_Time_Error with the condition made of <terms> (each with its operator), wrapped."""
    out = ["   pragma Compile_Time_Error"]
    line = "     ("
    for term in terms:
        if line.strip() not in ("(", "") and len(line) + 1 + len(term) > ada.WIDTH - 2:
            out.append(line)
            line = "      " + term
        else:
            line = line + term if line.endswith("(") else f"{line} {term}"
    out.append(line + ",")
    out.append(f"      \"{message}\");")
    return out


def _number(ident: str, value: int, based: bool = True) -> str:
    literal = ada.based_literal(value) if based else str(value)
    return f"   {ident} : constant := {literal};"


def package(system: dict[str, Any], stamps: Stamps, system_hash: str) -> str:
    """mpfs_system_map.ads of the system with the content <system> of system.json."""
    parts = system["partitions"]
    index = {p["name"]: i for i, p in enumerate(parts)}
    lines = ada_header(stamps, "The map of the system: memories, partitions, domains, windows, channels, the "
                               "peripherals each partition owns and the split of the L2, with static checks of "
                               "overlap, hart and peripheral collisions and the memory budget.")
    lines += ["", f"package {UNIT} is", "", "   pragma Pure;", ""]
    lines += ada_stamps(stamps, system_hash)
    lines += ["", *ada.comment(f"The security profile of the system (prod or dev): {system['security_profile']}."),
              f"   Security_Profile_Prod : constant Boolean := {system['security_profile'] == 'prod'};", ""]

    lines += ada.banner("Memories") + [""]
    for mem in system["memories"]:
        m = f"Memory_{name(mem['name'])}"
        lines += [_number(f"{m}_Base", mem["base"]), _number(f"{m}_Length", mem["length"])]
    lines += [""]

    lines += ada.banner("Partitions") + [""]
    lines += [_number("Partition_Count", len(parts), False), "   No_Partition : constant := -1;", ""]
    for i, p in enumerate(parts):
        pn = f"Partition_{name(p['name'])}"
        lines += ada.comment(f"{p['name']}: profile {p['profile']}, harts {', '.join(map(str, p['harts']))}.")
        lines += [_number(f"{pn}_Index", i, False), _number(f"{pn}_Mask", p["mask"]),
                  f"   {pn}_User_Mode : constant Boolean := {p['priv'] == 'u'};",
                  f"   {pn}_Monitor : constant Boolean := {p['monitor']};",
                  f"   {pn}_Context : constant String := \"{p['context']}\";", ""]

    lines += ada.banner("Domains") + [""]
    lines += ada.comment("A domain is a mode of a hart: M mode of every hart of a partition and its U mode where "
                         "the partition runs in U mode (the S mode of the U54 is not used).") + [""]
    domains = 0
    for h in range(HARTS):
        owner = next((p for p in parts if h in p["harts"]), None)
        user = owner is not None and owner["priv"] == "u"
        domains += (owner is not None) + user
        part = f"Partition_{name(owner['name'])}_Index" if owner else "No_Partition"
        lines += [f"   Hart_{h}_Partition : constant := {part};",
                  f"   Hart_{h}_User_Mode : constant Boolean := {user};"]
    lines += ["", _number("Domain_Count", domains, False), ""]

    lines += ada.banner("Windows") + [""]
    windows = system["windows"]
    for k, w in enumerate(windows, 1):
        what = f"channel {w['channel']}" if w["channel"] else w["kind"]
        lines += ada.comment(f"Window {k}: {what} in {w['memory']} of {', '.join(w['owners'])}.")
        lines += [_number(f"Window_{k}_Origin", w["base"]), _number(f"Window_{k}_Length", w["length"])]
    lines += [""]

    lines += ada.banner("Channels") + [""]
    for ch in system["ipc"]:
        c = f"Channel_{name(ch['name'])}"
        k = next(i for i, w in enumerate(windows, 1) if w["channel"] == ch["name"])
        a, b = ch["between"]
        lines += [_number(f"{c}_Window", k, False),
                  f"   {c}_Doorbell : constant Boolean := {ch['doorbell']};",
                  f"   {c}_End_A : constant := Partition_{name(a)}_Index;",
                  f"   {c}_End_B : constant := Partition_{name(b)}_Index;", ""]

    lines += ada.banner("Peripherals") + [""]
    owned = sorted({per["name"] for p in parts for per in p["peripherals"]})
    for p in parts:
        for per in sorted(p["peripherals"], key=lambda x: x["name"]):
            e = f"Peripheral_{name(per['name'])}"
            lines += ada.comment(f"{per['name']} of {p['name']} ({per['block']}).")
            lines += [_number(f"{e}_Base", per["base"]), _number(f"{e}_Length", per["length"])]
    lines += [""]
    for p in parts:
        mine = {per["name"] for per in p["peripherals"]}
        for per in owned:
            lines.append(_number(f"Partition_{name(p['name'])}_Owns_{name(per)}", int(per in mine), False))
    lines += [""]

    lines += ada.banner("L2") + [""]
    ways = system["l2"]["ways"]
    lines += [_number("L2_Cache_Ways", ways["cache"], False), _number("L2_LIM_Ways", ways["lim"], False),
              _number("L2_Scratchpad_Ways", ways["scratchpad"], False), ""]

    lines += ada.banner("Checks") + [""]
    for (i, a), (j, b) in combinations(enumerate(windows, 1), 2):
        if a["memory"] != b["memory"] or a["length"] == 0 or b["length"] == 0:
            continue
        lines += _pragma([f"Window_{i}_Origin", f"< Window_{j}_Origin + Window_{j}_Length",
                          f"and then Window_{j}_Origin", f"< Window_{i}_Origin + Window_{i}_Length"],
                         f"the windows {i} and {j} overlap")
    memories = {m["name"]: name(m["name"]) for m in system["memories"]}
    for k, w in enumerate(windows, 1):
        m = f"Memory_{memories[w['memory']]}"
        lines += _pragma([f"Window_{k}_Origin < {m}_Base", f"or else Window_{k}_Origin + Window_{k}_Length",
                          f"> {m}_Base + {m}_Length"], f"window {k} is not in {w['memory']}")
    for mem in system["memories"]:
        mine = [k for k, w in enumerate(windows, 1) if w["memory"] == mem["name"]]
        if not mine:
            continue
        terms = [f"Window_{mine[0]}_Length"] + [f"+ Window_{k}_Length" for k in mine[1:]]
        lines += _pragma(terms + [f"> Memory_{name(mem['name'])}_Length"],
                         f"the windows need more than {mem['name']}")
    for h in range(HARTS):
        shift = "" if h == 0 else f" / 2 ** {h}"
        terms = [f"{'+ ' if i else ''}Partition_{name(p['name'])}_Mask{shift} mod 2" for i, p in enumerate(parts)]
        lines += _pragma(terms + ["> 1"], f"hart {h} is in more than one partition")
    for per in owned:
        terms = [f"{'+ ' if i else ''}Partition_{name(p['name'])}_Owns_{name(per)}" for i, p in enumerate(parts)]
        lines += _pragma(terms + ["> 1"], f"{per} is owned by more than one partition")
    lines += _pragma(["L2_Cache_Ways + L2_LIM_Ways + L2_Scratchpad_Ways", f"/= {L2_WAYS}"],
                     f"the ways of the L2 do not add up to {L2_WAYS}")
    lines += ["", f"end {UNIT};", ""]
    return "\n".join(lines)
