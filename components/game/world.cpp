// SPDX-License-Identifier: GPL-3.0-or-later
#include "ai/units.hpp"
#include "world.hpp"

#include <object_ids.hpp>
#include <quest.hpp>

#include <algorithm>
#include <array>
#include <initializer_list>
#include <utility>
#include <vector>

namespace d2d::game {

int View::monster(int id) const {
    const auto found = std::ranges::find(monsters, id, &Monster::id);
    return id < 0 || found == monsters.end() ? -1 : int(found - monsters.begin());
}

void World::party_bits_all(int quest, std::initializer_list<int> bits) {
    const int in_act = act();
    std::vector<int> credited;
    each_in_game([&](Player& player, int) { if (player.party >= 0 && d2d::rules::quest::bit(quests(), quest, 13)) credited.push_back(player.party); });
    each_in_game([&](Player& player, int their_act) {
        auto& theirs = quests();
        if (!std::ranges::contains(credited, player.party) || their_act != in_act || d2d::rules::quest::bit(theirs, quest, 0) || d2d::rules::quest::bit(theirs, quest, 1)) return;
        for (const int bit : bits) d2d::rules::quest::set(theirs, quest, bit);
    });
}

void World::party_bits(int quest, std::initializer_list<int> bits) {
    const int in_act = act();
    const Player& mover = *actor;
    each_in_game([&](Player& player, int their_act) {
        auto& theirs = quests();
        if (&player == &mover || !same_party(player, mover) || their_act != in_act || d2d::rules::quest::bit(theirs, quest, 0) || d2d::rules::quest::bit(theirs, quest, 1)) return;
        for (const int bit : bits) d2d::rules::quest::set(theirs, quest, bit);
    });
}

bool World::operable(int operate_fn) {
    using namespace d2d::rules::operate_fn;
    return std::ranges::contains(std::array{ kCasket, kShrine, kUrn, kChest, kBarrel, kExplodingBarrel, kCorpse, kArmorStand, kWeaponRack, kWell, kBookshelf, kTrapObject, kWirtBody,
                                             kCubeChest, kScrollChest, kShaftChest, kTeleportPad, kLamTome, kHellgate, kGidbinnAltar, kKhalimHeart, kKhalimEye, kKhalimBrain,
                                             kSewerLever, kSewerStairs, kStairs, kDuranceStairs, kCompellingOrb, kHellforge, kSeal, kSealInfector, kSealDeSeis, kSealVizier, kLastPortal, kBurningSoul, kJungleStash, kEvilUrn }, operate_fn)
        || is_door(operate_fn);
}

bool World::quest_object(int operate_fn) {
    using namespace d2d::rules::operate_fn;
    return std::ranges::contains(std::array{ kCairnStone, kGibbet, kInifussTree, kSunAltar, kOrifice, kJournal, kSanctuaryPortal,
                                             kAncientsAltar, kAncientsDoor, kFrozenAnya, kBaalsPortal, kHomePortal }, operate_fn);
}

bool World::is_door(int operate_fn) {
    using namespace d2d::rules::operate_fn;
    return operate_fn == kDoor || operate_fn == kTrapDoor || operate_fn == kSecretDoor || operate_fn == kSlimeDoor || operate_fn == kGate;
}

void World::announce(ev::Message message) { announced.push_back(std::move(message)); }

}  // namespace d2d::game
