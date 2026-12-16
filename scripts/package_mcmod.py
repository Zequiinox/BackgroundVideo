import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

VALUE_PATTERN = re.compile(
    r'^\s*inline\s+constexpr\s+std::string_view\s+'
    r'(Name|Author|Description|Version)\s*=\s*"((?:\\.|[^"\\])*)";\s*$'
)
REQUIRED_VALUES = ("Name", "Author", "Description", "Version")
LIBRARY_NAME = "libBackgroundVideo.so"
VIDEO_ENTRY = "resources/background.mp4"
MINECRAFT_VERSIONS = ["1.27.0.20_RC0"]


def parse_version(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = VALUE_PATTERN.match(line)
        if match:
            values[match.group(1)] = bytes(match.group(2), "utf-8").decode("unicode_escape")
    missing = [name for name in REQUIRED_VALUES if not values.get(name)]
    if missing:
        raise ValueError("Missing version metadata: " + ", ".join(missing))
    return values


def build_manifest(values: dict[str, str], with_video: bool) -> dict[str, object]:
    name = values["Name"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        raise ValueError(f"Invalid mod folder name: {name}")
    overwrite = ["icon.png"] + ([VIDEO_ENTRY] if with_video else [])
    return {
        "type": "preload-native",
        "name": name,
        "author": values["Author"],
        "description": values["Description"],
        "version": values["Version"],
        "minecraft_versions": MINECRAFT_VERSIONS,
        "entry": LIBRARY_NAME,
        "icon": "icon.png",
        "overwrite_files": overwrite,
        "overwrite_folders": [],
    }


def write_package(
    library: Path,
    icon: Path,
    video: Path | None,
    version_header: Path,
    output: Path,
) -> None:
    files = {LIBRARY_NAME: library, "icon.png": icon}
    with_video = video is not None and video.is_file()
    if with_video:
        files[VIDEO_ENTRY] = video
    elif video is not None:
        print("note: optional video not found; packaging without it.", file=sys.stderr)

    for name, path in (*files.items(), ("Version header", version_header)):
        if not path.is_file():
            raise FileNotFoundError(f"Package input not found: {path} (entry {name})")

    manifest = build_manifest(parse_version(version_header), with_video)
    manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=output.parent) as temp_dir:
        temporary = Path(temp_dir) / output.name
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            archive.writestr("manifest.json", manifest_text)
            for name, path in files.items():
                compression = zipfile.ZIP_STORED if name.endswith(".mp4") else zipfile.ZIP_DEFLATED
                archive.write(path, name, compress_type=compression)

        with zipfile.ZipFile(temporary) as archive:
            expected = {"manifest.json", *files}
            if set(archive.namelist()) != expected:
                raise RuntimeError(f"Unexpected package entries: {sorted(archive.namelist())}")
            if json.loads(archive.read("manifest.json")) != manifest:
                raise RuntimeError("Manifest verification failed")
            for name, path in files.items():
                if archive.getinfo(name).file_size != path.stat().st_size:
                    raise RuntimeError(f"Package verification failed for {name}")
            invalid = archive.testzip()
            if invalid is not None:
                raise RuntimeError(f"Package verification failed for {invalid}")
        temporary.replace(output)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument("--icon", required=True, type=Path)
    parser.add_argument("--video", type=Path, default=None)
    parser.add_argument("--version-header", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        write_package(
            args.library.resolve(),
            args.icon.resolve(),
            args.video.resolve() if args.video else None,
            args.version_header.resolve(),
            args.output.resolve(),
        )
    except Exception as error:
        print(error, file=sys.stderr)
        return 1
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
