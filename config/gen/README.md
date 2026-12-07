# `config/gen/`

- **Purpose:** Generator (tool with TSF influence, ALC_TAT).
- **License:** Apache-2.0

| File | Content |
|---|---|
| `mpfs_gen/` | The configuration generator, so far the readers and the derivations: `target.py` (the facts of the chip and the defaults of the runtime, shared with `standalone.py`), `model.py` (the immutable model), `checks.py` (the error codes `GEN-Exxx` and the rules across fields), `yaml_reader.py` (YAML, schema, defaults, normalisation), `presets.py` (the standalone presets of the 30 runtime variants), `xml_reader.py` (the MSS Configurator XML), `derive/` (the derived system: `clocks.py`, `l2.py`, `placement.py`, `plic.py`, `periph.py`), `pmp.py` (the PMP of the XML, decoded and as the Ada table of `examples/pmp_xml_test`), `emit/` (the emitted files: `system.py`, `partition.py` (the format shared with `standalone.py`), `ada.py`, `config.py` (`MPFS_Config`), `hw_init.py` (the values of `./x hw initialize --system`), `system_map.py` (`MPFS_System_Map`), `boot_table.py` (`Boot_Table`), `readback.py` (the table of read-back registers), `report.py` (`system-report.md`), `ld.py`, `json.py`, `stamps.py`), `__main__.py` (`check`, `preset`, `standalone-args`, `xml`, `derive`, `gen`, `pmp`). Uses `tools/gen_ada`. The format is in `config/README.md`, the tests in `tests/host/system_yaml`, `tests/host/xml_reader`, `tests/host/derive`, `tests/host/pmp` and `tests/host/gen`. |
| `schema/system.schema.json` | The JSON schema of `system.yaml`, version 1. |
| `standalone.py` | The partition data of an image that is built without a system description: the package `MPFS_Partition` with its checks and the list of link symbols, from the parameters of `./x build`. Uses `tools/gen_ada`, `mpfs_gen/target.py` and `mpfs_gen/emit/partition.py`. The format and the checks are in `config/README.md`, the tests in `tests/host/standalone`. |
