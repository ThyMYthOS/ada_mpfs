# ada_mpfs

Bare-metal Ada for the Microchip PolarFire SoC (MPFS): runtime, PAC, HAL, bootloader and generator.

Status: the foundation is in place (skeleton and licensing, the toolchain pin, `./x`, SVD and PAC, bare-metal hello,
the test harnesses, CI and the hardware lab tools) and so is the runtime `crates/mpfs_rts`: three profiles (`light`,
`light-tasking`, `embedded`) for the E51 and the U54, one hart in machine mode.

## Getting started

```sh
./x toolchain install      # the pinned compilers, gprbuild, gnatprove, adalang_analyzer, svdtools, svd2ada
. ./export.sh              # source it, do not run it; once per shell
x toolchain check          # every tool, its pinned version, and whether it is the one on PATH
x help                     # every verb; `x build bare_hello`, `x test qemu`, `x hw ...`
```

`export.sh` puts `tools/bin` (so `x` works from any directory) and the pinned toolchains on `PATH`, sets
`ADA_MPFS_SDK` and `GPR_PROJECT_PATH` (so `gprbuild` and the Ada Language Server find `mpfs_pac.gpr` and the
other projects) and, in an interactive bash or zsh, loads the tab completion for `x`. `./x` itself needs no
`export.sh`: it finds the pinned tools by itself. `./x toolchain check` reports a pinned tool that is
installed but not first on `PATH` as an error, which is the sign that `export.sh` was not sourced.

### Your own application, outside the repository

The repository is the SDK; an application can live in a folder of its own anywhere on disk. `export.sh`
puts the launcher `mpfs-ada` on `PATH`; it builds and runs the project in the current folder (or the one
of `-C DIR`):

```sh
. /path/to/ada_mpfs/export.sh   # once per shell
mkdir ~/hello && cd ~/hello
mpfs-ada init                   # app.gpr, src/main.adb, example.conf, .gitignore
mpfs-ada build                  # bin-e51/main.elf; --hart u54 for bin-u54/main.elf
mpfs-ada qemu                   # run it under QEMU (--hart N: 0 the E51, 1-4 a U54)
mpfs-ada hw run --hart 1        # build and run it on the Icicle Kit (the options of ./x hw run)
```

A project is a folder with an `app.gpr` and, optionally, an `example.conf`; both follow the conventions of
the examples ([examples/STYLE.md](examples/STYLE.md)), and `mpfs-ada build` takes the options of `./x build`.
The `app.gpr` that `init` writes withs `mpfs_rts.gpr`, `mpfs_link.gpr` and `mpfs_pac.gpr` by name, which
`GPR_PROJECT_PATH` resolves, and names no folder of the SDK; its `example.conf` links the `light` runtime and
puts the console of every hart on MMUART0, the port that QEMU shows. The images and the partition data
(`obj-partition/`) go to the project folder; the runtime variants (`build/rts`, `MPFS_RTS_ROOT` moves them)
and the library of the PAC are caches in `build/` of the SDK that all projects share. The image does not
depend on the folder the project is in. `mpfs-ada help` lists the commands (`init`, `build`, `clean`, `mem`,
`stack`, `qemu`, `hw run`, `hw debug`). Without `export.sh`, `mpfs-ada` finds the SDK by its own location.

- Layout: every directory has a `README.md` (purpose, license; a directory that holds nothing yet says so).
- Contributing and conventions: [CONTRIBUTING.md](CONTRIBUTING.md).
- Licensing: [LICENSE](LICENSE), [NOTICE](NOTICE), [PROVENANCE.md](PROVENANCE.md); texts in `LICENSES/`.

## Testing status

Nothing here replaces a test on your own board. What was exercised, and how:

**On an Icicle Kit** (boot mode 0, by the project owner; the other boot modes are not run yet):
the JTAG IDCODE and the harts through OpenOCD, `bare_hello` on the E51 (run with `--uart-standin`, because
nothing in that mode sets the UARTs up and the image did not bring up its own yet; a primary image now clocks, releases
and programs the UART of its console itself: in the run of 2026-11-17 78 of the 80 cells that ran printed with no flag, see
`docs/lab/results/p1.md`), `probe_time.S` (`mtime` does not tick, `mcycle` counts),
MMUART0 to MMUART3, the factory restore, and the register measurements that fed the SVD
(`./x svd probe`, `./x hw`). Each file in `svd/patches/` and `svd/additions/` carries its own `# status:` header (`grep '^# status' svd/*/*.yaml`): five of the 13 (`MMUART0_LO`, `SPI_A_LO`, `SYSREG`, `plic`, `clint`) are verified on the MPFS250T, the others stay `unverified` until the board confirms every claim in them.

**Without a board** (QEMU and Renode): the smoke test of `bare_hello`, the `Test_Report` applications
(`./x test qemu`), and the same smoke test under Renode (`./x test renode`, not required for a merge).
QEMU models the PolarFire SoC only in part, so a pass there says nothing about the peripherals.

**Not done yet:** eNVM placement and boot modes 1 to 3, SMP and U mode in the runtime, the HAL, the configuration
generator, the bootloader. The roadmap is [issue #7](https://github.com/ThyMYthOS/ada_mpfs/issues/7).

### What CI checks on every push

Nothing in CI needs a board. The workflows (see `.github/workflows/README.md`) build every example, compare the
section sizes with `metrics.golden`, run the negative ABI builds, the QEMU and Renode smoke tests and the host
suites of every tool, build every image twice and require the same SHA-256 (`./x repro`), check the SVD, the PAC
(regenerated and compared), the licence headers (`reuse lint`, `tools/headers.py`), the requirement trace
(`tools/trace.py --check`), the Markdown links (`./x docs`), SPARK proof and the static analysis baselines.
Hardware validation stays on the bench.

## Proof and static analysis

Both gates are tripwires: they report only what a change introduces, and neither claims the code is clean.

- **SPARK proof.** `./x prove` runs GNATprove over the projects in `tools/prove.list`, each with zero unproved
  checks. Only `tests/prove/sample` is in the list so far; the units that parse data or carry integrity-critical
  logic join it as they are written. `tests/host/prove` checks that an unprovable project fails the gate.
- **Static analysis.** `./x analyze` runs [adalang_analyzer](https://github.com/mmartign/AdaLang_Analyzer) over each
  library and hides every finding fingerprinted in [`tools/analyzer-baselines/`](tools/analyzer-baselines), so it
  prints only what is new; `./x analyze --style` is the second rule set against its own baseline.
  Only the PAC has a baseline so far.
- **Footprint.** `./x stack <example>` reports per-frame and worst-case call-chain stack use, `./x mem <example>`
  the section sizes against the linker bounds, and `./x metrics verify` compares the sizes of every image with
  `metrics.golden`.
- **Requirements.** `docs/requirements/` holds the catalogue; `./x trace` ties the `@req` and `@verifies`
  markers of sources and tests to it and writes `docs/assurance/trace-matrix.md`.

## Tooling

- **`./x`**: the in-repo dispatcher. `x help` lists every verb, `x list` the examples; tab completion comes with
  `export.sh`.
- **`mpfs-ada`**: the launcher for an application outside the repository (see
  [above](#your-own-application-outside-the-repository)).
- **`./x test`**: `host` (the suites of the tools), `lib` (every library for E51 and U54, warnings fail),
  `examples`, `negative`, `metrics`, `qemu` and `renode`. This is what CI runs.
- **`./x hw`**: `bootmode`, `openocd`, `run`, `probe`, `monitor` and `reset` against an Icicle Kit; setup and the
  OpenOCD facts are in [`hw/README.md`](hw/README.md) and [`docs/lab/`](docs/lab).
- **`./x svd` and `./x pac`**: merge and check the SVD; generate the register package with the pinned svd2ada.
- **`./x repro`, `./x docs`, `./x tools-doc`**: reproducible builds, link check, the table of tool pins.

## Repository layout

Directories marked (later) hold only a `README.md` that says so.

```
crates/    mpfs_rts (the runtime), bb-runtimes fork, sparknacl (sparknacl: later)
libs/      mpfs_pac (generated registers), mpfs_hal and mpfs_storage (later)
svd/       the SVD: base/, patches/, additions/ merged by ./x svd merge
examples/  bare_hello, pmp_probe, report_test, common/ (linker scripts, start code); see examples/README.md
tests/     host suites, qemu, renode, negative builds, prove, hw
hw/        host tools for the Icicle Kit (OpenOCD supervisor, run, probe, monitor, reset, bootmode)
boot/      two-stage bootloader (later)
config/, systems/   partition data of an image (config/gen/standalone.py); system description and reference systems (later)
book/, ide/         handbook and editor support (later)
docs/      coding standard, requirements, assurance, lab notes
tools/     toolchain pin, ./x helpers, headers, trace, proof, analyzer baselines
x, export.sh        the dispatcher and the environment (tools/bin/mpfs-ada: the launcher for own projects)
```

## Prerequisites

- A Linux host (Windows and macOS are being added; see the open toolchain issue). `./x toolchain install` fetches
  everything else: the pinned Alire, the compilers (`gnat_riscv64_elf`, `gnat_native`), gprbuild, gnatprove,
  adalang_analyzer, svdtools in a virtual environment, svd2ada built from source and Renode.
- Python 3.13 or later, `xmllint` (`libxml2-utils`) and QEMU 10.1 or later (`qemu-system-riscv64`) for the host
  suites and the QEMU tests.
- For the board: a PolarFire SoC Icicle Kit on USB (FlashPro6 JTAG and four serial ports) and Microchip's OpenOCD
  (the one with the embedded FlashPro6 driver): `./x toolchain install openocd` installs the pinned release
  (checksum verified, Linux x86_64), or `OPENOCD` in `hw/lab.conf` names another installation. udev rules for the
  FlashPro6 come with Libero SoC or the Program Debug Tool; the repository carries none. The boot mode programmer is
  `hw/bootprog.py`, a Python port of the Java `mpfsBootmodeProgrammer` of Microchip, and needs only `fpgenprog`. `hw/lab.conf` (from `hw/lab.conf.example`) names the paths.

The examples run in M mode with PMP open and no MMU; there is no operating system and no vendor HAL.

## License

Code is Apache-2.0, documentation CC-BY-4.0, and the SVD and the PAC generated from it CC-BY-4.0. The runtime
`crates/mpfs_rts` (later, from AdaCore's bb-runtimes) will be GPL-3.0-or-later with the GCC Runtime Library
Exception, which applies to code linked against it. Files taken from other projects keep their licence; see [LICENSE](LICENSE),
[NOTICE](NOTICE) and [PROVENANCE.md](PROVENANCE.md).
