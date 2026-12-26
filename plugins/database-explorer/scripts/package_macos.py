#!/usr/bin/env python3
"""Build a private development-folder ZIP for macOS arm64. No publishing."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

root = Path(__file__).resolve().parent.parent
os.chdir(root)
dist = root / "dist"
dist.mkdir(exist_ok=True)
out = dist / "Winc-DatabaseExplorer-0.1.0-macOS-arm64.zip"
with tempfile.TemporaryDirectory(dir=dist) as tmp:
    folder = Path(tmp) / "DatabaseExplorer"
    (folder / "bin").mkdir(parents=True)
    third_party = folder / "THIRD_PARTY"
    third_party.mkdir()
    subprocess.run(["go", "build", "-trimpath", "-ldflags=-s -w", "-o",
                    str(folder / "bin/winc-db"), "."], check=True,
                   env={**os.environ, "CGO_ENABLED":"0","GOOS":"darwin","GOARCH":"arm64"})
    for f in ("README.md", "LICENSE", "CHANGELOG.md"):
        shutil.copyfile(root / f, folder / f)
    manifest = json.loads((root / "plugin.json").read_text())
    manifest["platforms"] = ["macos"]
    manifest["permissions"] = [{"kind": "process", "command": "${plugin:dir}/bin/winc-db"}]
    manifest["main"] = {"command":"${plugin:dir}/bin/winc-db"}
    manifest.pop("requires", None)
    (folder / "plugin.json").write_text(json.dumps(manifest, indent=2)+"\n")
    (folder / "INSTALL.txt").write_text("""Development prototype for Apple Silicon.
Requires Winc 0.4.0 dev Code Plugins; not Winc 0.3.1030.
Extract to a permanent folder, retaining bin/winc-db and its executable bit.
Enable Plugins and choose Load Development Plugin, select DatabaseExplorer,
and approve only the bundled executable. No PATH configuration is needed.
Configure a dedicated read-only account in the plugin settings.
Cross-compiled on Linux; not executed on macOS; not signed or notarized.
PostgreSQL verified on Linux; real MySQL server and desktop GUI pending.
Source: https://github.com/theoneLee/Winc/tree/plugin/database-explorer/plugins/database-explorer
""")
    modules = subprocess.check_output(["go", "list", "-m", "-json", "all"], text=True)
    decoder = json.JSONDecoder()
    i = 0
    while i < len(modules):
        while i < len(modules) and modules[i].isspace(): i += 1
        if i == len(modules): break
        module, i = decoder.raw_decode(modules, i)
        if module.get("Main") or not module.get("Dir"): continue
        src = Path(module["Dir"])
        target = third_party / re.sub(r"[^A-Za-z0-9._-]", "_", module["Path"])
        for pat in ("LICENSE*", "COPYING*", "NOTICE*", "PATENTS*"):
            for p in src.glob(pat):
                if p.is_file():
                    target.mkdir(exist_ok=True)
                    shutil.copyfile(p, target / p.name)
    goroot = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip())
    for f in ("LICENSE", "PATENTS"):
        if (goroot / f).exists(): shutil.copyfile(goroot / f, third_party / ("Go-"+f))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                archive.write(f, f.relative_to(folder.parent))
with zipfile.ZipFile(out) as archive:
    assert archive.testzip() is None
    assert (archive.getinfo("DatabaseExplorer/bin/winc-db").external_attr >> 16) & 0o111
print(out.name, out.stat().st_size, "bytes")
