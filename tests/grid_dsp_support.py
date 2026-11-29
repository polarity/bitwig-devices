"""Run the pinned Windows Grid compiler and support its generated sample ABI."""

import ctypes as c
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PROFILE = Path(os.environ.get("BITWIG_PREFLIGHT_COMPILER_INPUTS",
                             ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.7/compiler-inputs.json"))
PREFLIGHT_LLVM_DIR = os.environ.get("BITWIG_PREFLIGHT_LLVM_DIR")
PREFLIGHT_POLY_LLVM_DIR = os.environ.get("BITWIG_PREFLIGHT_POLY_LLVM_DIR")
AVAILABLE = sys.platform == "win32" and (PREFLIGHT_LLVM_DIR or PROFILE.is_file())
sys.path.insert(0, str(ROOT / "scripts"))
import compiler_profiles  # noqa: E402


def aligned(ctype):
    raw = c.create_string_buffer(c.sizeof(ctype) + 31)
    return ctype.from_buffer(raw, (-c.addressof(raw)) % 32)


class Event(c.Structure):
    _fields_ = [("timestamp", c.c_int32), ("value", c.c_uint8)]


class InputEventPort(c.Structure):
    _fields_ = [("data", c.c_void_p), ("unused_callbacks", c.c_void_p * 2),
                ("count", c.c_int32), ("unused_capacity", c.c_int32), ("stride", c.c_int32)]


def grid_ir(*sources: Path, sample_rate: int, polyphonic: bool = False, block_size: int = 1,
            compiler_inputs: Path = PROFILE) -> list[str]:
    def read_modules(directory):
        return [(directory / f"{index}.ll").read_text(encoding="utf-8") for index in range(len(sources))]

    if PREFLIGHT_LLVM_DIR and not polyphonic and block_size == 1 and sample_rate == 44100:
        return read_modules(Path(PREFLIGHT_LLVM_DIR))
    if PREFLIGHT_POLY_LLVM_DIR and polyphonic and block_size == 1024 and sample_rate == 44100:
        return read_modules(Path(PREFLIGHT_POLY_LLVM_DIR))
    inputs, profile = compiler_profiles.validate_inputs(compiler_inputs)
    frontend = {"6.1.3": "windows-6.1.3", "6.1.7": "windows-6.1.7"}[profile["version"]]
    install = Path(inputs["libs"]).resolve().parent.parent
    with tempfile.TemporaryDirectory() as temporary:
        subprocess.run([inputs.get("javac", "javac"), "--release", "17", "-d", temporary,
                        str(ROOT / "tools/host_compiler/NitroSemanticProbe.java")],
                       check=True, capture_output=True, timeout=60)
        cp = os.pathsep.join((temporary, inputs["jar"], inputs["libs"]))
        result = subprocess.run([inputs["java"], f"-DinstallationRoot={install}",
                                 f"-Dnitro.frontend={frontend}", f"-Dnitro.sampleRate={sample_rate}",
                                 f"-Dnitro.polyphonic={str(polyphonic).lower()}",
                                 f"-Dnitro.blockSize={block_size}",
                                 f"-Dnitro.llvm.output={temporary}", "-cp", cp, "NitroSemanticProbe",
                                 *map(str, sources)],
                                check=True, capture_output=True, text=True, encoding="utf-8", timeout=60)
        if result.stdout.count("OK\t") != len(sources):
            raise AssertionError(result.stdout)
        return read_modules(Path(temporary))


