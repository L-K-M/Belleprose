Name: proofmark
Version: 0.1.0
Release: 1%{?dist}
Summary: Review spelling, grammar and rewrites in GNOME text fields
License: LicenseRef-Proprietary
Source0: %{name}-%{version}.tar.gz
BuildArch: noarch
BuildRequires: glib2-devel
BuildRequires: desktop-file-utils
BuildRequires: systemd-rpm-macros
BuildRequires: python3
BuildRequires: python3-gobject
BuildRequires: at-spi2-core
Requires: python3 >= 3.11
Requires: python3-gobject
Requires: python3-enchant
Requires: hunspell-en-US
Requires: at-spi2-core
Requires: libsecret
Requires: libadwaita >= 1.5
Requires: gnome-shell >= 49
Requires: gnome-shell < 52
%description
Proofmark checks prose locally, with an optional language model for
contextual review and rewriting. Enable checking from the settings window.

%prep
%autosetup
%build

%install
DESTDIR=%{buildroot} bash scripts/install --package

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/ch.adartes.Proofmark.desktop
python3 -m unittest discover -s tests

%post
%systemd_user_post proofmark.service

%preun
%systemd_user_preun proofmark.service

%postun
%systemd_user_postun_with_restart proofmark.service

%files
%doc README.md docs
%{_bindir}/proofmark
%{_datadir}/proofmark/
%{_datadir}/gnome-shell/extensions/proofmark@adartes.ch/
%{_datadir}/applications/ch.adartes.Proofmark.desktop
%{_datadir}/icons/hicolor/scalable/apps/ch.adartes.Proofmark.svg
%{_datadir}/dbus-1/services/ch.adartes.Proofmark.Service.service
%{_userunitdir}/proofmark.service

%changelog
* Sat Dec 19 2026 Proofmark developers - 0.1.0-1
- Initial Fedora build.
