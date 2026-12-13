"""Install verified EDB PostgreSQL binaries into the ignored local project directory."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
VERSION = "18.7-1"
URL = f"https://get.enterprisedb.com/postgresql/postgresql-{VERSION}-windows-x64-binaries.zip"
SHA256 = "ead0bbc27fb678fa24dcf86b738981323042abd073c744103bf7f3aed23f9a33"
ROOT = BACKEND / ".local-postgres"
INSTALL = ROOT / "pgsql"
RECORD = ROOT / "installation.json"


class IntegrityError(Exception):
    """Stop rather than execute modified or unidentified binaries."""


def digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def safe_member(name, destination):
    target = (destination / name).resolve()
    if not target.is_relative_to(destination.resolve()):
        raise IntegrityError("Unsafe archive path; installation stopped.")
    return target


def verify_installed():
    if not RECORD.is_file():
        raise IntegrityError("Installation provenance is missing; existing files were preserved.")
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    if record.get("archiveSha256") != SHA256 or record.get("source") != URL:
        raise IntegrityError("Installation provenance differs from the pinned official release.")
    expected = record["binaryHashes"]
    actual = {
        p.relative_to(INSTALL).as_posix(): digest(p)
        for p in INSTALL.rglob("*")
        if p.is_file() and p.suffix.lower() in {".exe", ".dll"}
    }
    if not expected or actual != expected:
        raise IntegrityError("Installed EXE/DLL files changed; startup stopped for review.")
    return INSTALL / "bin"


def install(archive=None):
    if sys.platform != "win32":
        raise IntegrityError("This installer is for Windows x64 only.")
    if INSTALL.exists():
        verify_installed()
        print("Verified PostgreSQL installation already exists; files preserved.")
        return
    ROOT.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(URL + ".sha256", timeout=25) as response:
        upstream = response.read(1024).decode("ascii").split()[0].lower()
    if upstream != SHA256:
        raise IntegrityError("Official checksum changed; installation stopped for review.")
    archive = Path(archive) if archive else ROOT / "postgresql-official.zip"
    if not archive.exists():
        partial = archive.with_suffix(".part")
        if partial.exists():
            raise IntegrityError("An unfinished download exists; inspect it before retrying.")
        with urllib.request.urlopen(URL, timeout=45) as source, partial.open("xb") as output:
            while chunk := source.read(4 * 1024 * 1024):
                output.write(chunk)
        partial.rename(archive)
    if digest(archive) != SHA256:
        raise IntegrityError("Archive checksum mismatch; nothing was extracted or executed.")
    staging = ROOT / "install-staging"
    with zipfile.ZipFile(archive) as package:
        members = [
            m
            for m in package.infolist()
            if m.filename.startswith(("pgsql/bin/", "pgsql/lib/", "pgsql/share/"))
        ]
        for member in package.infolist():
            safe_member(member.filename, staging)
        if staging.exists():
            expected = {m.filename for m in members if not m.is_dir()}
            actual = {p.relative_to(staging).as_posix() for p in staging.rglob("*") if p.is_file()}
            if actual != expected or any(
                digest(staging / m.filename) != hashlib.sha256(package.read(m)).hexdigest()
                for m in members
                if not m.is_dir()
            ):
                raise IntegrityError(
                    "Existing staging differs from the official archive; installation stopped."
                )
        else:
            staging.mkdir()
            for member in members:
                package.extract(member, staging)
    extracted = staging / "pgsql"
    # All executable/native library files must have a valid EDB publisher signature.
    escaped = str(extracted).replace("'", "''")
    command = (
        "$ErrorActionPreference='Stop'; "
        f"$files=Get-ChildItem -LiteralPath '{escaped}' -Recurse -File | "
        "Where-Object {$_.Extension -in '.exe','.dll'}; "
        "@($files | ForEach-Object { $s=Get-AuthenticodeSignature -LiteralPath $_.FullName; "
        "[pscustomobject]@{status=[string]$s.Status;publisher=$s.SignerCertificate.Subject} }) | ConvertTo-Json -Compress"
    )
    checked = subprocess.run(
        [shutil.which("pwsh") or "powershell.exe", "-NoProfile", "-Command", command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if checked.returncode:
        raise IntegrityError("Publisher signatures could not be verified; installation stopped.")
    signatures = json.loads(checked.stdout)
    if not signatures or any(
        s["status"] != "Valid" or "EnterpriseDB Corporation" not in (s["publisher"] or "")
        for s in signatures
    ):
        raise IntegrityError("Unexpected native binary signature; installation stopped.")
    hashes = {
        p.relative_to(extracted).as_posix(): digest(p)
        for p in extracted.rglob("*")
        if p.is_file() and p.suffix.lower() in {".exe", ".dll"}
    }
    if (
        not {"bin/postgres.exe", "bin/initdb.exe", "bin/pg_ctl.exe", "bin/psql.exe"}
        <= hashes.keys()
    ):
        raise IntegrityError("Required official executables are missing.")
    if (
        extracted.resolve().parent != staging.resolve()
        or INSTALL.resolve().parent != ROOT.resolve()
    ):
        raise IntegrityError("Installation destination is outside the intended project directory.")
    extracted.rename(INSTALL)
    staging.rmdir()
    RECORD.write_text(
        json.dumps(
            {
                "source": URL,
                "sourcePage": "https://www.postgresql.org/download/windows/",
                "archiveSha256": SHA256,
                "version": VERSION,
                "validPublisherSignatures": len(signatures),
                "binaryHashes": hashes,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    verify_installed()
    print(
        f"Installed PostgreSQL {VERSION}: checksum and {len(signatures)} EDB signatures verified."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive", type=Path, help="Reuse an official archive with the exact pinned hash"
    )
    args = parser.parse_args()
    try:
        install(args.archive)
    except (IntegrityError, OSError, ValueError, zipfile.BadZipFile) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from None
