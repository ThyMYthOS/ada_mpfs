# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
"""The emitters of the configuration generator: what a derived system is written to (config/README.md, "Emitted
files").

  system     every output file of a derived system, the hash stamps
  partition  the format of MPFS_Partition and of the list of link symbols, shared with standalone.py (which
             imports nothing else of the generator, so that it needs neither PyYAML nor jsonschema)
  ada        the Ada units: MPFS_Partition of each partition
  config     MPFS_Config: the register values of the MSS as aggregates of the register package (gen_ada.pacread)
  hw_init    hw/hw_init.json: the values of MPFS_Config from the XML for `./x hw initialize --system`
  ld         the placement script partition.ld of each partition
  json       system.json: the check input of tools/pmp_check (system_json.py) and what the other readers need
  system_map MPFS_System_Map: the map of the whole system with static checks (from system.json)
  boot_table Boot_Table: what the boot loader sets up (boot/boot_table.ads, from system.json)
  readback   readback_table.ads and .json: the registers of MPFS_Config to read back after the boot
  report     system-report.md: the system for a reader (from system.json and the read-back table)
"""
