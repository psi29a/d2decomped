// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The chat ignore list as game.exe keeps it: a squelched name is filed (FUN_00610eb0), matched without case
// (FUN_00610380), still there for a later list read from the same file (FUN_00611050), and gone after the
// delete (FUN_0060fb20). Keys are FUN_0060dff0's (tools/emu/ignore_key.py).

#include <ignore_list.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>

// FUN_00610eb0, FUN_0060fb20, FUN_00610380, FUN_00611050 through one file.
int main() try {
    using d2d::rules::IgnoreList;
    assert(IgnoreList::key("Gheed") == "Gheed");
    assert(IgnoreList::key("char*Account") == "*Account");
    assert(IgnoreList::key("abcdefghijklmnopqrst") == "abcdefghijklmnopq");

    const auto file = std::filesystem::temp_directory_path() / "d2d_test_ignorelist";
    std::filesystem::remove(file);
    {
        IgnoreList list;
        list.open(file);
        for (const char* name : { "Gheed", "gheed", "Warriv", "" }) {
            const bool kept = list.add(name);
            assert(kept);
        }
        assert(list.ignores("GHEED") && list.ignores("Warriv") && !list.ignores("Akara") && !list.ignores(""));
    }
    {
        IgnoreList list;
        list.open(file);
        assert(list.ignores("gheed") && list.ignores("warriv"));
        const bool removed = list.remove("GHEED");
        assert(removed);
        assert(!list.ignores("Gheed") && list.ignores("Warriv"));
    }
    {
        IgnoreList list;
        list.open(file);
        assert(!list.ignores("Gheed") && list.ignores("Warriv"));
    }
    std::ofstream(file) << "!Charsi\r\nKashya\n";
    IgnoreList list;
    list.open(file);
    assert(list.ignores("Charsi") && list.ignores("Kashya") && !list.ignores("Warriv"));
    // A last line with no newline stays its own when a name is added.
    std::ofstream(file) << "Gheed";
    {
        IgnoreList edited;
        edited.open(file);
        const bool kept = edited.add("Warriv");
        assert(kept);
    }
    {
        IgnoreList reread;
        reread.open(file);
        assert(reread.ignores("Gheed") && reread.ignores("Warriv"));
        // A write that fails (a directory in the way) says so, and the next try writes it.
        auto blocked = file;
        blocked += ".new";
        std::filesystem::create_directory(blocked);
        const bool failed = !reread.remove("Gheed");
        std::filesystem::remove(blocked);
        assert(failed && !reread.ignores("Gheed"));
        const bool retried = reread.remove("Gheed");
        assert(retried);
    }
    {
        IgnoreList last;
        last.open(file);
        assert(!last.ignores("Gheed") && last.ignores("Warriv"));
    }
    std::filesystem::remove(file);
    std::puts("OK: the ignore list is kept by name, in its file");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_ignore_list: %s\n", error.what());
    return 1;
}
