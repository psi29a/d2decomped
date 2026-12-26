// SPDX-License-Identifier: GPL-3.0-or-later
// One setup operation applied to a World and its GameData. No seal here: WorldSession refuses a call once its first tick
// has run. A bad value throws ScenarioError. The bodies make the same World calls the lab's debug verbs make
// (apps/d2d/devctl/debug_*.cpp); those verbs are not moved or changed.
#pragma once

#include "scenario.hpp"

#include <gamedata.hpp>
#include <world.hpp>

namespace d2d::runner {

namespace detail {   // not for tests to call: WorldSession::apply_setup holds the seal
void apply_setup_op(game::World& world, game::GameData& data, const SetupOp& operation);
}  // namespace detail

}  // namespace d2d::runner
