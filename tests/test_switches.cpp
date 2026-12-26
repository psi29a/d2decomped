// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: switches CLI11::CLI11
// game.exe's one-dash switches, before CLI11 sees them.
#include <CLI/CLI.hpp>
#include <switches.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <format>
#include <initializer_list>
#include <iostream>
#include <string>
#include <string_view>
#include <vector>

namespace {

d2d::switches::Translated run(std::initializer_list<std::string_view> arguments) {
    const std::vector<std::string_view> list(arguments);
    CLI::App app;
    app.add_option("--seed");
    app.add_option("--data");
    app.add_option("--start-name");
    app.add_flag("--headless");
    app.add_flag("--no-save");
    return d2d::switches::translate(list, d2d::switches::values_taken_by(app));
}

void expect_argv(const d2d::switches::Translated& translated, std::initializer_list<std::string_view> expected) {
    const std::vector<std::string_view> want(expected);
    assert(translated.argv.size() == want.size());
    for (std::size_t index = 0; index < want.size(); ++index) assert(translated.argv[index] == want[index]);
}

std::string ignored_exact(std::string_view typed) {
    return std::format("game.exe switch {} ignored (not supported yet)", typed);
}

std::string ignored_as(std::string_view typed, std::string_view token) {
    return std::format("game.exe switch {} read as {}, ignored (not supported yet)", typed, token);
}

void expect_ignored(const d2d::switches::Translated& translated, std::initializer_list<std::string_view> expected) {
    const std::vector<std::string_view> want(expected);
    assert(translated.ignored.size() == want.size());
    for (std::size_t index = 0; index < want.size(); ++index) assert(translated.ignored[index] == want[index]);
}

}  // namespace

// Each block runs translate() on one command line and checks argv and the warnings.
int main() try {
    {
        // The same required-value parsing that d2d uses: a leading dash
        // is legal in a path/name, even when it spells a legacy switch.
        CLI::App app;
        std::string data;
        app.add_option("--data", data);
        auto translated = run({"d2d", "--data", "-direct"});
        expect_argv(translated, {"d2d", "--data", "-direct"});
        expect_ignored(translated, {});
        std::vector<char*> arguments;
        for (auto& argument : translated.argv) arguments.push_back(argument.data());
        app.parse(static_cast<int>(arguments.size()), arguments.data());
        assert(data == "-direct");
    }
    {
        const auto translated = run({"d2d", "--start-name", "-NOSAVE", "-nosave"});
        expect_argv(translated, {"d2d", "--start-name", "-NOSAVE", "--no-save"});
        expect_ignored(translated, {});
        const auto inline_value = run({"d2d", "--data=-direct", "-nosave"});
        expect_argv(inline_value, {"d2d", "--data=-direct", "--no-save"});
        const auto empty_inline = run({"d2d", "--data=", "-direct", "-nosave"});
        expect_argv(empty_inline, {"d2d", "--data=", "-direct", "--no-save"});
        expect_argv(run({"d2d", "-per"}), {"d2d", "--perspective"});
        const auto flag = run({"d2d", "--headless", "-nosave"});
        expect_argv(flag, {"d2d", "--headless", "--no-save"});
        const auto unknown = run({"d2d", "--unknown", "-nosave"});
        expect_argv(unknown, {"d2d", "--unknown", "--no-save"});
        const auto end = run({"d2d", "--", "-nosave", "-direct"});
        expect_argv(end, {"d2d", "--", "-nosave", "-direct"});
        expect_ignored(end, {});
        const auto missing = run({"d2d", "--data"});
        expect_argv(missing, {"d2d", "--data"});
    }
    {
        // Required values also stay intact for CLI11's type/range errors.
        CLI::App app;
        int scale = 1;
        app.add_option("--scale", scale)->check(CLI::Range(1, 8));
        for (const auto value : {"-5", "-nosave", "9"}) {
            const std::vector<std::string_view> raw{"d2d", "--scale", value};
            auto translated = d2d::switches::translate(raw, d2d::switches::values_taken_by(app));
            expect_argv(translated, {"d2d", "--scale", value});
            expect_ignored(translated, {});
            std::vector<char*> arguments;
            for (auto& argument : translated.argv) arguments.push_back(argument.data());
            bool rejected = false;
            try { app.parse(static_cast<int>(arguments.size()), arguments.data()); }
            catch (const CLI::ParseError&) { rejected = true; }
            assert(rejected);
        }
    }
    {
        // Several switches in one argument (FUN_004058a0, FUN_00405610), any case.
        const auto quoted = run({"d2d", "-w -NoSave"});
        expect_argv(quoted, {"d2d", "--no-save"});
        expect_ignored(quoted, {"game.exe switch -w ignored (not supported yet)"});
        const auto joined = run({"d2d", "-direct-txt-foo"});
        expect_argv(joined, {"d2d", "--direct", "--txt"});
        expect_ignored(joined, {"game.exe switch -foo ignored (no such switch)"});
        const auto named = run({"d2d", "-NoSave: x"});
        expect_argv(named, {"d2d", "--no-save"});
        const auto valued = run({"d2d", "-ns-seed", "-5", "-txt"});
        expect_argv(valued, {"d2d", "--txt"});
        const auto alone = run({"d2d", "-zzz"});
        expect_argv(alone, {"d2d", "-zzz"});
    }
    {
        // D2.ini's rows (FUN_00405450).
        std::vector<std::string> ignored;
        const auto options = d2d::switches::ini_switches("; NOSAVE=0\r\n[Debug]\r\nnosave = 1\r\nNOSAVE=0\r\nLOG=0\r\n[video]\r\nWINDOW=2x\r\n[FILEIO]\nDIRECT=0\n[debug]\nCHEATS=1\n[TXT]\nTXT=-1", ignored);
        assert((options == std::vector<std::string>{"--no-save", "--txt"}));
        assert((ignored == std::vector<std::string>{"D2.ini [VIDEO] WINDOW ignored (not supported yet)"}));
        ignored.clear();
        assert(d2d::switches::ini_switches("", ignored).empty() && ignored.empty());
        assert(d2d::switches::ini_switches("[CHARACTER]\nAMAZON=1\n[INTERFACE]\nACT=1\n", ignored).empty() && ignored.empty());   // their defaults
        assert(d2d::switches::ini_switches("[CHARACTER]\nAMAZON=0\n", ignored).empty() && ignored.size() == 1);
    }
    {
        const auto translated = run({"d2d", "-nosave"});
        expect_argv(translated, {"d2d", "--no-save"});
        expect_ignored(translated, {});
    }
    {
        const auto translated = run({"d2d", "-NOSAVE"});
        expect_argv(translated, {"d2d", "--no-save"});
        expect_ignored(translated, {});
    }
    {
        // -direct is d2d's --direct, -txt its --txt (the tables from their .txt, not their .bin).
        const auto translated = run({"d2d", "-direct", "-txt", "-DIRECT"});
        expect_argv(translated, {"d2d", "--direct", "--txt", "--direct"});
        expect_ignored(translated, {});
    }
    {
        const auto translated = run({"d2d", "-windowed", "-window", "-w"});
        expect_argv(translated, {"d2d"});
        expect_ignored(translated, {ignored_exact("-windowed"), ignored_exact("-window"), ignored_exact("-w")});
    }
    {
        const auto glued = run({"d2d", "-act2"});
        expect_argv(glued, {"d2d"});
        expect_ignored(glued, {ignored_as("-act2", "-act")});
        const auto spaced = run({"d2d", "-act", "2"});
        expect_argv(spaced, {"d2d"});
        expect_ignored(spaced, {ignored_exact("-act")});
    }
    {
        const auto translated = run({"d2d", "-name", "Bob"});
        expect_argv(translated, {"d2d"});
        expect_ignored(translated, {ignored_exact("-name")});
    }
    {
        const auto translated = run({"d2d", "-seed", "5"});
        expect_argv(translated, {"d2d"});
        expect_ignored(translated, {ignored_exact("-seed")});
    }
    {
        const auto translated = run({"d2d", "--seed", "5"});
        expect_argv(translated, {"d2d", "--seed", "5"});
        expect_ignored(translated, {});
    }
    {
        const auto translated = run({"d2d", "-zzz"});
        expect_argv(translated, {"d2d", "-zzz"});
        expect_ignored(translated, {});
    }
    {
        const auto translated = run({"d2d", "-ns", "-nosound"});
        expect_argv(translated, {"d2d"});
        expect_ignored(translated, {ignored_exact("-ns"), ignored_exact("-nosound")});
    }
    {
        const auto repeated = run({"d2d", "-nosave", "-nosave"});
        expect_argv(repeated, {"d2d", "--no-save", "--no-save"});
        expect_ignored(repeated, {});
        const auto mixed = run({"d2d", "-nosave", "--no-save"});
        expect_argv(mixed, {"d2d", "--no-save", "--no-save"});
        expect_ignored(mixed, {});
    }
    {
        const auto translated = run({"d2d", "-music"});
        expect_argv(translated, {"d2d"});
        expect_ignored(translated, {ignored_as("-music", "-m")});
    }
    {
        const auto negative = run({"d2d", "-seed", "-5"});
        expect_argv(negative, {"d2d"});
        expect_ignored(negative, {ignored_exact("-seed")});
        const auto kept = run({"d2d", "-seed", "-nosave"});
        expect_argv(kept, {"d2d", "--no-save"});
        expect_ignored(kept, {ignored_exact("-seed")});
        const auto act = run({"d2d", "-act", "-2"});
        expect_argv(act, {"d2d"});
        expect_ignored(act, {ignored_exact("-act")});
    }
    {
        // game.exe's application modes (FUN_00406340). The three that match
        // no switch are dropped; -server is still read as -s, as game.exe's
        // switch pass does. -Expand is no mode (strncmp) and stays for CLI11.
        const auto modes = run({"d2d", "-expand", "-client", "-launcher", "-expandable", "-server"});
        expect_argv(modes, {"d2d"});
        expect_ignored(modes, {"game.exe mode -expand ignored (not supported yet)", "game.exe mode -client ignored (not supported yet)",
                               "game.exe mode -launcher ignored (not supported yet)", "game.exe mode -expandable ignored (not supported yet)",
                               ignored_as("-server", "-s")});
        const auto not_modes = run({"d2d", "-Expand", "-exp"});
        expect_argv(not_modes, {"d2d", "-Expand", "-exp"});
        expect_ignored(not_modes, {});
    }
    std::cout << "test_switches: ok\n";
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_switches: %s\n", error.what());
    return 1;
}
