// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of selfupdate.hpp's functions; their notes are in the header.
#include "selfupdate.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <filesystem>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <system_error>
#include <vector>

namespace d2d::selfupdate {

std::optional<Asset> pick_asset(std::span<const Asset> assets, std::string_view system, std::string_view processor) {
    static constexpr std::array<std::string_view, 3> kExtensions{ ".zip", ".tar.gz", ".dmg" };
    const std::string tail = "-" + std::string(system) + "-" + std::string(processor);
    for (const auto& asset : assets) {
        if (!asset.name.starts_with("d2d-") || !asset.url.starts_with("https://")) continue;
        for (const std::string_view extension : kExtensions)
            if (asset.name.ends_with(tail + std::string(extension))) return asset;
    }
    return std::nullopt;
}

std::optional<std::string> sha256_hex(std::string_view digest) {
    constexpr std::string_view kPrefix = "sha256:";
    if (!digest.starts_with(kPrefix) || digest.size() != kPrefix.size() + 64) return std::nullopt;
    std::string hex(digest.substr(kPrefix.size()));
    for (char& digit : hex) {
        digit = char(std::tolower(static_cast<unsigned char>(digit)));
        if (!std::isxdigit(static_cast<unsigned char>(digit))) return std::nullopt;
    }
    return hex;
}

fs::path package_root(const fs::path& unpacked) {
    std::error_code error;
    std::vector<fs::path> entries;
    for (fs::directory_iterator walk(unpacked, error), end; !error && walk != end; walk.increment(error)) entries.push_back(walk->path());
    if (entries.size() == 1 && fs::is_directory(entries.front(), error) && entries.front().filename().string().starts_with("d2d-")) return entries.front();
    return unpacked;
}

std::string swap_in(const fs::path& into, const fs::path& from, const fs::path& old) {
    std::error_code error;
    fs::create_directories(old, error);
    if (error) return "can't make " + old.string() + ": " + error.message();
    std::vector<fs::path> names;
    for (fs::directory_iterator walk(from, error), end; !error && walk != end; walk.increment(error)) names.push_back(walk->path().filename());
    if (error) return "can't read " + from.string() + ": " + error.message();
    std::ranges::sort(names);
    // Each step done, in order, so a failure can undo them backwards: an entry set aside, then the new one moved in.
    struct Step { fs::path name; bool set_aside = false, moved_in = false; };
    std::vector<Step> done;
    const auto undo = [&] {
        for (auto step = done.rbegin(); step != done.rend(); ++step) {
            std::error_code ignored;
            if (step->moved_in) fs::rename(into / step->name, from / step->name, ignored);
            if (step->set_aside) fs::rename(old / step->name, into / step->name, ignored);
        }
    };
    for (const auto& name : names) {
        auto& step = done.emplace_back();
        step.name = name;
        if (fs::exists(fs::symlink_status(into / name, error))) {
            fs::rename(into / name, old / name, error);
            if (error) { const std::string why = "can't move " + (into / name).string() + " aside: " + error.message(); undo(); return why; }
            step.set_aside = true;
        }
        fs::rename(from / name, into / name, error);
        if (error) { const std::string why = "can't move " + (from / name).string() + " in: " + error.message(); undo(); return why; }
        step.moved_in = true;
    }
    return {};
}

}  // namespace d2d::selfupdate
