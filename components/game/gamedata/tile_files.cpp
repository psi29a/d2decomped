// SPDX-License-Identifier: GPL-3.0-or-later
#include "tile_files.hpp"

#include <dt1.hpp>
#include <mpq.hpp>

#include <algorithm>
#include <cstddef>
#include <memory>
#include <mutex>
#include <span>
#include <string>

namespace d2d::game {

namespace {

std::string lower_case(std::string path) {
    std::ranges::transform(path, path.begin(), [](char letter) { return letter >= 'A' && letter <= 'Z' ? char(letter - 'A' + 'a') : letter; });
    return path;
}

}  // namespace

std::shared_ptr<const d2d::dt1::Archive> TileFiles::get(const d2d::mpq::Stack& mpqs, const std::string& path) {
    const std::scoped_lock held(mutex_);
    auto& file = files_[lower_case(path)];
    if (auto kept = file.lock()) return kept;
    const auto bytes = mpqs.try_read(path);
    return bytes ? keep(file, *bytes) : nullptr;
}

std::shared_ptr<const d2d::dt1::Archive> TileFiles::parse(const std::string& path, std::span<const std::byte> bytes) {
    const std::scoped_lock held(mutex_);
    auto& file = files_[lower_case(path)];
    if (auto kept = file.lock()) return kept;
    return keep(file, bytes);
}

std::shared_ptr<const d2d::dt1::Archive> TileFiles::keep(std::weak_ptr<const d2d::dt1::Archive>& file, std::span<const std::byte> bytes) const {
    // Not make_shared: the weak_ptr would keep the archive's memory.
    std::shared_ptr<const d2d::dt1::Archive> archive(new d2d::dt1::Archive(bytes, pixels_));
    file = archive;
    return archive;
}

}  // namespace d2d::game
