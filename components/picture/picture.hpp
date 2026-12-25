// SPDX-License-Identifier: GPL-3.0-or-later
// A decoded picture's own number, given as its pixels are made (a copy's is the same): what a
// renderer that keeps pictures on the GPU knows one by. Its address won't do: a freed level's
// memory holds the next one's pictures.
#pragma once

#include <atomic>
#include <cstdint>

namespace d2d::picture {

[[nodiscard]] inline std::uint64_t next_number() noexcept {
    static std::atomic<std::uint64_t> last{ 0 };
    return last.fetch_add(1, std::memory_order_relaxed) + 1;
}

struct Id {
    std::uint64_t number = next_number();
};

}  // namespace d2d::picture
