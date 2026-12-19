"""Build a verified portable ZIP from an explicit list of public artifacts."""

import argparse
import hashlib
from pathlib import Path
import posixpath
import re
import runpy
import shutil
from tempfile import TemporaryDirectory
import zipfile


def validate_archive(path, files):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(files) or set(names) != set(files) or archive.testzip():
            raise ValueError("Portable ZIP contents or CRC invalid")
        for name, data in files.items():
            if archive.read(name) != data:
                raise ValueError(f"Mismatch in {name}")


def portable_markdown(name, data, names, tag):
    def rewrite(match):
        dest = match.group(1)
        if ":" in dest or dest.startswith("#"):
            return match.group()
        target = posixpath.normpath(posixpath.join(posixpath.dirname(name), dest.split("#")[0]))
        if target in names:
            return match.group()
        if target == "docs/PROMPT.md":
            target = "PROMPT.md"
        if target.startswith("../") or not (Path(__file__).resolve().parents[1] / target).is_file():
            raise ValueError(f"Broken reference {name} -> {dest}")
        return f"](https://github.com/SHISGAY114514/pulse-wireless-battery/blob/{tag}/{target})"
    return re.sub(r"\]\(([^\s)]+)\)", rewrite, data.decode("utf-8")).encode("utf-8")


def main(output_dir=None):
    repo = Path(__file__).resolve().parent.parent
    release = Path(output_dir).resolve() if output_dir else repo / "release"
    release.mkdir(parents=True, exist_ok=True)
    exe = repo / "dist" / "PULSE.exe"
    files = {"PULSE.exe": exe}
    for name in ("README.md", "LICENSE", "NOTICE.md", "CHANGELOG.md", "CONTRIBUTING.md"):
        files[name] = repo / name
    for name in (
        "ARCHITECTURE.md",
        "OPTIMIZATION.md",
        "UI_DESIGN.md",
        "tray-icons.png",
        "DEVICE_ARTWORK.md",
        "THIRD_PARTY_LICENSES.txt",
        "VALIDATION.md",
        "DEVICE_SUPPORT.md",
        "KEYBOARD_SUPPORT.md",
        "ZOWIE_SUPPORT.md",
        "U2_8008_INVESTIGATION.md",
        "u2-service-evidence.json",
        "PROTOCOLS.md",
        "REFERENCES.md",
        "UPSTREAM_README.md",
        "RK_R98_RESEARCH.md",
        "firmware-evidence.json",
        "rk98-evidence.json",
    ):
        files["docs/" + name] = repo / "docs" / name
    tag = "v" + runpy.run_path(str(repo / "version.py"))["VERSION"]
    data = {name: path.read_bytes() for name, path in files.items()}
    for name, blob in data.items():
        if name.endswith(".md"):
            data[name] = portable_markdown(name, blob, data, tag)
    with TemporaryDirectory(dir=release) as temp:
        pending = Path(temp)
        archive = pending / "PULSE-portable.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
            for name, blob in data.items():
                package.writestr(name, blob)
        validate_archive(archive, data)
        shutil.copy2(exe, pending / "PULSE.exe")
        checksums = "".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
            for path in (pending / "PULSE.exe", archive)
        )
        (pending / "SHA256SUMS.txt").write_text(checksums, encoding="utf-8")
        for output in ("PULSE.exe", "PULSE-portable.zip", "SHA256SUMS.txt"):
            (pending / output).replace(release / output)
    print(checksums)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="Defaults to the repository release directory")
    main(parser.parse_args().output_dir)
