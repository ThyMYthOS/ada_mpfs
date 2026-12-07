# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
"""Write a file of register values in the format of hw/hw_init.json of the configuration generator, with the values
that hw/mss_init.py reads from an MSS Configurator XML, for the tests of `initialize.py --values` (run.sh).

    values_json.py XML OUT
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hw"))

import mss_init  # noqa: E402

xml, out = Path(sys.argv[1]), Path(sys.argv[2])
values = mss_init.load(xml)
registers = [{"name": name, "register": "", "address": 0, "value": value} for name, value in values.registers.items()]
out.write_text(json.dumps({"system": "test", "system_hash": "0" * 64,
                           "xml": {"file": values.source, "sha256": values.sha256},
                           "yaml": {"file": "", "sha256": ""}, "design": values.design,
                           "defects": dict(values.defects), "registers": registers}, indent=1) + "\n")
