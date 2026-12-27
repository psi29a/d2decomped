// SPDX-License-Identifier: GPL-3.0-or-later
// The plain data a headless run is made from: the setup operations and the run's settings.
// Setup operations are legal only before a WorldSession's first tick (world_session.hpp, the seal). Positions are
// whole cells; no floating point and no file format here: a test builds a Scenario in C++.
#pragma once

#include <cstdint>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

namespace d2d::runner {

namespace setup {
struct RngSeed { std::uint32_t seed = 0; };                         // the World's rng
struct Goto { int level = 0; int x = -1, y = -1; };                  // arrive on level id, at a free spot by its middle (or by cell x, y)
struct Spawn { std::string monster; int count = 1; };               // a MonStats Id (zombie1) or its row number, round the hero
struct Give { std::string code; int quality = 2; bool identified = true; };   // a ground item at the hero's feet
struct SetLevel { int level = 1; };                                 // the character level stat and the experience of that level (derived stats refreshed)
struct SetStat { int stat = 0; std::int64_t value = 0; };           // character stat 0..15 (14 purse, 15 stash)
struct SetPoints { int stat_points = -1; int skill_points = -1; };  // unspent points; -1 leaves one as it is
struct Quest { int quest = 0; int flags = 0; };                     // quest word 0..47 of the lead's game, 16 bits
}  // namespace setup

using SetupOp = std::variant<setup::RngSeed, setup::Goto, setup::Spawn, setup::Give, setup::SetLevel, setup::SetStat,
                             setup::SetPoints, setup::Quest>;

[[nodiscard]] const char* setup_name(const SetupOp& operation);

struct Scenario {
    std::uint32_t seed = 1;          // the map seed (GameData)
    std::uint32_t hero_seed = 1;     // seeds the new character's own rng
    int hero_class = 4;              // 4: Barbarian
    std::string hero_name = "Runner";
    bool expansion = true;
    bool hardcore = false;
    int difficulty = 0;              // 0 Normal, 1 Nightmare, 2 Hell
    int start_level = 2;             // level id the hero starts on (Blood Moor)
    std::uint32_t origin_ms = 2400;         // game time of tick 0, ms; keep it above 0 (an origin of 0 hashes differently from any other: 0 reads as "unset" in some World times, U)
    int checkpoint_every = 25;       // a checkpoint every n ticks and at the end; 0 only at the end
    std::vector<SetupOp> setup;
};

// A setup value the World does not have (an unknown level, monster or item code); what() names the operation.
struct ScenarioError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

}  // namespace d2d::runner
