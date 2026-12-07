# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-021
"""The hash stamps of the outputs of a system.

  Stamps                    the SHA-256 of the MSS Configurator XML and of system.yaml, the version of the generator
  generator_version(root)   `git describe --always --dirty` of the repository, or "unknown"
  file_sha256(path)         the SHA-256 of a file as a hex string

System_Hash, the fourth stamp, is the SHA-256 of the canonical system.json (emit/system.py).
"""
import subprocess
from dataclasses import dataclass
from pathlib import Path

from gen_ada import digest


@dataclass(frozen=True, slots=True)
class Stamps:
    """The hash stamps of an output: <xml_sha256> and <yaml_sha256> of the inputs, <generator_version> the
    version of the generator (git describe), <yaml> and <xml> the inputs as the outputs name them (relative to
    the root of the repository where they lie below it), <name> the name of the system (the directory of its
    description)."""
    name: str
    yaml: str
    yaml_sha256: str
    xml: str
    xml_sha256: str
    generator_version: str


def generator_version(root: Path) -> str:
    """`git describe --always --dirty` of the repository at <root>, "unknown" without git or a repository."""
    try:
        done = subprocess.run(["git", "-C", str(root), "describe", "--always", "--dirty", "--abbrev=12"],
                              capture_output=True, text=True, check=False)
    except OSError:
        return "unknown"
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else "unknown"


def file_sha256(path: Path) -> str:
    return digest.file_digest(path)
