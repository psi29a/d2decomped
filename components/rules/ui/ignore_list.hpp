// SPDX-License-Identifier: GPL-3.0-or-later
// The chat ignore list (.\Chat\Ignorelist.cpp): names whose chat this client drops, kept in a file.
#pragma once

#include <filesystem>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::rules {

class IgnoreList {
public:
    // The name the list files `name` under (FUN_0060dff0).
    [[nodiscard]] static std::string_view key(std::string_view name);
    // Read `file` and keep it from now on; before this the list is in memory only.
    void open(std::filesystem::path file);
    // Whether a file backs the list.
    [[nodiscard]] bool opened() const { return !file_.empty(); }
    void add(std::string_view name);
    void remove(std::string_view name);
    [[nodiscard]] bool ignores(std::string_view name) const;

private:
    std::filesystem::path file_;
    std::vector<std::string> names_;
};

}  // namespace d2d::rules
