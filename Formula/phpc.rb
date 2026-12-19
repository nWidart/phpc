class Phpc < Formula
  desc "Compile selected PHP functions and package PHP applications"
  homepage "https://github.com/nWidart/phpc"
  version "0.1.0"
  license "MIT"

  on_macos do
    depends_on arch: :arm
    url "https://github.com/nWidart/phpc/releases/download/v#{version}/phpc-sdk-v#{version}-aarch64-apple-darwin.tar.gz"
    sha256 "6454d720773c91c85e45036da436738fdc1cd0a84d2f4081dcff7f2fdcc1e958"
  end
  on_linux do
    if Hardware::CPU.arm?
      url "https://github.com/nWidart/phpc/releases/download/v#{version}/phpc-sdk-v#{version}-aarch64-unknown-linux-gnu.tar.gz"
      sha256 "39a8051bde47b1538a58ad2d2351a3293e914e6acfbba059a6cfad32ef11b6ff"
    else
      url "https://github.com/nWidart/phpc/releases/download/v#{version}/phpc-sdk-v#{version}-x86_64-unknown-linux-gnu.tar.gz"
      sha256 "7f72c4652225376e4acc1b40df5cd7ae246181da35dec137f224b9d979bbfae3"
    end
  end

  def install
    libexec.install Dir["*"]
    bin.install_symlink libexec/"bin/phpc"
  end

  test do
    assert_equal "phpc #{version}", shell_output("#{bin}/phpc --version").strip
    assert_match "OK  phpc compile", shell_output("#{bin}/phpc doctor")
  end
end
