// SPDX-License-Identifier: GPL-3.0-or-later
// Unpacked sounds kept for the next time they play, the longest unplayed dropped first.
#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <unordered_map>
#include <utility>

namespace d2d::client {

template <class Sound>
class SoundCache {
public:
    explicit SoundCache(std::size_t most_bytes) : most_bytes_(most_bytes) {}

    [[nodiscard]] std::shared_ptr<const Sound> find(int index) {
        const auto found = kept_.find(index);
        if (found == kept_.end()) return nullptr;
        found->second.played = ++plays_;
        return found->second.sound;
    }
    // A sound over an eighth of the cache (long speech) isn't kept: it would push out dozens.
    void keep(int index, std::shared_ptr<const Sound> sound, std::size_t bytes) {
        if (bytes > most_bytes_ / 8 || kept_.contains(index)) return;
        while (bytes_ + bytes > most_bytes_) {
            const auto oldest = std::ranges::min_element(kept_, {}, [](const auto& entry) { return entry.second.played; });
            bytes_ -= oldest->second.bytes;
            kept_.erase(oldest);
        }
        bytes_ += bytes;
        kept_.emplace(index, Kept{ std::move(sound), bytes, ++plays_ });
    }

private:
    struct Kept {
        std::shared_ptr<const Sound> sound;
        std::size_t bytes;
        std::uint64_t played;
    };
    std::size_t most_bytes_, bytes_ = 0;
    std::uint64_t plays_ = 0;
    std::unordered_map<int, Kept> kept_;
};

}  // namespace d2d::client
