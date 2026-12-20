<img src="data/icons/192x192.png" width="96" height="96" alt="">

# Belleprose

Belleprose checks spelling and English grammar in editable GNOME text fields. Click an underline to review the original, the proposed change and a brief explanation. You decide which changes to apply.

![A Belleprose suggestion in GNOME Text Editor on Fedora 44](docs/review.png)

## Install on GNOME

Belleprose needs **GNOME Shell 49–51**. Check with `gnome-shell --version`. Choose one installation method. Each uses the same launcher, extension ID and D-Bus service name.

Download the files for your system and `SHA256SUMS` from the [release page](https://github.com/L-K-M/Belleprose/releases). The examples below use 0.1.5. Match the filenames to your release. In the download directory run `sha256sum --check --ignore-missing SHA256SUMS` and confirm an `OK` line for each downloaded file. The packages are unsigned. Checksums detect damage in transit. Use a trusted download source.

### Fedora 44

The RPM includes the GNOME extension and background service.

```sh
sudo dnf install ./belleprose-0.1.5-1.fc44.noarch.rpm
```

### Ubuntu 26.04 and compatible Debian systems

The DEB includes the GNOME extension and background service. APT resolves dependencies, including the required GNOME Shell version. Older releases such as Debian 13 with its default GNOME desktop need a newer Shell before they can run Belleprose.

```sh
sudo apt install ./belleprose_0.1.5-1_all.deb
```

### Flatpak with the GNOME Shell extension

Download **both** the Flatpak matching `flatpak --default-arch` (x86_64 or aarch64) and the matching Shell extension ZIP. The app and background service run in Flatpak. The extension draws suggestions in the host desktop and runs with GNOME Shell's privileges. Review both components before installing.

The Flatpak requests network access for model providers, access to GNOME Shell and the Secret Service over D-Bus, and access to the desktop accessibility bus through the user runtime directory. The accessibility permission allows reading and editing text in other applications. Belleprose applies its own exclusions and field checks. These permissions are broader than those of a typical sandboxed editor.

```sh
flatpak install --user --bundle "./belleprose-0.1.5-$(flatpak --default-arch).flatpak"
gnome-extensions install ./belleprose-0.1.5.shell-extension.zip
```

Flatpak may offer to install the GNOME 50 runtime from Flathub. Sign out and back in so GNOME and D-Bus can discover the new files. Run `gnome-extensions enable belleprose@adartes.ch`. The app uses a separate settings file at `~/.var/app/ch.adartes.Belleprose/config/belleprose/settings.json`. The sandbox can limit which apps appear in **Excluded apps**. You can still enter an exact desktop ID.

### Updates

These downloads do not register an application repository. To update, install the newer file with the same command. For Flatpak also run `gnome-extensions install --force ./belleprose-VERSION.shell-extension.zip` with the new ZIP. Sign out and back in to load new extension code.

DNF can upgrade a manually installed RPM when an enabled repository provides a newer compatible build under the same package name. A GitHub release by itself does not make packages available to DNF, APT or Flatpak updates. The Flatpak runtime updates separately through its own remote.

### Start checking

1. Open **Belleprose** from Activities. Checking starts off.
2. Choose **Check as I type**, review **Excluded apps**, then click **Save**. Belleprose requests activation of the Shell extension. If GNOME has yet to discover the files, sign out and back in. Check `gnome-extensions info belleprose@adartes.ch` if necessary.
3. In GNOME Text Editor, type “I has finished the report.” Pause briefly, then click the underline or press **Super + Alt + P**. Choose **Apply** or **Ignore**. A small count near the window edge replaces the underline when an app omits character positions.

### Spelling in multiple languages

Expand **Spelling dictionaries**, turn on the languages you write in and click **Save**. A word passes if any selected dictionary recognizes it. Turn all dictionaries off to disable spelling. **English grammar** works independently. Upgrading keeps your previous dictionary or your choice to turn spelling off.

English (US) is included as a dependency. For German or Swiss German, install the dictionaries, reopen Belleprose and select them alongside English.

- On Fedora, use `sudo dnf install hunspell-de`.
- On Ubuntu, use `sudo apt install hunspell-de-de hunspell-de-ch`.
- Flatpak uses the GNOME runtime dictionaries for enabled languages. Check `flatpak config --user --get extra-languages`. If unset, use `flatpak config --user --set extra-languages de`. Otherwise add `de` to your existing semicolon-separated list. Run `flatpak update --user` to fetch language data.

### Upgrading from Proofmark

Disable the previous extension with `gnome-extensions disable proofmark@adartes.ch` and close the old settings window. Installing the Belleprose RPM replaces the original Fedora 44 Proofmark 0.1.0-1 package. For a per-user installation, run `scripts/uninstall-user --proofmark` from the new source directory before `scripts/install --user`.

Sign out and back in. Open **Belleprose** to review the existing settings, including the model provider and automatic checks. Click **Save** to use them and enable the new extension if checking is on. The background service ignores the old settings until you save. Your original settings file stays in place. The current provider can reuse its saved key in the same keyring entry without copying it. Default shortcuts are unchanged. Custom shortcuts for the old extension need to be set again.

## Shortcuts

| Keys | Action |
| --- | --- |
| Super + Alt + P | Review the closest suggestion, then cycle through suggestions |
| Super + Alt + Return | Apply the displayed change |
| Super + Alt + I | Ignore the displayed change for this position until focus changes |
| Esc | Close the popup |
| Super + Alt + C | Check with the selected model |
| Super + Alt + R | Rewrite using the selected style |
| Super + Alt + B | Pause or resume checking for the session |

You can also click **Next** to review other suggestions. A model shortcut checks selected text if present, otherwise the sentence at the cursor. Select up to 1,200 characters. If a field has just gained focus, type or move the caret once so the application sends an accessibility event.

## Optional language models

Choose a provider and enter its API key if required. Open **Models** beside **Model ID** to load the list, search by name and select a model. Use the refresh button to reload the list. You can also type an ID or alias manually if your server has no catalog or a model is missing.

Opening **Models** requests the catalog from the selected provider with your entered or saved key. It sends no writing. For external providers, review the destination and enable **Allow sending text** after choosing the model. **Test connection** sends the fixed example “I has a pen.” and can incur a charge. Choose a rewrite style and click **Save**.

| Provider | Setup |
| --- | --- |
| Off | Local spelling and English rules only. No model required. |
| Ollama | Run a server with a locally installed model. The default endpoint is `http://127.0.0.1:11434/api/chat`. |
| llama.cpp | Start llama-server with your chosen model. The default endpoint is `http://127.0.0.1:8080/v1/chat/completions`. |
| OpenAI, Anthropic, Venice, OpenRouter | Enter your API key to use a model. Venice and OpenRouter also allow browsing public catalogs without a key. |
| OpenAI compatible | Enter the full Chat Completions endpoint, including the path. For discovery, Belleprose replaces the final `/chat/completions` with `/models`. Use HTTPS for remote hosts. An API key is optional for servers that accept anonymous requests. |

Local connections use literal loopback addresses. A local server can itself forward requests elsewhere. Check its configuration and choose a locally hosted model if your writing must stay on the device. Belleprose never switches providers on failure. Models must follow JSON instructions. No model weights or API credentials are bundled.

**Check with the model as I type** is a separate opt-in. After an edit and a pause, it can send the current sentence to your provider without another keypress. Short fragments and active selections are skipped. Changing the destination, model or automatic mode clears external consent in the settings form. Your provider's billing and retention terms apply.

## Privacy and limits

- The service subscribes to accessibility events when checking is enabled and the Shell extension is connected. It uses AT-SPI to read up to 1,250 characters on each side of the caret in a focused editable field. The accessibility bus can deliver events from other applications. Belleprose checks app identity, field role and focus before requesting content.
- Exclusions apply to whole apps. Pick an installed app or enter its exact desktop ID or AT-SPI application name. Use the browser's app ID to exclude all sites in that browser. Exclude confidential apps before enabling automatic model requests.
- Password roles, some sensitive labels and common secret patterns are filtered. Unlabelled fields and unrecognised secrets can escape detection. Keep the provider off for sensitive work. Switching focus or pausing invalidates pending results. A request already sent cannot be recalled.
- API keys use the desktop Secret Service, scoped to provider and endpoint. Native packages store settings in `~/.config/belleprose/settings.json`. The app keeps no writing history and does not log prompts or responses. To delete a saved credential use **Remove saved key** before switching providers or uninstalling.
- Local grammar uses English rules and can misread other languages. For spelling, Belleprose compares each dictionary’s top suggestion and shows the closest match. The model handles contextual checks and rewrites.
- Apps must expose usable AT-SPI Text and EditableText interfaces and an identity matching the focused window. Sandboxed apps, custom web editors, remote desktops, some Electron and Qt fields, and rich documents can be inaccessible. Fields with embedded objects or inconsistent offsets are skipped. A wrapped range may show only its first character underlined. Window scaling and scrolling can affect alignment.
- AT-SPI replacement uses two operations. Belleprose checks the current text, inserts the replacement, verifies the intermediate contents and removes the original once. An interrupted or transformed insertion can leave both versions present. Review the result, especially in rich text. Undo grouping and formatting depend on the host editor.

## Build and test

Run the build scripts from the project root. All formats use the version in `data/belleprose.spec` and write to `dist/`.

### RPM and source archive on Fedora

```sh
sudo dnf install rpm-build systemd-rpm-macros glib2-devel desktop-file-utils \
  python3-gobject gobject-introspection python3-enchant hunspell-en-US \
  at-spi2-core libadwaita libsecret
python3 -m unittest discover -s tests
scripts/build-rpm
```

The RPM build creates a source archive and checksums for the two files.

### DEB on Ubuntu 26.04

```sh
sudo apt install dpkg libglib2.0-bin desktop-file-utils python3-gi gir1.2-adw-1 gir1.2-atspi-2.0
scripts/build-deb
```

Both native builds run the test suite and validate the desktop entry.

### Flatpak and extension ZIP

Install Flatpak, flatpak-builder, AppStream composition tools, `zip` and `glib-compile-schemas`. The following commands add Flathub for your user and install the GNOME runtime and SDK.

```sh
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user flathub org.gnome.Platform//50 org.gnome.Sdk//50
scripts/build-flatpak
```

The script builds for the host architecture. The manifest pins PyEnchant by SHA-256. The app uses D-Bus activation through the exported Flatpak launcher.

### Per-user native install

For an unpackaged per-user installation with the native runtime dependencies installed, run `scripts/install --user`. The launcher lives in `~/.local/bin`. To update a user installation, rerun that script and sign out and back in. Avoid mixing installation methods.

For native installations, the Python service is D-Bus activated through `belleprose.service`. GNOME Shell handles the keyboard shortcuts and draws overlays. Only the current Shell bus owner may issue commands, and suggestions are sent directly to that owner. Network and dictionary work run outside the Shell process. You can inspect the service with `systemctl --user status belleprose.service`.

### Releases

Update the version and changelog in `data/belleprose.spec`, the release entry in `data/ch.adartes.Belleprose.metainfo.xml` and the filenames above. Run **Linux packages** manually in GitHub Actions to test builds without publishing. Publishing a release with a matching tag such as `v0.1.5` builds and tests the RPM, DEB and both Flatpaks. Once all jobs succeed, the workflow attaches those files, the extension ZIP, the source archive and one `SHA256SUMS` covering all six downloads.

### Verification

The Fedora 44 headless Wayland session exercised GNOME Text Editor, a GTK 4 entry, and Firefox text inputs and text areas. Checks included keyboard and pointer acceptance, selected-text rewriting, password and app exclusions, the keyring, and a delayed Firefox accessibility cache. A local HTTP test server provided synthetic model responses. Hosted provider tests used simulated transports. Other GNOME versions, fractional scaling, physical multi-monitor setups and live hosted model accounts remain unverified.

### Remove

Turn off checking and save, then run `gnome-extensions disable belleprose@adartes.ch`. For the RPM use `sudo dnf remove belleprose`. For the DEB use `sudo apt remove belleprose`. For Flatpak, run `gnome-extensions uninstall belleprose@adartes.ch` and `flatpak uninstall --user ch.adartes.Belleprose`. For a per-user native installation run `scripts/uninstall-user`. Personal settings and remaining keyring entries are preserved.
