// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/settings.hpp"

#include "input/touch/flick.hpp"
#include "input/touch/layout.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <istream>
#include <locale>
#include <sstream>
#include <string>
#include <string_view>

namespace d2d::client::touch {
namespace {
constexpr float kFarthest = 2000.f;
constexpr int kMost = 1000;

bool read_offset(std::istream& line, LayoutState::Offset& offset) {
    LayoutState::Offset read;
    if (!(line >> read.x >> read.y) || !std::isfinite(read.x) || !std::isfinite(read.y)) return false;
    offset = { std::clamp(read.x, -kFarthest, kFarthest), std::clamp(read.y, -kFarthest, kFarthest) };
    return true;
}

/** A button's number in the file: as before there were kExtraSkills, which come after all the others. */
std::size_t filed(std::size_t button) {
    constexpr std::size_t kBefore = kButtonCount - kExtraSkills;
    return button < kArcSkills ? button : button < kSkillButtons ? kBefore + button - kArcSkills : button - kExtraSkills;
}
bool read_button(std::istream& line, std::size_t& button) {
    std::size_t number = 0;
    if (!(line >> number)) return false;
    for (button = 0; button < kButtonCount; ++button) if (filed(button) == number) return true;
    return false;
}

void read_count(std::istream& line, int& count) {
    if (int read = 0; line >> read) count = std::clamp(read, 0, kMost);
}

void read_flag(std::istream& line, bool& flag) {
    if (int read = 0; line >> read) flag = read != 0;
}
} // namespace

std::string write_settings(const Settings& settings) {
    std::ostringstream out;
    out.imbue(std::locale::classic());
    const auto& lesson = settings.lesson;
    out << "second_skills " << int(lesson.way) << "\nflicks " << lesson.good << "\nrefused " << lesson.refused << "\nundo_fights " << lesson.undo_fights
        << "\nmissed " << lesson.missed << "\noffered_back " << int(lesson.offered_back) << "\nrefill " << int(settings.refill)
        << "\nnames " << int(settings.names) << "\nextra " << settings.extra << '\n';
    for (std::size_t button = 0; button < settings.moved.size(); ++button)
        if (const auto& offset = settings.moved[button]; offset.x != 0.f || offset.y != 0.f)
            out << "button " << filed(button) << ' ' << offset.x << ' ' << offset.y << '\n';
    for (std::size_t button = 0; button < settings.sized.size(); ++button)
        if (settings.sized[button] != 0) out << "size " << filed(button) << ' ' << settings.sized[button] << '\n';
    if (const auto& offset = settings.stick_moved; offset.x != 0.f || offset.y != 0.f) out << "stick " << offset.x << ' ' << offset.y << '\n';
    return out.str();
}

Settings read_settings(std::string_view text) {
    Settings settings;
    auto& lesson = settings.lesson;
    std::istringstream stream{ std::string(text) };
    for (std::string row; std::getline(stream, row);) {
        std::istringstream line(row);
        line.imbue(std::locale::classic());
        std::string name;
        line >> name;
        if (name == "second_skills") {
            int way = 0;
            read_count(line, way);
            if (way <= int(SecondSkills::Button)) lesson.way = SecondSkills(way);
        } else if (name == "flicks") read_count(line, lesson.good);
        else if (name == "refused") read_count(line, lesson.refused);
        else if (name == "undo_fights") read_count(line, lesson.undo_fights);
        else if (name == "missed") read_count(line, lesson.missed);
        else if (name == "offered_back") read_flag(line, lesson.offered_back);
        else if (name == "refill") read_flag(line, settings.refill);
        else if (name == "names") read_flag(line, settings.names);
        else if (name == "extra") {
            int added = 0;
            read_count(line, added);
            settings.extra = unsigned(added) & ((1U << kExtraSkills) - 1U);
        } else if (name == "button") {
            std::size_t button = 0;
            if (read_button(line, button)) read_offset(line, settings.moved[button]);
        } else if (name == "size") {
            std::size_t button = 0;
            int tenths = 0;
            if (read_button(line, button) && line >> tenths) settings.sized[button] = std::clamp(tenths, kSmallest, kLargest);
        } else if (name == "stick") read_offset(line, settings.stick_moved);
    }
    return settings;
}

} // namespace d2d::client::touch
