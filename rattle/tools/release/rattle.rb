# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# A DRAFT Homebrew formula for the native rattle release (not published; no tap). Filled in for release rattle-native-aarch64-macos-2026-12-20 (the
# sha256 values below are that release's SHA256SUMS; the binary's is the same for any commit with the same
# compiler and library sources, the bundle's names the commit, so replace them from the release's SHA256SUMS if you rebuild), put it in a tap
# (brew tap-new USER/rattle; cp rattle.rb "$(brew --repository USER/rattle)/Formula/"), then
# `brew install USER/rattle/rattle`. It installs a prebuilt binary: Homebrew builds nothing.
class Rattle < Formula
  desc "Rust-like language whose contracts are proved in AnTT (native arm64 macOS build)"
  homepage "https://github.com/punnerud/rattle-macos"
  url "https://github.com/punnerud/rattle-macos/releases/download/rattle-native-aarch64-macos-2026-12-20/rattle-aarch64-macos"
  version "2026.12.20"
  sha256 "5b3a72f703b4e45b33d2905344ba993d4a5e89c6a2ac9516c8640ddf89dd7e9d"
  license "Apache-2.0"

  # One build for every Apple silicon Mac (M1 ISA only); the C runtime needs macOS 13.
  depends_on arch: :arm64
  depends_on macos: :ventura

  # core..std built by the same rattle: tools/rattle-mac/build.sh finds it in HOMEBREW_PREFIX/share/rattle.
  resource "lib" do
    url "https://github.com/punnerud/rattle-macos/releases/download/rattle-native-aarch64-macos-2026-12-20/rattle-lib-aarch64-macos.tar.gz"
    sha256 "c92329511aea83e013bb29372e4641d89cae61e0d5071bd600dfa579e739a7e3"
  end

  def install
    bin.install "rattle-aarch64-macos" => "rattle"
    # Homebrew unpacks the tarball and enters its one top folder, rattle-lib-aarch64-macos/.
    resource("lib").stage { (share/"rattle/rattle-lib-aarch64-macos").install Dir["*"] }
  end

  def caveats
    <<~EOS
      Programs are built with tools/rattle-mac/build.sh from a checkout of the source at the release's commit
      (it needs library/ and the runtime's C half). Its build cache grows to several GB; on a small internal
      disk, set RATTLE_STORE to a folder on a larger one.
    EOS
  end

  test do
    assert_match "usage: rattle STEP --crate-name NAME", shell_output("#{bin}/rattle --help")
    assert_path_exists share/"rattle/rattle-lib-aarch64-macos/MANIFEST.json"
  end
end
