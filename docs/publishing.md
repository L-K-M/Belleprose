# Publishing Belleprose

The installer and all update data live in [L-K-M/Belleprose](https://github.com/L-K-M/Belleprose). Versioned files are GitHub release assets. The independent [linux branch](https://github.com/L-K-M/Belleprose/tree/linux) contains the APT, RPM and Flatpak repositories. Keep that branch available. Installed clients read it through raw.githubusercontent.com.

## Release a version

Use a clean checkout of main with [lkm-release](https://github.com/L-K-M/release-tool) installed. Run `scripts/release.sh --check`, then `scripts/release.sh X.Y.Z --push` with a higher version. The tool synchronises Python, the spec, AppStream and the README, then commits and pushes an annotated tag. An existing matching version can be tagged with `scripts/release.sh --push`. To test the builds and signing before creating a tag, run **Linux packages** manually on main. This does not publish anything.

The tag workflow tests both native packages and both Flatpak architectures. It stages a draft release, checks the downloaded assets, advances the linux branch in one fast-forward and publishes the draft. Publishing a stable release by hand for a matching main commit also triggers the workflow. Use one trigger per version. Older package files, hashed indexes and Flatpak objects stay available for clients using cached metadata. GitHub caches individual paths, so clients might need to refresh again after a few minutes.

On failure inspect the Actions log, the draft and the linux branch version. Before a branch update, a failed job can be rerun. If the branch advanced and only draft publication failed, verify the assets and publish the existing draft. Correct a broken public release by shipping a higher version. Never rewrite the linux branch or reuse a published tag.

## Signing keys

The public certificate is in `data/updates/signing-key.asc`. The release job imports only the signing subkey from the GitHub Actions secret `LINUX_SIGNING_SUBKEY` into an ephemeral GnuPG home. Only trusted maintainers should have write access to the repository. Keep the primary key and revocation certificate backed up privately. Check expiration with `gpg --show-keys --with-subkey-fingerprint data/updates/signing-key.asc`.

Before expiry, arrange a transition while the old key is valid. Distribute the new public certificate through an update trusted by existing installations, including a separate Flatpak remote key update. Review the pinned-key check in `scripts/sign-repository` when planning the change. Replacing a GitHub secret by itself would strand installed clients.

## Check the first download

Obtain the expected primary fingerprint through a trusted channel. In a new directory download the installer, `signing-key.asc`, `SHA256SUMS` and `SHA256SUMS.asc` from the same release. Check the fingerprint before continuing.

```sh
gpg --show-keys --fingerprint signing-key.asc
gpg --dearmor < signing-key.asc > public.gpg
gpgv --keyring ./public.gpg SHA256SUMS.asc SHA256SUMS
sha256sum --check --ignore-missing SHA256SUMS
```

Require a valid signature and an OK line for each file you install. The detached signature covers the list of downloads, including the DEB, Flatpak reference and host extension. DNF checks the signed RPM and metadata. APT uses its own scoped key to check InRelease. Flatpak checks the repository summary and commits.
