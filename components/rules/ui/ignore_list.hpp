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
    // Both take effect at once; false when the file couldn't be written (the next one tries again).
    [[nodiscard]] bool add(std::string_view name);
    [[nodiscard]] bool remove(std::string_view name);
    [[nodiscard]] bool ignores(std::string_view name) const;

private:
    // Write the list if the file is behind it.
    [[nodiscard]] bool save();
    std::filesystem::path file_;
    std::vector<std::string> names_;
    bool unsaved_ = false;
};

}  // namespace d2d::rules
