# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Check that the publication verifier fails closed on incomplete or changed evidence."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import verify_release


class PublishedReleaseTests(unittest.TestCase):
    def test_badge_uses_the_annotated_tag_object(self):
        tag_sha = "a" * 40
        commit_sha = "b" * 40
        with (
            patch.object(
                verify_release,
                "github_api",
                side_effect=[
                    {"ref": "refs/tags/v0.3.1", "object": {"type": "tag", "sha": tag_sha}},
                    {
                        "tag": "v0.3.1",
                        "sha": tag_sha,
                        "object": {"type": "commit", "sha": commit_sha},
                        "verification": {"verified": True, "reason": "valid"},
                    },
                ],
            ) as api,
            patch("builtins.print"),
        ):
            self.assertEqual(verify_release.github_verified_tag("v0.3.1"), (tag_sha, commit_sha))
        self.assertEqual(
            [call.args[0] for call in api.call_args_list],
            [
                "git/ref/tags/v0.3.1",
                f"git/tags/{tag_sha}",
            ],
        )

    def test_badge_rejects_bad_email(self):
        tag_sha = "a" * 40
        with (
            patch.object(
                verify_release,
                "github_api",
                side_effect=[
                    {"ref": "refs/tags/v0.3.1", "object": {"type": "tag", "sha": tag_sha}},
                    {
                        "tag": "v0.3.1",
                        "sha": tag_sha,
                        "object": {"type": "commit", "sha": "b" * 40},
                        "verification": {"verified": False, "reason": "bad_email"},
                    },
                ],
            ),
            self.assertRaisesRegex(verify_release.VerificationError, "bad_email"),
        ):
            verify_release.github_verified_tag("v0.3.1")

    def test_badge_rejects_lightweight_tag(self):
        with (
            patch.object(
                verify_release,
                "github_api",
                return_value={
                    "ref": "refs/tags/v0.3.1",
                    "object": {"type": "commit", "sha": "b" * 40},
                },
            ) as api,
            self.assertRaisesRegex(verify_release.VerificationError, "annotated tag"),
        ):
            verify_release.github_verified_tag("v0.3.1")
        api.assert_called_once_with("git/ref/tags/v0.3.1")

    def test_signature_rejects_a_different_signer(self):
        with self.assertRaisesRegex(verify_release.VerificationError, "requires a valid signature"):
            verify_release.require_signature(f"[GNUPG:] VALIDSIG {'A' * 40} 2026-12-22", "kit", "B" * 40)

    def test_checksums_require_exactly_the_expected_packages(self):
        packages = ("example.whl", "example.tar.gz")
        checksums = "".join(f"{sha256(name.encode()).hexdigest()}  {name}\n" for name in packages)
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name in packages:
                (directory / name).write_bytes(name.encode())
            manifest = directory / "SHA256SUMS"
            manifest.write_text(checksums)
            verify_release.verify_checksums(directory, packages)
            manifest.write_text(checksums + checksums)
            with self.assertRaisesRegex(verify_release.VerificationError, "duplicate entry"):
                verify_release.verify_checksums(directory, packages)
            manifest.write_text(checksums)
            (directory / "example.whl").write_bytes(b"changed")
            with self.assertRaisesRegex(
                verify_release.VerificationError, "SHA-256 mismatch for example.whl"
            ):
                verify_release.verify_checksums(directory, packages)
