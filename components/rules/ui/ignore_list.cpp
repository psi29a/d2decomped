// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for ignore_list.hpp.
#include <ignore_list.hpp>

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <ios>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>

namespace d2d::rules {

namespace {

// Names match without case (FUN_00413590, __strnicmp).
bool same(std::string_view lhs, std::string_view rhs) {
    const auto lower = [](char letter) { return letter >= 'A' && letter <= 'Z' ? char(letter - 'A' + 'a') : letter; };
    return std::ranges::equal(lhs, rhs, {}, lower, lower);
}

}  // namespace

// FUN_0060dff0: from the first '*' on (FUN_0060dea0), else the whole name (FUN_0060de30); 17 characters of either
// (tools/emu/ignore_key.py).
std::string_view IgnoreList::key(std::string_view name) {
    const auto star = name.find('*');
    return (star == std::string_view::npos ? name : name.substr(star)).substr(0, 17);
}

// FUN_00611050: one name a line, a leading '!' dropped. A line is read to 255 characters.
void IgnoreList::open(std::filesystem::path file) {
    file_ = std::move(file);
    std::ifstream source(file_);
    for (std::string line; std::getline(source, line);) {
        std::erase_if(line, [](char letter) { return letter == '\r' || letter == '\n'; });
        if (line.size() > 255) line.resize(255);
        if (line.size() > 1 && line.front() == '!') line.erase(0, 1);
        if (!line.empty() && !std::ranges::any_of(names_, [&](const std::string& name) { return same(name, line); }))
            names_.push_back(std::move(line));
    }
}

// FUN_00610eb0 (the list's slot 0): a new key is listed and goes in the file. game.exe appends it (FUN_0060df10), which
// joins it to a last line with no newline; d2d writes the whole list.
bool IgnoreList::add(std::string_view name) {
    const auto filed = key(name);
    if (!filed.empty() && !ignores(name)) {
        names_.emplace_back(filed);
        unsaved_ = true;
    }
    return save();
}

// FUN_0060fb20 (slot 1): a listed key goes and the file is written again (FUN_0060f0a0).
bool IgnoreList::remove(std::string_view name) {
    const auto filed = key(name);
    if (std::erase_if(names_, [&](const std::string& listed) { return same(listed, filed); }) != 0) unsaved_ = true;
    return save();
}

// FUN_0060f0a0, to a new file beside it that is then moved over: a failed write keeps the old one, and the next add or
// remove tries again.
bool IgnoreList::save() {
    if (!unsaved_ || file_.empty()) return true;
    auto fresh = file_;
    fresh += ".new";
    std::ofstream out(fresh, std::ios::trunc);
    for (const auto& listed : names_) out << listed << '\n';
    out.close();
    if (!out) return false;
    std::error_code error;
    std::filesystem::rename(fresh, file_, error);
    unsaved_ = bool(error);
    return !unsaved_;
}

// FUN_00610380 (slot 2), for a name with no account: is its key listed.
bool IgnoreList::ignores(std::string_view name) const {
    const auto filed = key(name);
    return !filed.empty() && std::ranges::any_of(names_, [&](const std::string& listed) { return same(listed, filed); });
}

}  // namespace d2d::rules
