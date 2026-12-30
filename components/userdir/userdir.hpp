// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp per-user directories and .cfg reader/writer.
//
// Same layout as thirdeye's components/files (OpenMW lineage), so both
// engines put their files in the same places:
//   user dir    macOS    ~/Library/Preferences/<app>/
//               Linux    $XDG_CONFIG_HOME/<app>/ (normally ~/.config/<app>/)
//               Windows  Documents\My Games\<app>
//               PS Vita  ux0:data/d2vita/1.14d/ (D2Vita's game folder, any app)
//               Switch   sdmc:/switch/<app>/ (the homebrew folder)
//               Android  the app's own external folder: d2d's main sets
//                        D2D_USER_DIR to it (docs/android.md)
//   global dir  macOS    /Library/Preferences/<app>/
//               Linux    /etc/<app>/
//               Windows  Program Files\<app>
// A few free functions, not thirdeye's FixedPath template: d2d's cfgs use
// no ?user? / ?global? tokens.
#pragma once

#include <algorithm>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <ios>
#include <random>
#include <string>
#include <string_view>
#include <system_error>
#include <unordered_map>
#include <utility>
#include <vector>

#if defined(_WIN32)
#  include <shlobj.h>
#elif !defined(__vita__) && !defined(__SWITCH__)
#  include <pwd.h>
#  include <unistd.h>
#endif

namespace d2d::userdir {

namespace fs = std::filesystem;

// The folder for `app`'s saves, settings and logs: the environment's, else the system's per-user place above.
inline fs::path user_dir(std::string_view app) {
    // D2D_USER_DIR, set: the whole user dir. The headless test scripts keep
    // each run apart from the real one with it (on Windows, d2d's dir doesn't
    // follow HOME). Windows reads it wide: a path outside the code page
    // stays whole. RecompLauncher (assets/recomplauncher.json) names the
    // folder it backs up and keeps through updates in RECOMPLAUNCHER_DATA.
#if defined(_WIN32)
    for (const wchar_t* name : { L"D2D_USER_DIR", L"RECOMPLAUNCHER_DATA" })
        if (const wchar_t* forced = ::_wgetenv(name); forced && *forced) return fs::path(forced);
#else
    for (const char* name : { "D2D_USER_DIR", "RECOMPLAUNCHER_DATA" })
        if (const char* forced = std::getenv(name); forced && *forced) return fs::path(forced);
#endif
#if defined(_WIN32)
    fs::path base(".");
    PWSTR docs = nullptr;
    if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_Documents, KF_FLAG_CREATE, nullptr, &docs)))
        base = fs::path(docs) / "My Games";
    CoTaskMemFree(docs);
    return base / app;
#elif defined(__vita__)
    // Where D2Vita keeps Game.exe and the MPQs: d2d.cfg and save/ sit
    // beside them, as d2d does in a PC install (docs/d2vita.md).
    static_cast<void>(app);
    return fs::path("ux0:data/d2vita/1.14d");
#elif defined(__SWITCH__)
    // Beside d2d.nro, with the MPQs (docs/switch.md).
    return fs::path("sdmc:/switch") / app;
#else
    const char* home = std::getenv("HOME");
    if (!home || !*home)
        if (const passwd* home_entry = getpwuid(getuid())) home = home_entry->pw_dir;
    const fs::path base = home ? fs::path(home) : fs::path(".");
#  if defined(__APPLE__)
    return base / "Library" / "Preferences" / app;
#  else
    if (const char* xdg = std::getenv("XDG_CONFIG_HOME"); xdg && *xdg) {
        const fs::path xdg_path(xdg);
        if (xdg_path.is_absolute()) return xdg_path / app;
    }
    return base / ".config" / app;
#  endif
#endif
}

inline fs::path global_dir(std::string_view app) {
#if defined(_WIN32)
    const char* program_files = std::getenv("ProgramFiles");
    return fs::path(program_files ? program_files : ".") / app;
#elif defined(__APPLE__)
    return fs::path("/Library/Preferences") / app;
#else
    return fs::path("/etc") / app;
#endif
}

using Config = std::unordered_map<std::string, std::string>;

// Merge `key = value` lines from `file` into `cfg` (later loads win).
// Blank lines, '#' comments and lines without '=' are skipped; keys and
// values are whitespace-trimmed. A missing file is not an error.
inline void load_cfg(const fs::path& file, Config& cfg) {
    std::ifstream input(file);
    constexpr std::string_view whitespace = " \t\r\n";
    auto trim = [&](std::string_view text) {
        const auto first = text.find_first_not_of(whitespace);
        if (first == text.npos) return std::string_view{};
        return text.substr(first, text.find_last_not_of(whitespace) - first + 1);
    };
    for (std::string line; std::getline(input, line);) {
        const auto trimmed = trim(line);
        if (trimmed.empty() || trimmed.front() == '#') continue;
        const auto equals_at = trimmed.find('=');
        if (equals_at == trimmed.npos) continue;
        const auto key = trim(trimmed.substr(0, equals_at));
        if (!key.empty()) cfg[std::string(key)] = std::string(trim(trimmed.substr(equals_at + 1)));
    }
}

// Set `key = value` lines in `file` and keep every other line as it is
// (the launcher owns d2d.cfg's `data` and `patch`, the user the rest).
// An empty value drops the key. Creates the file and its dir if missing.
inline bool save_cfg(const fs::path& file, const std::vector<std::pair<std::string, std::string>>& values) {
    std::vector<std::string> lines;
    {
        std::ifstream input(file);
        for (std::string line; std::getline(input, line);) lines.push_back(line);
    }
    std::vector<bool> written(values.size(), false);
    std::vector<std::string> out;
    for (const auto& line : lines) {
        const auto first = line.find_first_not_of(" \t");
        const auto equals_at = line.find('=');
        std::string key = first == line.npos || line[first] == '#' || equals_at == line.npos
                        ? std::string{} : line.substr(first, equals_at - first);
        while (!key.empty() && (key.back() == ' ' || key.back() == '\t')) key.pop_back();
        const auto match = std::find_if(values.begin(), values.end(), [&](const auto& value) { return value.first == key; });
        if (key.empty() || match == values.end()) { out.push_back(line); continue; }
        const auto index = std::size_t(match - values.begin());
        if (written[index] || match->second.empty()) continue;   // duplicates and cleared keys go
        out.push_back(match->first + " = " + match->second);
        written[index] = true;
    }
    for (std::size_t i = 0; i < values.size(); ++i)
        if (!written[i] && !values[i].second.empty()) out.push_back(values[i].first + " = " + values[i].second);
    std::error_code error;
    fs::create_directories(file.parent_path(), error);
    // Written beside it and moved over it, so a write cut short leaves the old one whole; a link stays one.
    const auto linked = fs::is_symlink(file, error) ? fs::weakly_canonical(file, error) : file;
    const auto& target = linked.empty() ? file : linked;
    const auto was = fs::status(target, error);
    if (fs::exists(was) && !std::ofstream(target, std::ios::app)) return false;   // read-only, as it was before
    auto staged = target;
    staged += "." + std::to_string(std::random_device{}()) + ".tmp";              // the launcher and the game may both be saving
    std::ofstream output(staged, std::ios::trunc);
    if (fs::exists(was)) fs::permissions(staged, was.permissions(), error);       // before anything's in it to read
    for (const auto& line : out) output << line << '\n';
    output.close();   // a failed flush shows up here, not in the destructor
    if (!output) { fs::remove(staged, error); return false; }
    fs::rename(staged, target, error);
    if (!error) return true;
    std::error_code ignored;
    fs::remove(staged, ignored);
    return false;
}

}  // namespace d2d::userdir
