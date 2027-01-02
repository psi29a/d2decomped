// SPDX-License-Identifier: GPL-3.0-or-later
#include "cues.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::game {

void Cues::release_on(std::uint64_t unit, std::vector<int> groups) {
    if (unit == 0 || groups.empty()) return;
    for (auto& cue : due)
        if (cue.unit == unit && cue.sound > 0 && std::size_t(cue.sound) < game_data->sounds.size()
            && std::ranges::contains(groups, game_data->sounds[std::size_t(cue.sound)].group_base))
            cue.sound = 0;
    releases.push_back({ unit, std::move(groups) });
}

void Cues::take_releases(Cues& from) {
    for (auto& release : from.releases) release_on(release.unit, std::move(release.groups));
    from.releases.clear();
    const auto blank = [](const Cue& cue) { return cue.sound <= 0; };
    std::erase_if(from.due, blank);
    std::erase_if(due, blank);
}

bool Cues::repeat_line(const Cue& cue, std::uint32_t now_ms) {
    if (cue.hush != kClassLine) return false;
    if (cue.sound == last_line && now_ms - last_line_ms < 75 * 40) return true;
    last_line = cue.sound;
    last_line_ms = now_ms;
    return false;
}

void Cues::cue(int sound, std::uint32_t when_ms, float x, float y, int owner) { if (sound > 0) due.push_back({ when_ms, sound, x, y, owner, 0 }); }

void Cues::cue_on(std::uint64_t unit, int sound, std::uint32_t when_ms, float x, float y, int owner, std::uint8_t hush) {
    if (sound > 0) due.push_back({ when_ms, sound, x, y, owner, unit, hush });
}

void Cues::cue_on(std::uint64_t unit, std::string_view name, std::uint32_t when_ms, float x, float y, std::uint8_t hush) {
    if (const auto found = game_data->sound_index.find(std::string(name)); found != game_data->sound_index.end()) cue_on(unit, found->second, when_ms, x, y, 0, hush);
}

}  // namespace d2d::game
