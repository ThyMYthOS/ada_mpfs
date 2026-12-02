# `config/boards/icicle_amp_d/`

- **Purpose:** the MSS configuration of the reference system `systems/amp_d` on the Icicle Kit: the project
  owner's own Icicle design (MPFS250T_ES), made from that of `amp_c`, with the L2 split and the way masks of the
  cache partitioning of `amp_d`, the AMP contexts of `amp_c` and empty PMP tables; the input of its derivation.
- **Status:** the reference XML of format 0.6.8 and the `.cfg` it was exported from; read by
  `config/gen/mpfs_gen` (`derive systems/amp_d/system.yaml`).
- **License:** Apache-2.0 (project-owned; the XML and the `.cfg` carry no header, `REUSE.toml` annotates them).

| File | Content |
|---|---|
| `amp_d.cfg` | the MSS Configurator configuration (pfsoc_mss, Libero 2026.1) with the settings below |
| `amp_d_mss_cfg.xml` | the XML that pfsoc_mss exported from `amp_d.cfg`, unchanged |

`amp_d.cfg` differs from `config/boards/icicle_amp_c/amp_c.cfg` only in the L2, the way masks and the PMP tables;
the clocks (VCO 4800 MHz), the contexts and the MPU are those of `amp_c`.

What it sets (`python3 config/gen/mpfs_gen pmp config/boards/icicle_amp_d/amp_d_mss_cfg.xml` and
`python3 config/gen/mpfs_gen derive systems/amp_d/system.yaml`):

- L2: 4 ways of cache (0 to 3), 12 of LIM (1536 KiB), no scratchpad (`L2CACHE_LIM_SIZE 12`,
  `L2CACHE_SCRATCH_SIZE 0`; `WAY_ENABLE` 3). `systems/amp_d/system.yaml` takes this split as it is, without an
  override.
- Way masks (`L2CACHE_<MASTER>_WAY<n>`, the registers `WAY_MASK_<MASTER>`): the cache partitioning of `amp_d`, one
  pair of ways per partition. `l2.cache_partitioning` of the description is the policy they are checked against
  (`GEN-E146`, `GEN-E147`, `config/README.md`, "MPU and way masks of the XML"); they implement it.

| Master | Ways | `WAY_MASK` |
|---|---|---|
| U54_1, U54_2 (D and I; `app`) | 0, 1 | `0x3` |
| U54_3, U54_4 (D and I; `rt`) | 2, 3 | `0xC` |
| E51 (D and I), DMA, AXI4 ports 0 to 3 | 0 to 3 | `0xF` |

- `MEM_CONFIGS_ENABLED` PMP (`MSS_PMP_ENABLE true`), the PMP tables in Expert Mode
  (`PMP_API_EXPERT_MODE_ENABLED`, `PMP_E51_EXPERT_MODE_ENABLED`), as in `amp_c`.
- Context A: harts 1 and 2 (`app`), MMUART1 and 2; context B: harts 3 and 4 (`rt`), MMUART3 and 4
  (`PMP_INITIATOR_U54_<n>_CONTEXT_<A|B>_EN`, `PMP_MMUART<n>_CONTEXT_<A|B>_EN`); every other peripheral key in
  neither context. `APBBUS_CR` is `0x18`: MMUART3 and 4 on the HI bus. WDOG3, which `rt` uses, has no context key
  and stays on the LO bus.
- MPU: that of `amp_c`. GEM0, USB and eMMC have entry 0 NAPOT without a right (one region of 4 KiB each), every
  other entry of the masters is off but the SCB's, which bypasses its MPU and keeps the Configurator's open
  entries. No master reaches anything, so `amp_d` passes the checks of the MPU.
- PMP: all three tables empty. Every `PMP<i>CFG_<T>` and `CSRPMP_ADDR<i>_<T>` with `<T>` `E51`, `CTXA`, `CTXB`
  is 0, so the XML sets no entry on any hart (no locked barrier).

## Why the PMP tables are empty

`amp_d` is a dev system (`security_profile: dev`): the PMP is not set in dev, its image sets no PMP register
and only the MPU is applied (`derive`: "pmp: not applied"). The XML therefore holds no PMP table. The generator
still derives the unlocked allow list of each hart and checks it, for information (a finding of the PMP is a note
in dev):

| Hart | Partition | Locked | Unlocked | Allow list |
|---|---|---|---|---|
| 0 | none (the boot loader) | 0 | 0 | |
| 1, 2 | `app` (U mode) | 0 | 6 | the page of `mtime` (`r--`), its window in two NAPOT entries (1 MiB and 128 KiB, `rwx`), the channel `app_rt` (`rw-`), MMUART1 with WDOG1 (8 KiB) and MMUART2 (`rw-`) |
| 3, 4 | `rt` (M mode) | 0 | 0 | none: M mode without a locked entry reaches everything |

## Remaining findings

None: `derive --check systems/amp_d/system.yaml` passes without an error, a warning or a note (the description on
the XML of the Icicle Kit, with this L2 as an override, has `GEN-E104`, `GEN-E105`, `GEN-E123` to `GEN-E127` and
`GEN-E144` to `GEN-E147` as notes).
