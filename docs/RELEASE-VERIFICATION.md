# Verify an OnToGraPh Python engine release

The release includes a wheel, a source archive, detached OpenPGP signatures for both files, and a signed SHA-256 manifest. The same signed files are carried in the SourceForge distribution archive. GitHub Actions also provides provenance tying each package to the tested `main` commit.

## Check the live GitHub and SourceForge distributions

Run the read-only verifier from the canonical repository checkout. It requires Python 3.10 or later, Git, GnuPG and curl.

```sh
python3 -m tools.verify_release published v1.0.0
```

The verifier requires GitHub to mark the annotated tag itself as `Verified` and independently checks its OpenPGP signature against the pinned fingerprint. It downloads the two public kits, verifies the ZIP and package signatures and both SHA-256 checksums, and compares the ZIP and its detached signature byte for byte. It exits with an error if any check fails.

The [Verify published kits workflow](https://github.com/sev7enITA/OntoGraph/actions/workflows/verify-published-kits.yml) runs when a GitHub engine release is published. To check a release again, use **Run workflow** on `main` and enter its exact tag. Before tagging a new version, add its public key and fingerprint to the allowlist in [the verifier](../tools/verify_release.py).

### 自动验证已发布的软件包

在官方仓库的检出目录中执行上述命令，需要 Python 3.10 或更高版本、Git、GnuPG 和 curl。脚本检查 GitHub 的已验证标签状态，使用预设公钥核验标签和软件包的 OpenPGP 签名，并对照签名清单检查 SHA-256 校验和。GitHub 与 SourceForge 的 ZIP 文件及其分离签名须逐字节一致。发布引擎版本时会自动运行此检查，也可在 GitHub Actions 中输入标签重新运行。

## Verify the signing identity

Get the public key for the package version from the canonical repository. Each listed release uses the public key in its row. The signing key changed for 0.3.1 after the previous key became unavailable for new signatures. The original signed tags, artifacts and public keys for 0.1.0 and 0.2.0 continue to verify independently.

| Package version | Public key | Full OpenPGP fingerprint |
| --- | --- | --- |
| 0.1.0 | [Original release key](keys/ontograph-release-signing.asc) | `3850837B8584990755E62763F99F4EF6B52CFB72` |
| 0.2.0 | [Release key for 0.2.0](keys/ontograph-release-signing-v0.2.0.asc) | `142CF69763FA1CFD88BEA0690DA25B010521BC53` |
| 0.3.1 | [Release key for 0.3.1](keys/ontograph-release-signing-v0.3.1.asc) | `5F71FFE4554DBFDD7CFA2409012D01354B146A20` |
| 1.0.0 | [Zion release key](keys/ontograph-release-signing-v1.0.0.asc) | `264F38A456C40270B6B5A0E3EA2A96D1B90E501F` |

OnToGraPh 1.0.0: Zion uses a dedicated signing key. Keep the 0.3.1 public key for historical verification. This rotation does not revoke it.

The commands below use the Zion 1.0.0 filenames. For another listed release, set its version and choose the corresponding public key from the table. Check the full fingerprint in an isolated verification directory before importing the key.

```sh
version=1.0.0
key_file=ontograph-release-signing-v1.0.0.asc
verify_home=$(mktemp -d)
chmod 700 "$verify_home"
gpg --homedir "$verify_home" --batch --with-colons \
  --import-options show-only --dry-run --import "$key_file"
```

Check that the primary `fpr` line matches the published fingerprint and that the file contains only the expected key. Import it only after that comparison.

```sh
gpg --homedir "$verify_home" --batch --import "$key_file"
```

## Verify files downloaded from GitHub or SourceForge

For the mirror archive, download its detached `.asc` signature and check it before unpacking:

```sh
gpg --homedir "$verify_home" --batch --verify \
  "OnToGraPh-engine-v${version}.zip.asc" "OnToGraPh-engine-v${version}.zip"
```

In the directory with the two packages, verify the manifest first, then the package signatures and digests:

```sh
gpg --homedir "$verify_home" --batch --verify SHA256SUMS.asc SHA256SUMS
gpg --homedir "$verify_home" --batch --verify \
  "ontograph-${version}-py3-none-any.whl.asc" "ontograph-${version}-py3-none-any.whl"
gpg --homedir "$verify_home" --batch --verify \
  "ontograph-${version}.tar.gz.asc" "ontograph-${version}.tar.gz"
shasum -a 256 -c SHA256SUMS
```

Stop if any signature or digest check fails. For the source tag, import the same verified key and run `GNUPGHOME="$verify_home" git verify-tag "v$version"` from the cloned repository. Check the release notes for the full source commit and use the [provenance procedure](QUALITY-AND-PACKAGING.md#verify-a-candidate) to verify each package against the canonical GitHub repository and workflow.

Download the matching packages from the [GitHub releases](https://github.com/sev7enITA/OntoGraph/releases) or the [SourceForge Python engine archive](https://sourceforge.net/projects/openontograph/files/python-engine/). Earlier project snapshots have separate release records.
