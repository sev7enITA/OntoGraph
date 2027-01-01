# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Verify the tag and downloadable kits for signed OnToGraPh releases."""

import argparse
from filecmp import cmp
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "sev7enITA/OntoGraph"
GITHUB = f"https://github.com/{REPOSITORY}"
SOURCEFORGE = "https://sourceforge.net/projects/openontograph/files/python-engine"
SIGNING_KEYS = {
    "v0.1.0": ("ontograph-release-signing.asc", "3850837B8584990755E62763F99F4EF6B52CFB72"),
    "v0.2.0": ("ontograph-release-signing-v0.2.0.asc", "142CF69763FA1CFD88BEA0690DA25B010521BC53"),
    "v0.3.1": ("ontograph-release-signing-v0.3.1.asc", "5F71FFE4554DBFDD7CFA2409012D01354B146A20"),
    "v1.0.0": ("ontograph-release-signing-v0.3.1.asc", "5F71FFE4554DBFDD7CFA2409012D01354B146A20"),
}
MANIFEST = "SHA256SUMS"


class VerificationError(Exception):
    """The public release did not meet the verification requirements."""


def run(*args, env=None, timeout=60):
    result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise VerificationError(f"{args[0]} failed: {detail}")
    return result.stdout, result.stderr


def import_key(home, key, fingerprint):
    home.mkdir(mode=0o700)
    gpg = ("gpg", "--no-options", "--batch", "--homedir", str(home))
    listing, _ = run(
        *gpg, "--with-colons", "--import-options", "show-only", "--dry-run", "--import", str(key)
    )
    records = [line.split(":") for line in listing.splitlines()]
    primary_keys = [i for i, record in enumerate(records) if record[0] == "pub"]
    if len(primary_keys) != 1 or any(record[0] in ("sec", "ssb") for record in records):
        raise VerificationError(f"{key.name} must contain one public key with a fingerprint")
    position = primary_keys[0] + 1
    if (
        position == len(records)
        or records[position][0] != "fpr"
        or records[position][9:10] != [fingerprint]
    ):
        raise VerificationError(f"{key.name} does not match the pinned fingerprint")
    run(*gpg, "--import", str(key))
    return gpg


def require_signature(status, name, fingerprint):
    signers = re.findall(r"^\[GNUPG:\] VALIDSIG ([A-F0-9]+) ", status, re.MULTILINE)
    if signers != [fingerprint] or "[GNUPG:] REVKEYSIG " in status:
        raise VerificationError(f"{name} requires a valid signature from {fingerprint}")


def verify_tag(repo, tag, commit, home, fingerprint):
    git = ("git", "-C", str(repo))
    ref = f"refs/tags/{tag}"
    contents, _ = run(*git, "cat-file", "tag", ref)
    if contents.splitlines()[:3] != [f"object {commit}", "type commit", f"tag {tag}"]:
        raise VerificationError(f"{ref} must be an annotated tag for commit {commit}")
    _, status = run(
        *git,
        "-c",
        "gpg.format=openpgp",
        "-c",
        "gpg.openpgp.program=gpg",
        "verify-tag",
        "--raw",
        ref,
        env={**os.environ, "GNUPGHOME": str(home)},
    )
    require_signature(status, ref, fingerprint)
    print(f"Git tag {tag}: OpenPGP signature valid for {commit}", flush=True)


def github_api(endpoint):
    request = Request(f"https://api.github.com/repos/{REPOSITORY}/{endpoint}")
    request.add_header("Accept", "application/vnd.github+json")
    token = os.environ.get("GH_TOKEN")
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def github_tag(tag):
    reference = github_api(f"git/ref/tags/{tag}")
    obj = reference["object"]
    if reference["ref"] != f"refs/tags/{tag}" or obj["type"] != "tag":
        raise VerificationError(f"GitHub ref {tag} must point to an annotated tag")
    sha = obj["sha"]
    if re.fullmatch(r"[a-f0-9]{40}", sha) is None:
        raise VerificationError(f"GitHub ref {tag} returned an invalid object ID")
    annotated_tag = github_api(f"git/tags/{sha}")
    if (
        annotated_tag["tag"] != tag
        or annotated_tag["sha"] != sha
        or annotated_tag["object"]["type"] != "commit"
    ):
        raise VerificationError(f"GitHub returned an unexpected tag object for {tag}")
    return sha, annotated_tag["object"]["sha"], annotated_tag["verification"]


def verify_github_badge(tag, sha, verification):
    if verification["verified"] is not True or verification["reason"] != "valid":
        raise VerificationError(
            f"GitHub tag {tag} is missing the Verified status ({verification['reason']})"
        )
    print(f"GitHub tag {tag}: Verified ({sha})", flush=True)


def download(url, destination):
    try:
        run(
            "curl",
            "-q",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--connect-timeout",
            "10",
            "--max-time",
            "35",
            "--retry",
            "2",
            "--retry-max-time",
            "30",
            "--output",
            str(destination),
            url,
            timeout=80,
        )
    except VerificationError as error:
        raise VerificationError(f"Could not download {url}: {error}") from error


def verify_file(gpg, file, fingerprint):
    status, _ = run(
        *gpg, "--status-fd", "1", "--verify", str(file.with_name(file.name + ".asc")), str(file)
    )
    require_signature(status, file.name, fingerprint)


def digest_file(file):
    digest = sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_checksums(directory, packages):
    recorded = {}
    for line in (directory / MANIFEST).read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        if match is None or match[2] in recorded:
            raise VerificationError(f"{MANIFEST} contains an invalid or duplicate entry")
        recorded[match[2]] = match[1].lower()
    if recorded.keys() != set(packages):
        raise VerificationError(f"{MANIFEST} must list exactly the released wheel and source archive")
    for name in packages:
        if digest_file(directory / name) != recorded[name]:
            raise VerificationError(f"SHA-256 mismatch for {name}")


def verify_kit(directory, archive, members, packages, key, fingerprint, gpg):
    verify_file(gpg, directory / archive, fingerprint)
    unpacked = directory / "verified-kit"
    unpacked.mkdir()
    with ZipFile(directory / archive) as kit:
        entries = kit.namelist()
        # Older kits can also include a README. Extract only the expected components.
        if len(entries) != len(set(entries)) or not set(members).issubset(entries):
            raise VerificationError(f"{archive} has missing or duplicate entries")
        for name in members:
            with kit.open(name) as source, (unpacked / name).open("wb") as target:
                shutil.copyfileobj(source, target)
    if not cmp(unpacked / key.name, key, shallow=False):
        raise VerificationError(f"{archive} contains a different public key")
    for name in (MANIFEST, *packages):
        verify_file(gpg, unpacked / name, fingerprint)
    verify_checksums(unpacked, packages)
    return unpacked


def verify_published_release(tag, directory, key, fingerprint, home, gpg):
    version = tag[1:]
    packages = (f"ontograph-{version}-py3-none-any.whl", f"ontograph-{version}.tar.gz")
    signed_files = (MANIFEST, *packages)
    members = (key.name, *signed_files, *(name + ".asc" for name in signed_files))
    archive = f"OnToGraPh-engine-{tag}.zip"
    mirror_files = (archive, archive + ".asc")

    tag_sha, commit, verification = github_tag(tag)
    release = github_api(f"releases/tags/{tag}")
    if release["tag_name"] != tag or release["draft"] or not release["published_at"]:
        raise VerificationError(f"GitHub release {tag} must be published")
    repo = directory / "git"
    run("git", "init", "--quiet", str(repo))
    ref = f"refs/tags/{tag}"
    run(
        "git",
        "-C",
        str(repo),
        "fetch",
        "--quiet",
        "--depth=1",
        "--no-tags",
        f"{GITHUB}.git",
        f"{ref}:{ref}",
    )
    fetched, _ = run("git", "-C", str(repo), "rev-parse", "--verify", ref)
    if fetched.strip() != tag_sha:
        raise VerificationError(f"Fetched tag {tag} differs from the GitHub tag object")
    verify_tag(repo, tag, commit, home, fingerprint)

    github_kit = directory / "github"
    github_kit.mkdir()
    for name in (*mirror_files, *members):
        download(f"{GITHUB}/releases/download/{tag}/{name}", github_kit / name)
    unpacked = verify_kit(github_kit, archive, members, packages, key, fingerprint, gpg)
    for name in members:
        if not cmp(github_kit / name, unpacked / name, shallow=False):
            raise VerificationError(f"GitHub standalone asset {name} differs from the signed ZIP")
    print(
        "GitHub kit: ZIP, manifest, wheel and source signatures valid; both SHA-256 checks passed",
        flush=True,
    )

    sourceforge_kit = directory / "sourceforge"
    sourceforge_kit.mkdir()
    for name in mirror_files:
        download(f"{SOURCEFORGE}/{tag}/{name}/download", sourceforge_kit / name)
    verify_kit(sourceforge_kit, archive, members, packages, key, fingerprint, gpg)
    print(
        "SourceForge kit: ZIP, manifest, wheel and source signatures valid; both SHA-256 checks passed",
        flush=True,
    )
    for name in mirror_files:
        if not cmp(github_kit / name, sourceforge_kit / name, shallow=False):
            raise VerificationError(f"GitHub and SourceForge publish different bytes for {name}")
    print(
        "GitHub and SourceForge: signed ZIP and detached signature are byte-for-byte identical", flush=True
    )
    verify_github_badge(tag, tag_sha, verification)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    local_tag = commands.add_parser("tag", help="verify a local signed tag against the expected commit")
    local_tag.add_argument("tag")
    local_tag.add_argument("--commit", required=True)
    published = commands.add_parser("published", help="verify the live GitHub and SourceForge kits")
    published.add_argument("tag")
    args = parser.parse_args()

    try:
        if args.tag not in SIGNING_KEYS:
            raise VerificationError(f"No OpenPGP signing key pinned for {args.tag!r}")
        filename, fingerprint = SIGNING_KEYS[args.tag]
        key = ROOT / "docs" / "keys" / filename
        with tempfile.TemporaryDirectory(prefix="og-release-") as tmp:
            directory = Path(tmp)
            home = directory / "gpg"
            gpg = import_key(home, key, fingerprint)
            if args.command == "tag":
                verify_tag(ROOT, args.tag, args.commit, home, fingerprint)
            else:
                verify_published_release(args.tag, directory, key, fingerprint, home, gpg)
    except (
        VerificationError,
        OSError,
        ValueError,
        KeyError,
        BadZipFile,
        subprocess.TimeoutExpired,
    ) as error:
        print(f"Release verification failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
