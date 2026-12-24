// SPDX-License-Identifier: GPL-3.0-or-later
// The shows a boss's death or a quest puts on for the eye: the client functions of the controls it leaves.
#pragma once

#include "client_missiles.hpp"

namespace d2d::game {

// client_missile_do's and client_missile_hit's, for those: false, none of them.
bool client_show_do(const ClientMissiles& client, Missile& missile);
bool client_show_hit(const ClientMissiles& client, Missile& missile, bool on_unit);

}  // namespace d2d::game
