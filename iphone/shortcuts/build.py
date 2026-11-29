#!/usr/bin/env python3
"""Compile a personal Shortcut locally. Never commit or publicly upload the credential-bearing build."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def build(endpoint: str, token_file: Path, compiler: Path, output: Path):
    token = token_file.read_text().strip()
    if not endpoint.startswith("https://") or len(token) < 32:
        raise SystemExit("Use an HTTPS endpoint and a private token of at least 32 characters.")
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    source = Path(__file__).with_name("Save Video to Photos.cherri").read_text()
    # Replacements are JSON-escaped inside quoted Cherri strings.
    source = source.replace("__ENDPOINT__", json.dumps(endpoint.rstrip("/"))[1:-1])
    source = source.replace("__TOKEN__", json.dumps(token)[1:-1])
    private_source = output / "Save Video to Photos.cherri"
    private_source.write_text(source)
    private_source.chmod(0o600)
    unsigned = output / "Save Video to Photos_unsigned.shortcut"
    compiled = subprocess.run([str(compiler.resolve()), str(private_source), "--skip-sign", "--no-ansi", "--derive-uuids"],
                              capture_output=True, text=True)
    if compiled.returncode:
        # Compiler errors could include the credential-bearing source. Redact before displaying.
        raise SystemExit((compiled.stdout + compiled.stderr).replace(token, "[private token]"))
    document = plistlib.loads(unsigned.read_bytes())
    identifiers = [item["WFWorkflowActionIdentifier"] for item in document["WFWorkflowActions"]]
    if "is.workflow.actions.savetocameraroll" not in identifiers:
        raise SystemExit("The compiled Shortcut is missing its Photos save action.")
    assert "ActionExtension" in document["WFWorkflowTypes"]
    assert identifiers.count("is.workflow.actions.downloadurl") >= 4
    # Local Apple signing only; no third-party signing service receives the private credential.
    signed = output / "Save Video to Photos.shortcut"
    result = subprocess.run(["/usr/bin/shortcuts", "sign", "--mode", "anyone", "--input", str(unsigned), "--output", str(signed)],
                            capture_output=True, text=True)
    if result.returncode: raise SystemExit("Apple Shortcut signing failed: " + result.stderr.replace(token, "[private token]")[-1000:])
    for path in output.iterdir():
        if path.is_file(): path.chmod(0o600)
    print(f"Built and signed {signed.name}; {len(identifiers)} actions, share-sheet enabled, saves to Photos.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--compiler", type=Path, default=ROOT / "build/iphone/cherri/cherri")
    parser.add_argument("--output", type=Path, default=ROOT / ".secrets/iphone/shortcut")
    args = parser.parse_args()
    build(args.endpoint, args.token_file, args.compiler, args.output)
