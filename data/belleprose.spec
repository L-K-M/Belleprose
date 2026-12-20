Name: belleprose
Version: 0.1.5
Release: 1%{?dist}
Summary: Review spelling, grammar and rewrites in GNOME text fields
License: Unlicense
URL: https://github.com/L-K-M/Belleprose
Source0: %{name}-%{version}.tar.gz
BuildArch: noarch
Obsoletes: proofmark = 0.1.0-1.fc44
BuildRequires: glib2-devel
BuildRequires: desktop-file-utils
BuildRequires: systemd-rpm-macros
BuildRequires: python3
BuildRequires: python3-gobject
BuildRequires: gobject-introspection
BuildRequires: at-spi2-core
BuildRequires: libadwaita >= 1.5
Requires: python3 >= 3.11
Requires: python3-gobject
Requires: gobject-introspection
Requires: python3-enchant
Requires: hunspell-en-US
Requires: at-spi2-core
Requires: libsecret
Requires: libadwaita >= 1.5
Requires: gnome-shell >= 49
Requires: gnome-shell < 52
%description
Belleprose checks prose locally, with an optional language model for
contextual review and rewriting. Enable checking from the settings window.

%prep
%autosetup
%build

%install
DESTDIR=%{buildroot} bash scripts/install --package

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/ch.adartes.Belleprose.desktop
for size in 16 24 32 48 64 96 128 192 256 512; do
    test -s "%{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/ch.adartes.Belleprose.png" || exit 1
done
# Desktop tests skip when the AT-SPI bindings cannot load on other platforms.
python3 -c 'import belleprose.service, belleprose.preferences'
python3 -m unittest discover -s tests

%post
%systemd_user_post belleprose.service

%preun
%systemd_user_preun belleprose.service

%postun
%systemd_user_postun_with_restart belleprose.service

%files
%license LICENSE
%doc README.md docs
%{_bindir}/belleprose
%{_datadir}/belleprose/
%{_datadir}/gnome-shell/extensions/belleprose@adartes.ch/
%{_datadir}/applications/ch.adartes.Belleprose.desktop
%{_datadir}/metainfo/ch.adartes.Belleprose.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/ch.adartes.Belleprose.png
%{_datadir}/dbus-1/services/ch.adartes.Belleprose.Service.service
%{_userunitdir}/belleprose.service

%changelog
* Sun Dec 20 2026 Belleprose developers - 0.1.5-1
- Add Debian and Flatpak builds alongside the Fedora RPM.

* Sun Dec 20 2026 Belleprose developers - 0.1.4-1
- Check spelling with several dictionaries and browse provider models.

* Sun Dec 20 2026 Belleprose developers - 0.1.3-1
- Include the Unlicense in the first GitHub release.

* Sat Dec 19 2026 Belleprose developers - 0.1.2-1
- Install the Belle Époque quill icon in ten desktop sizes.

* Sat Dec 19 2026 Belleprose developers - 0.1.1-1
- Rename the app and offer to import Proofmark preferences.

* Sat Dec 19 2026 Proofmark developers - 0.1.0-1
- Initial Fedora build.
