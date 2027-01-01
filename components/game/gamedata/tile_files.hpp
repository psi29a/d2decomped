// SPDX-License-Identifier: GPL-3.0-or-later
// The DT1s the levels up now draw from, each file decoded once: an act's areas name mostly the same ones.
#pragma once

#include <dt1.hpp>
#include <mpq.hpp>

#include <map>
#include <memory>
#include <mutex>
#include <string>

namespace d2d::game {

class TileFiles {
public:
    explicit TileFiles(d2d::dt1::Pixels pixels) : pixels_(pixels) {}

    // Null: not in the archives. Throws when it doesn't parse. Freed with the last level that holds it.
    [[nodiscard]] std::shared_ptr<const d2d::dt1::Archive> get(const d2d::mpq::Stack& mpqs, const std::string& path);

private:
    d2d::dt1::Pixels pixels_;
    std::mutex mutex_;
    std::map<std::string, std::weak_ptr<const d2d::dt1::Archive>> files_;   // by lower-case path
};

}  // namespace d2d::game
