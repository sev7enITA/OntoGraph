# Verify an OnToGraPh Python engine release

The release includes a wheel, a source archive, detached OpenPGP signatures for both files, and a signed SHA-256 manifest. The same signed files are carried in the SourceForge distribution archive. GitHub Actions also provides provenance tying each package to the tested `main` commit.

## Verify the signing identity

Obtain the [OpenPGP public key](keys/ontograph-release-signing.asc) from the canonical GitHub repository. The release key fingerprint is:

```text
3850837B8584990755E62763F99F4EF6B52CFB72
```

Compare the complete fingerprint before importing a key. An isolated verification directory keeps the release key separate from other keys on your machine.

```sh
verify_home=$(mktemp -d)
chmod 700 "$verify_home"
gpg --homedir "$verify_home" --batch --with-colons \
  --import-options show-only --dry-run --import ontograph-release-signing.asc
```

Check that the primary `fpr` line matches the published fingerprint and that the file contains only the expected key. Import it only after that comparison.

```sh
gpg --homedir "$verify_home" --batch --import ontograph-release-signing.asc
```

## Verify files downloaded from GitHub or SourceForge

For the mirror archive, download its detached `.asc` signature and check it before unpacking:

```sh
gpg --homedir "$verify_home" --batch --verify \
  OnToGraPh-engine-v0.1.0.zip.asc OnToGraPh-engine-v0.1.0.zip
```

In the directory with the two packages, verify the manifest first, then the package signatures and digests:

```sh
gpg --homedir "$verify_home" --batch --verify SHA256SUMS.asc SHA256SUMS
gpg --homedir "$verify_home" --batch --verify \
  ontograph-0.1.0-py3-none-any.whl.asc ontograph-0.1.0-py3-none-any.whl
gpg --homedir "$verify_home" --batch --verify \
  ontograph-0.1.0.tar.gz.asc ontograph-0.1.0.tar.gz
shasum -a 256 -c SHA256SUMS
```

Stop if any signature or digest check fails. For the source tag, import the same verified key and run `GNUPGHOME="$verify_home" git verify-tag v0.1.0` from the cloned repository. Check the release notes for the full source commit and use the [provenance procedure](QUALITY-AND-PACKAGING.md#verify-a-candidate) to verify each package against the canonical GitHub repository and workflow.

For this release, use the [GitHub release](https://github.com/sev7enITA/OntoGraph/releases/tag/v0.1.0) or the [SourceForge mirror](https://sourceforge.net/projects/openontograph/files/python-engine/v0.1.0/). These links identify the signed Python package. Earlier project snapshot archives have separate release records.
