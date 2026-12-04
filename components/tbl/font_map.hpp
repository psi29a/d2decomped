// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <bitset>
#include <cstddef>
#include <optional>
#include <span>

namespace d2d::tbl {

class FontMap {
public:
    [[nodiscard]] static std::optional<FontMap> read(std::span<const std::byte> bytes);
    [[nodiscard]] std::size_t count(std::span<const std::byte> text) const;

private:
    std::bitset<256> lead_bytes_;
};

}  // namespace d2d::tbl
