# SPDX-FileCopyrightText: 2026 Manuel Stahl <thymythos@googlemail.com>
# SPDX-License-Identifier: Apache-2.0
#
# @req GEN-021
"""The hash stamps of the outputs of a system.

  Stamps                    the SHA-256 of the MSS Configurator XML and of system.yaml, the version of the generator
  generator_version(root)   `git describe --always --dirty` of the repository, or "unknown"
  file_sha256(path)         the SHA-256 of a file as a hex string
  ada_header(stamps, text)  the licence header, the notice of the generated file and <text> of an Ada unit of a
                            system
  ada_stamps(stamps, hash)  the four stamps as String constants of an Ada unit

System_Hash, the fourth stamp, is the SHA-256 of the canonical system.json (emit/system.py).
"""
import subprocess
from dataclasses import dataclass
from pathlib import Path

from gen_ada import ada, digest, spdx

SCRIPT = "config/gen/mpfs_gen"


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


def ada_header(stamps: Stamps, text: str) -> list[str]:
    """The first lines of an Ada unit of a system: the licence tags, the notice that the file is generated from the
    inputs of <stamps>, and <text> as a comment."""
    out = spdx.header("ada", "Apache-2.0").splitlines()
    out += ["--", *ada.comment(ada.generated_notice(SCRIPT, f"the system description {stamps.yaml} and the MSS "
                                                            f"Configurator XML {stamps.xml}"), "")]
    out += ["--", *ada.comment(text, "")]
    return out


def ada_stamps(stamps: Stamps, system_hash: str) -> list[str]:
    """XML_SHA256, YAML_SHA256, Generator_Version and System_Hash as String constants, with their comment."""
    out = ada.comment("The SHA-256 of the MSS Configurator XML and of system.yaml, the version of the generator "
                      "(git describe) and System_Hash, the SHA-256 of the canonical system.json.")
    for name, value in (("XML_SHA256", stamps.xml_sha256), ("YAML_SHA256", stamps.yaml_sha256),
                        ("Generator_Version", stamps.generator_version), ("System_Hash", system_hash)):
        out += [f"   {name} : constant String :=", f"     \"{value}\";"]
    return out
