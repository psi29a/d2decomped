// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdlib>
#include <string>

// d2d.cfg's always_run (game.exe: the registry's "Always Run"): the run
// toggle a game starts with, kept from the last game's end.
namespace d2d::client::always_run {

// The value to keep at a game's end: the toggle, not a run that's on only
// while Run's key is held (that key has its own flag, 0x7a065c).
[[nodiscard]] inline const char* saved(bool running, bool run_held) { return running && !run_held ? "1" : "0"; }
// Whether a game starts running: any nonzero value; none yet walks.
[[nodiscard]] inline bool runs(const std::string& saved) { return std::strtoul(saved.c_str(), nullptr, 0) != 0; }

}  // namespace d2d::client::always_run
