// SPDX-License-Identifier: GPL-3.0-or-later
#include "world.hpp"
#include "world/events.hpp"

#include <object_ids.hpp>
#include <quest.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <initializer_list>
#include <utility>
#include <vector>

namespace d2d::game {

World::Player::Player() = default;
World::Player::Player(const Player&) = default;
World::Player::Player(Player&&) noexcept = default;
World::Player& World::Player::operator=(const Player&) = default;
World::Player& World::Player::operator=(Player&&) noexcept = default;
World::Player::~Player() = default;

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

void World::kill_credit(int quest, int in_act, std::initializer_list<int> party_bits, const std::function<bool(Player&)>& is_near,
                        const std::function<void(Player&)>& took_part, const std::function<void(Player&)>& heard) {
    namespace quest_bit = d2d::rules::quest;
    std::vector<int> passed, parties_credited;
    each_player([&](Player& player) {
        if (!is_near(player)) return;
        took_part(player);
        passed.push_back(player.id);
        if (quest_bit::bit(quests(), quest, 13) && player.party >= 0) parties_credited.push_back(player.party);
    });
    each_in_game([&](Player& player, int their_act) {      // the party: in the act, wherever in it (another level's turn too)
        if (!std::ranges::contains(parties_credited, player.party) || their_act != in_act || std::ranges::contains(passed, player.id)) return;
        auto& bits = quests();
        if (quest_bit::bit(bits, quest, 0) || quest_bit::bit(bits, quest, 1)) return;
        for (const int bit : party_bits) quest_bit::set(bits, quest, bit);
    });
    each_in_game([&](Player& player, int) { if (!std::ranges::contains(passed, player.id)) heard(player); });
}

void World::credit_party(const std::function<void()>& step) {
    if (players.size() == 1) { step(); return; }
    Player& mover = *actor;
    const auto difficulty = std::size_t(std::clamp(mover.character.header.active_difficulty(), 0, 2));
    const auto before = mover.character.header.quests[difficulty];
    step();
    const auto& after = mover.character.header.quests[difficulty];
    for (auto& other : players) {
        if (other.get() == &mover || !same_party(*other, mover)) continue;
        auto& theirs = other->character.header.quests[difficulty];
        for (std::size_t word = 0; word + 1 < theirs.size(); word += 2) {
            const int quest = int(word / 2);
            if (std::ranges::contains(kOwnCredit, quest)) continue;
            if (d2d::rules::quest::bit(theirs, quest, 0) || d2d::rules::quest::bit(theirs, quest, 1)) continue;
            theirs[word] |= std::uint8_t(after[word] & ~before[word]);
            theirs[word + 1] |= std::uint8_t(after[word + 1] & ~before[word + 1]);
        }
    }
}

}  // namespace d2d::game
