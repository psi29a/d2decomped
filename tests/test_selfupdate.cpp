// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: selfupdate
// The launcher's own update without the network: the release asset CPack names for this build (an https
// one), GitHub's sha256 digest, a package's root folder, and the swap into the install folder: the old
// entries set aside, what the package lacks left alone, and a failed swap put back as it was.

#include <selfupdate.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <random>
#include <string>
#include <system_error>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::selfupdate;

namespace {

void write(const fs::path& path, const std::string& text) {
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary) << text;
}

std::string read(const fs::path& path) {
    std::ifstream file(path, std::ios::binary);
    return { std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>() };
}

}  // namespace

int main() try {
    const std::vector<Asset> assets{
        Asset{ .name = "d2d-0.13.0-x86_64.AppImage", .url = "https://github.com/a" },
        Asset{ .name = "d2d-0.13.0-Linux-x86_64.tar.gz", .url = "https://github.com/b", .digest = "sha256:" + std::string(64, 'A') },
        Asset{ .name = "d2d-0.13.0-Windows-AMD64.zip", .url = "http://github.com/c" },
        Asset{ .name = "d2d-0.13.0-Windows-ARM64.zip", .url = "https://github.com/d" },
        Asset{ .name = "d2d-0.13.0-Darwin-arm64.dmg", .url = "https://github.com/e" },
    };
    assert(pick_asset(assets, "Linux", "x86_64")->url == "https://github.com/b");
    assert(!pick_asset(assets, "Windows", "AMD64"));                         // http only: refused
    assert(pick_asset(assets, "Windows", "ARM64")->url == "https://github.com/d");
    assert(pick_asset(assets, "Darwin", "arm64")->url == "https://github.com/e");
    assert(!pick_asset(assets, "Darwin", "x86_64"));

    assert(sha256_hex(assets[1].digest) == std::string(64, 'a'));
    assert(!sha256_hex(""));
    assert(!sha256_hex("sha1:" + std::string(40, '0')));
    assert(!sha256_hex("sha256:" + std::string(63, '0')));
    assert(!sha256_hex("sha256:" + std::string(63, '0') + "g"));

    const fs::path base = fs::temp_directory_path() / ("d2d-test-selfupdate-" + std::to_string(std::random_device{}()));
    fs::remove_all(base);
    const fs::path install = base / "install", unpacked = base / "unpacked", old = base / "old";
    write(install / "d2d-launcher", "old launcher");
    write(install / "lib" / "libold.so", "old lib");
    write(install / "notes.txt", "the user's own");
    write(unpacked / "d2d-0.13.0-Linux-x86_64" / "d2d-launcher", "new launcher");
    write(unpacked / "d2d-0.13.0-Linux-x86_64" / "lib" / "libnew.so", "new lib");
    write(unpacked / "d2d-0.13.0-Linux-x86_64" / "d2d", "new game");
    const fs::path root = package_root(unpacked);
    assert(root == unpacked / "d2d-0.13.0-Linux-x86_64");
    assert(package_root(root) == root);                                       // three entries: the folder itself

    assert(swap_in(install, root, old).empty());
    assert(read(install / "d2d-launcher") == "new launcher" && read(install / "d2d") == "new game");
    assert(fs::exists(install / "lib" / "libnew.so") && !fs::exists(install / "lib" / "libold.so"));
    assert(read(install / "notes.txt") == "the user's own");
    assert(read(old / "d2d-launcher") == "old launcher" && fs::exists(old / "lib" / "libold.so"));
    assert(fs::is_empty(root));

    // A second swap that can't set its second entry aside (a full folder in its way): the first, done, goes back too.
    write(root / "d2d", "newer game");
    write(root / "d2d-launcher", "newer launcher");
    fs::remove(old / "d2d-launcher");
    write(old / "d2d-launcher" / "blocker", "x");
    const std::string why = swap_in(install, root, old);
    assert(!why.empty());
    assert(read(install / "d2d") == "new game" && read(install / "d2d-launcher") == "new launcher");
    assert(read(root / "d2d") == "newer game" && read(root / "d2d-launcher") == "newer launcher");
    std::printf("a failed swap: %s\n", why.c_str());

    std::error_code ignored;
    fs::remove_all(base, ignored);
    std::puts("OK: the release asset, its sha256, the package root, and a swap that sets aside or puts back");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_selfupdate: %s\n", error.what());
    return 1;
}
