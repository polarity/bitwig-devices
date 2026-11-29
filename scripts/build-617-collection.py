"""Build Bitwig 6.1.7 candidates from the preflighted 6.1.3 collection and original Nitro sources."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import compiler_profiles as compiler
import document_lints
import project_contracts


ROOT = Path(__file__).resolve().parents[1]
BASELINE_PROFILE = "windows-x86_64-bitwig-6.1.3"
COLLECTION = (
    "chord-arp", "filar", "halftime", "multiband-fx-4", "normalizer", "orbit",
    "ott", "prism", "rivet", "shard", "step-sequencer", "stutter",
)


def nitro_storages(document: dict):
    for atom in document_lints.owned_objects(document["body"]):
        fields = atom["fields"]
        if "code_storage#10421" not in fields:
            continue
        entry = fields["code_storage#10421"]
        if not entry.get("value"):
            continue
        if fields["is_code_storage_binary_ast#14616"]["value"] is not True or entry["value"][0] != 0:
            raise ValueError("Expected a binary Nitro AST with a zero storage prefix")
        yield entry


def execute(*args) -> bytes:
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, timeout=180).stdout


def build(args) -> None:
    compiler_inputs = args.compiler_inputs.resolve()
    output_dir = args.out.resolve()
    inputs, profile = compiler.validate_inputs(compiler_inputs)
    if profile["version"] != "6.1.7":
        raise ValueError("The collection requires an exact Bitwig 6.1.7 compiler profile")
    parser, _ = compiler.document_parser(inputs, profile)
    summary = ROOT / "build/offline-device-matrix" / BASELINE_PROFILE / "summary.json"
    baseline = json.loads(summary.read_text(encoding="utf-8"))
    if baseline["profileId"] != BASELINE_PROFILE:
        raise ValueError("Wrong baseline matrix profile")
    gates = {row["device"]: row for row in baseline["results"]}
    output_dir.mkdir(parents=True, exist_ok=True)
    javac = shutil.which(inputs.get("javac") or "javac")
    if javac is None:
        raise ValueError("A JDK is required to build the Nitro reader probe")

    records = []
    with tempfile.TemporaryDirectory(prefix="collection-", dir=output_dir) as temporary:
        stage = Path(temporary)
        execute(javac, "--release", "17", "-d", stage, ROOT / "tools/host_compiler/NitroReadProbe.java")
        cp = os.pathsep.join(map(str, (stage, inputs["jar"], inputs["libs"])))
        for slug in COLLECTION:
            if gates[slug]["status"] != "pass":
                raise ValueError(f"{slug} did not pass the baseline gate")
            workspace = ROOT / "devices" / slug
            manifest = project_contracts.load(workspace / project_contracts.MANIFEST)
            source_build = workspace / manifest["output"]["path"]
            name = source_build.name
            if compiler.digest(source_build) != gates[slug]["artifactSha256"]:
                raise ValueError(f"{slug} baseline build does not match its preflight hash")

            artifact = stage / name
            encodings = {}
            for index, relative in enumerate(manifest["sources"]["nitro"]):
                payload_path = stage / f"{slug}-source-{index}.ast"
                compiler.compile_source((workspace / relative).resolve(), payload_path, compiler_inputs)
                payload = payload_path.read_bytes()
                encodings[compiler.unpack_ast(payload, profile)] = payload
            document = json.loads(execute(parser, "to-json", source_build))
            for storage in nitro_storages(document):
                ast = bytes(storage["value"][1:])
                if ast not in encodings:
                    raise ValueError(f"{name} contains an AST with no matching 6.1.7 source compilation")
                storage["value"] = [0, *encodings[ast]]
            description = stage / f"{slug}.json"
            description.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
            repeat = stage / f"repeat-{name}"
            for output in (artifact, repeat):
                execute(parser, "from-json", description, output)
            if repeat.read_bytes() != artifact.read_bytes():
                raise ValueError(f"Document serialization was not deterministic for {name}")

            execute(parser, "roundtrip", artifact)
            recovered = json.loads(execute(parser, "to-json", artifact))
            errors = [f for f in document_lints.lint_document(recovered) if f.severity == "error"]
            if errors:
                raise ValueError(f"{name} failed document lint: {errors}")
            probes = []
            for index, storage in enumerate(nitro_storages(recovered)):
                probe = stage / f"{slug}-embedded-{index}.ast"
                payload = bytes(storage["value"][1:])
                probe.write_bytes(payload)
                storage["value"] = [0, *compiler.unpack_ast(payload, profile)]
                probes.append(probe)
            if not probes:
                raise ValueError(f"{name} contains no Nitro code")
            execute(inputs["java"], "-cp", cp, "NitroReadProbe", *probes)
            if recovered != json.loads(execute(parser, "to-json", source_build)):
                raise ValueError(f"{name} differs from its baseline after Nitro inflation")

            records.append({"file": name, "artifactSha256": compiler.digest(artifact),
                            "baselineSha256": gates[slug]["artifactSha256"], "nitroAtoms": len(probes)})
            print(f"{name}: pass ({len(probes)} Nitro atoms)", flush=True)

        for record in records:
            (stage / record["file"]).replace(output_dir / record["file"])
    (output_dir / "manifest.json").write_text(json.dumps({
        "profileId": inputs["profileId"], "status": "ready-for-controlled-host-test", "files": records,
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compiler-inputs", type=Path, required=True)
    cli.add_argument("--out", type=Path, default=ROOT / "build/bitwig-6.1.7-collection")
    build(cli.parse_args())
