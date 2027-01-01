// SPDX-License-Identifier: GPL-3.0-or-later
#include "tile_files.hpp"

#include <dt1.hpp>
#include <mpq.hpp>

#include <algorithm>
#include <memory>
#include <mutex>
#include <string>
#include <utility>

namespace d2d::game {

std::shared_ptr<const d2d::dt1::Archive> TileFiles::get(const d2d::mpq::Stack& mpqs, const std::string& path) {
    std::string key = path;
    std::ranges::transform(key, key.begin(), [](char letter) { return letter >= 'A' && letter <= 'Z' ? char(letter - 'A' + 'a') : letter; });
    const std::scoped_lock held(mutex_);
    auto& file = files_[std::move(key)];
    if (auto kept = file.lock()) return kept;
    const auto bytes = mpqs.try_read(path);
    if (!bytes) return nullptr;
    // Not make_shared: the weak_ptr would keep the archive's memory.
    std::shared_ptr<const d2d::dt1::Archive> archive(new d2d::dt1::Archive(*bytes, pixels_));
    file = archive;
    return archive;
}

}  // namespace d2d::game
