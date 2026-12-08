# Everything the installers are built from, pinned by version and checksum. Sourced by the packaging scripts.
# To update one: change its URL and hash together (each project publishes its checksums next to its files).
VERSION="0.1.0"
GODOT_VERSION="4.7.2"

# Python: Astral's python-build-standalone (relocatable CPython)
PY_LINUX_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.12.16+20261201-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
PY_LINUX_SHA256="9c494efad4224aa6f6ed2e0083ff26abd2a743c6698451fd99758974b453a617"
PY_WIN_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.12.16+20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
PY_WIN_SHA256="952f83b16f7e8023bac5e1c48dba9e4c1b9a14d63341eb5433c05869093acb97"

# FFmpeg: BtbN's LGPL builds (NVENC through nv-codec-headers; no x264/x265 or other GPL parts).
# BtbN prunes old auto-builds: if this one is gone, pick a newer n9.1 "lgpl" pair and update both hashes.
FF_LINUX_URL="https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-12-07-13-42/ffmpeg-n9.1-12-g79619c55e3-linux64-lgpl-9.1.tar.xz"
FF_LINUX_SHA256="6e1ebd49cea23f3eea0ee72ea39b5f03607857f9ae7aa555baae7a95dbb49f2b"
FF_WIN_URL="https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-12-07-13-42/ffmpeg-n9.1-12-g79619c55e3-win64-lgpl-9.1.zip"
FF_WIN_SHA256="4804a168093f1b10f9cd63317a2be51a4ea93cf38bea17b6ce5df3e2901b4522"

# Godot: the editor (for exporting) and its export templates
GODOT_URL="https://github.com/godotengine/godot-builds/releases/download/4.7.2-stable/Godot_v4.7.2-stable_linux.x86_64.zip"
GODOT_SHA512="9aa00f7a605200940bce3027a567b782f49bd8e940dd06ae9e987bd65aee1b1467edd56ed84fcdcbdd44354bf613bdbb4e5d2913e925850368e150c59ed54c65"
TEMPLATES_URL="https://github.com/godotengine/godot-builds/releases/download/4.7.2-stable/Godot_v4.7.2-stable_export_templates.tpz"
TEMPLATES_SHA512="ca4d71c4d7b81dfc15d1a98baa07534aa95b03fdda78a0075b06672e1648d2e5f40980c9adc28d23e1b92e732ee7bf3461997aa804af74ec2fcd7a93ccb84079"

# AppImage packer
APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
APPIMAGETOOL_SHA256="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
# the small program at the start of every AppImage (appimagetool would otherwise fetch the latest one)
APPIMAGE_RUNTIME_URL="https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
APPIMAGE_RUNTIME_SHA256="2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"

# Inno Setup (Windows installer compiler): used by CI on Windows, and by packaging/windows/iscc.sh under Wine
INNO_URL="https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe"
INNO_SHA256="a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c"
