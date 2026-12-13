// SPDX-License-Identifier: GPL-3.0-or-later
// The launcher's own update, the parts that need no network or Qt: which
// release asset is this build's package, its SHA-256 from GitHub's digest,
// and swapping an unpacked package into the install folder.
// docs/design/self-update.md.
#pragma once

#include <cstdint>
#include <filesystem>
#include <optional>
#include <span>
#include <string>
#include <string_view>

namespace d2d::selfupdate {

namespace fs = std::filesystem;

// One asset of a GitHub release (the Releases API's assets[]).
struct Asset {
    std::string name, url, digest;   // digest: "sha256:<64 hex>", empty when GitHub gave none
    std::int64_t size = 0;
};

// The package CPack names d2d-<version>-<system>-<processor>.<zip | tar.gz | dmg> for this build's
// `system` and `processor` (CMAKE_SYSTEM_NAME, CMAKE_SYSTEM_PROCESSOR), with an https URL; none: nullopt.
[[nodiscard]] std::optional<Asset> pick_asset(std::span<const Asset> assets, std::string_view system, std::string_view processor);

// The 64 lowercase hex digits of a "sha256:..." digest; none for anything else.
[[nodiscard]] std::optional<std::string> sha256_hex(std::string_view digest);

// Where an unpacked package's files are: its one top-level folder when that is all it holds
// (CPack's d2d-<version>-<system>-<processor>/), else the folder itself.
[[nodiscard]] fs::path package_root(const fs::path& unpacked);

// Moves every entry of `from` into `into`, an entry already there first moved to `old` (made if
// missing). Any failure puts back what was moved and returns why; success returns empty.
[[nodiscard]] std::string swap_in(const fs::path& into, const fs::path& from, const fs::path& old);

}  // namespace d2d::selfupdate
