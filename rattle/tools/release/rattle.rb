# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# A DRAFT Homebrew formula for the native rattle release (not published; no tap). To use it, fill in @TAG@ and @VERSION@ (the
# sha256 values below are REL2's release candidate, tools/arm64-port/REL2/README.md; the binary's is the same for any commit with the same
# compiler and library sources, the bundle's names the commit, so replace them from the release's SHA256SUMS if you rebuild), put it in a tap
# (brew tap-new USER/rattle; cp rattle.rb "$(brew --repository USER/rattle)/Formula/"), then
# `brew install USER/rattle/rattle`. It installs a prebuilt binary: Homebrew builds nothing.
class Rattle < Formula
  desc "Rust-like language whose contracts are proved in AnTT (native arm64 macOS build)"
  homepage "https://github.com/punnerud/rattle"
  url "https://github.com/punnerud/rattle/releases/download/@TAG@/rattle-aarch64-macos"
  version "@VERSION@"
  sha256 "5b3a72f703b4e45b33d2905344ba993d4a5e89c6a2ac9516c8640ddf89dd7e9d"
  license "Apache-2.0"

  # One build for every Apple silicon Mac (M1 ISA only); the C runtime needs macOS 13.
  depends_on arch: :arm64
  depends_on macos: :ventura

  # core..std built by the same rattle: tools/rattle-mac/build.sh finds it in HOMEBREW_PREFIX/share/rattle.
  resource "lib" do
    url "https://github.com/punnerud/rattle/releases/download/@TAG@/rattle-lib-aarch64-macos.tar.gz"
    sha256 "fbc3a3f487f198a037cdddf96e10521a44bf93d8c182abd9ff9146d7f17a68f9"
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
