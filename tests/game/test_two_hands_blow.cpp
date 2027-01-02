// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A two-weapon blow's hand (FUN_00535bc0 by the skill's weapsel, Skills +0x168; FUN_00623c80 turns
// that weapon's stats on and the other's off): Attack (0) the right hand's, Frenzy (3) the right on
// its odd events and the left on its even ones (the row it turns to another target on), each with
// only its own weapon's stats. One weapon: the player's fighter. Double Throw throws one hand's
// weapon a sequence event (FUN_005d88b0). The two weapons' speeds average into its attack rate
// (FUN_00623f50 0x624251..0x62428e, rules::dual_wield_rate).

#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <sequences.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;

namespace {

// Without the game data (CI): the rule on typed-in rows. Each hand's fighter by weapsel (0 the right,
// 3 the left on even events), a hand a blow names (Whirlwind's), one fighter with one weapon; one
// hand's throw spends that hand's knife.
void synthetic() {
    d2d::test::TestData test;
    auto& attack = test.skill(0, "Attack");
    attack.weapsel = 0;
    auto& frenzy = test.skill(147, "Frenzy");
    frenzy.weapsel = 3;
    auto& double_throw = test.skill(140, "Double Throw");
    double_throw.weapsel = 3;
    auto& knife = test.data.missiles["throwknife"];
    knife.range = 10;
    test.data.thrown["tkf"] = "throwknife";
    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    actor.player_combat.phys_hi = 300;
    actor.hand_combat[0].phys_hi = 100;
    actor.hand_combat[1].phys_hi = 200;
    assert(fight.blow_fighter(&attack).phys_hi == 300);               // one weapon: the player's
    actor.two_hands = true;
    assert(fight.blow_fighter(&attack).phys_hi == 100);               // weapsel 0: the right hand's
    assert(fight.blow_fighter(&frenzy).phys_hi == 100);               // no sequence running: the right
    const std::array<d2d::rules::SeqFrame, 4> frames{};
    actor.seq = frames;
    actor.seq_struck = 1;
    assert(fight.blow_fighter(&frenzy).phys_hi == 100);
    actor.seq_struck = 2;
    assert(fight.blow_fighter(&frenzy).phys_hi == 200);               // the even event: the left
    actor.seq = {};
    actor.blow_hand = 1;
    assert(fight.blow_fighter(&attack).phys_hi == 200);               // a blow naming its hand (Whirlwind's second)
    actor.blow_hand = -1;
    // One hand's throw (FUN_005d88b0): that hand's knife flies and one of it is spent, the other's not.
    Level open;
    open.ds1 = d2d::ds1::Map(9, 9, 1, 1);
    open.walk.assign(40 * 40, 0);
    fight.enter(&open);
    actor.character.items.push_back({ .code = "tkf", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kRightArm, .quantity = 5 });
    actor.character.items.push_back({ .code = "tkf", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kLeftArm, .quantity = 7 });
    actor.player.x = actor.player.y = 4.f;
    actor.cast_x = 6.f; actor.cast_y = 4.f;
    fight.throw_hand(double_throw, 1, d2d::d2s::body_location::kLeftArm, 1000);
    assert(fight.pending.size() == 1 && actor.character.items[0].quantity == 5 && actor.character.items[1].quantity == 6);
    // Left Hand Throw (FUN_0056f550): the hand that isn't wielded, as Throw takes the wielded one; the missile's owner
    // stats are that hand's weapon's alone.
    auto& knife_info = test.data.rules.item_info["tkf"];
    knife_info.kind = 2; knife_info.type = "tkni";
    test.data.rules.item_base["tkf"].stackable = true;
    actor.character.items[0].wielded = true;
    test.data.rules.types["tkni"].equiv = { "weap", "" };
    auto& left_throw = test.skill(4, "Left Hand Throw");
    left_throw.srvdofunc = d2d::rules::ServerDoFunction::kLeftHandThrow;
    left_throw.weapsel = 1;
    auto& right_throw = test.skill(2, "Throw");
    right_throw.srvdofunc = d2d::rules::ServerDoFunction::kThrow;
    actor.character.character_class = d2d::d2s::kBarbarian;
    actor.character.header.cls = d2d::d2s::kBarbarian;
    assert(!skill_refused(test.data, actor.character, 4));
    fight.pending.clear();
    fight.spot(left_throw, 1000);
    assert(fight.pending.size() == 1 && fight.missile_owner_fighter(fight.pending[0]).phys_hi == 200);
    const int left_threw = actor.character.items[1].quantity;
    fight.spot(right_throw, 1000);
    assert(fight.pending.size() == 2 && fight.missile_owner_fighter(fight.pending[1]).phys_hi == 100);
    assert(left_threw == 5 && actor.character.items[1].quantity == 5 && actor.character.items[0].quantity == 4);
    actor.character.items.pop_back();
    assert(skill_refused(test.data, actor.character, 4) && !skill_refused(test.data, actor.character, 2));
    // Attack doesn't start with a throwing potion for a weapon (FUN_004c5f30).
    test.data.rules.types["tpot"].equiv = { "weap", "" };
    auto& monster = fight.monsters.emplace_back();
    monster.id = 90; monster.hit_points = monster.stats.hit_points = 10;
    monster.unit.x = 4.4f; monster.unit.y = 4.f;
    const auto attacks = [&] {
        actor.attack_mon = int(fight.monsters.size()) - 1;
        actor.attack_player = actor.pmode = -1;
        actor.attack_skill = 0;
        return fight.start_swing(2000);
    };
    assert(attacks());
    knife_info.type = "tpot";
    assert(!attacks() && actor.pmode < 0 && actor.attack_mon < 0);
    std::printf("synthetic: ok\n");
}

// Enhanced damage (stats 18 / 17): each weapon's stays on that weapon (op 13), the armor's is the hero's (FUN_0057b420),
// for the fighter with both weapons as for each hand's.
void armor_damage() {
    namespace s = d2d::d2s;
    d2d::test::TestData test;
    test.data.rules.item_info["axe"].kind = 2;
    test.data.rules.item_base["axe"] = { .mindam = 4, .maxdam = 11 };
    test.data.rules.item_info["qui"].kind = 1;
    test.data.rules.item_base["qui"] = {};
    World world(&test.data, -1, -1);
    auto& items = world.actor->character.items;
    items.clear();
    const auto wear = [&](const char* code, int slot, int percent) {
        s::Item item{ .code = code, .location = s::item_location::kEquipped, .slot = slot, .identified = true };
        item.durability = item.max_durability = 20;
        item.props = { { s::kMinDamagePercent, 0, percent }, { s::kMaxDamagePercent, 0, percent } };
        items.push_back(std::move(item));
    };
    wear("axe", s::body_location::kRightArm, 50);
    wear("axe", s::body_location::kLeftArm, 70);
    wear("qui", s::body_location::kTorso, 300);
    const auto of_armor = [&](const s::Item* hand) {
        const auto fighter = world.fight.player_fighter(nullptr, nullptr, nullptr, nullptr, hand);
        return fighter.armed && fighter.unit_min_pct == 300 && fighter.unit_max_pct == 300;
    };
    assert(of_armor(nullptr) && of_armor(&items[0]) && of_armor(&items[1]));
    std::printf("armor's enhanced damage: ok\n");
}

}  // namespace

int main() try {
    synthetic();
    armor_damage();
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: the 1.14d rows and a whole fight: no d2data.mpq in %s\n", data_dir.string().c_str()); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: the 1.14d rows and a whole fight: set D2_PATCH_INSTALLER\n"); return 0; }

    constexpr int kBarbarian = 4;
    d2d::rules::Rng rng(7);
    auto made = new_character(*data, kBarbarian, "Headless", false, true, rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    const int frenzy = data->skills.by_name.at("Frenzy");
    character.header.right_skill = 0;                              // Attack
    character.header.left_skill = std::uint32_t(frenzy);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    fight.skill_level = [&](int skill) { return skill == 0 || skill == frenzy ? 1 : 0; };
    auto& items = world.actor->character.items;
    const auto in_hand = [&](int slot) {
        return std::ranges::find_if(items, [&](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == slot; });
    };
    const auto right = in_hand(d2d::d2s::body_location::kRightArm);
    assert(right != items.end() && data->rules.item_info.at(right->code).kind == 2);   // the starting hand axe
    const std::uint32_t now = 2000 * kTickMs;

    // Weapsel from the 1.14d table: Attack 0, Frenzy 3.
    assert(data->skills.get(0)->weapsel == 0 && data->skills.get(frenzy)->weapsel == 3);
    fight.update_fighters(now);
    assert(!world.actor->two_hands);                                  // the axe and a buckler: one weapon
    // A second axe, +20 maximum damage on it, in the left hand.
    auto left = in_hand(d2d::d2s::body_location::kLeftArm);
    if (left == items.end()) { items.push_back(*right); left = items.end() - 1; }
    *left = *in_hand(d2d::d2s::body_location::kRightArm);
    left->slot = d2d::d2s::body_location::kLeftArm;
    left->wielded = false;
    left->props.push_back({ d2d::d2s::kMaxDamage, 0, 20 });
    fight.update_fighters(now);
    assert(world.actor->two_hands);
    {   // Two hand axes (speed 0): nothing to average. An Axe (10) in the left: half of the two's -10, toward 0.
        const int same = world.actor->player_combat.sias;
        const auto code = left->code;
        left->code = "axe";
        fight.update_fighters(now);
        const int hand_axe = data->rules.item_base.at(code).speed, axe = data->rules.item_base.at("axe").speed;
        assert(hand_axe == 0 && axe == 10);
        assert(world.actor->player_combat.sias == same + d2d::rules::dual_wield_rate(-hand_axe, -axe) && d2d::rules::dual_wield_rate(0, -10) == -5);
        left->code = code;
        fight.update_fighters(now);
        assert(world.actor->player_combat.sias == same);
    }
    const auto& right_alone = world.actor->hand_combat[0];
    const auto& left_alone = world.actor->hand_combat[1];
    assert(left_alone.phys_hi > right_alone.phys_hi && right_alone.phys_hi < world.actor->player_combat.phys_hi + 1);
    const auto attack_blow = fight.blow_fighter(data->skills.get(0));
    assert(attack_blow.phys_hi == right_alone.phys_hi);              // Attack: the right hand's alone
    const std::array<d2d::rules::SeqFrame, 4> frames{};
    world.actor->seq = frames;                                        // a Frenzy sequence under way
    world.actor->seq_struck = 1;
    assert(fight.blow_fighter(data->skills.get(frenzy)).phys_hi == right_alone.phys_hi);
    world.actor->seq_struck = 2;
    assert(fight.blow_fighter(data->skills.get(frenzy)).phys_hi == left_alone.phys_hi);
    // Double Throw (weapsel 3, its sequence): FUN_005d88b0 on each event throws one hand's knife, the
    // right on the odd events and the left on the even ones, each spending one of that hand's.
    {
        const int double_throw = data->skills.by_name.at("Double Throw");
        fight.skill_level = [&](int skill) { return skill == double_throw ? 1 : 0; };
        std::erase_if(items, [](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped
                                                                     && (item.slot == d2d::d2s::body_location::kRightArm || item.slot == d2d::d2s::body_location::kLeftArm); });
        items.push_back({ .code = "tkf", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kRightArm, .identified = true, .quantity = 10 });
        items.back().wielded = true;
        items.push_back({ .code = "tkf", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kLeftArm, .identified = true, .quantity = 20 });
        world.actor->character.stats.values[d2d::d2s::kMana] = 200 << 8;
        world.actor->pmode = -1;
        world.actor->seq = {};
        world.fight.missiles.clear(); world.fight.pending.clear();
        std::uint32_t clock_ms = 3000 * kTickMs;
        fight.update_fighters(clock_ms);
        assert(fight.cast_missile(double_throw, world.actor->player.x + 4, world.actor->player.y, clock_ms));
        assert(!world.actor->seq.empty() && world.fight.pending.empty());   // nothing thrown yet: the events throw
        const auto quantity = [&](int slot) { return std::ranges::find_if(items, [&](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == slot; })->quantity; };
        int thrown = 0, right_before = quantity(d2d::d2s::body_location::kRightArm), left_before = quantity(d2d::d2s::body_location::kLeftArm);
        for (int tick = 0; tick < 200 && world.actor->pmode >= 0; ++tick) {
            clock_ms += kTickMs;
            fight.player_modes(true, clock_ms, 0.04f);
            const int now_thrown = int(world.fight.pending.size());
            if (now_thrown > thrown) {
                assert(now_thrown == thrown + 1);                          // one hand an event
                const bool left_hand = (now_thrown % 2) == 0;
                int& hand_before = left_hand ? left_before : right_before;
                --hand_before;
                assert(quantity(left_hand ? d2d::d2s::body_location::kLeftArm : d2d::d2s::body_location::kRightArm) == hand_before);
                thrown = now_thrown;
            }
        }
        assert(thrown >= 2);
        assert(world.actor->character.stats.values[d2d::d2s::kMana] < (200 << 8));   // its cost paid, on the first event
        std::printf("Double Throw: %d knives over its sequence\n", thrown);
        // Lightning's sequence counts as a cast (seqtrans SC): it stays on the cast's timing (SC, no attack
        // sequence's events), its 19 steps there to be drawn one by one.
        const int lightning = data->skills.by_name.at("Lightning");
        assert(data->skills.get(lightning)->anim == "SQ" && data->skills.get(lightning)->seqtrans == "SC");
        fight.skill_level = [&](int skill) { return skill == lightning ? 1 : 0; };
        world.actor->pmode = -1;
        world.actor->seq = {};
        world.actor->character.stats.values[d2d::d2s::kMana] = 200 << 8;
        clock_ms += 50 * kTickMs;
        assert(fight.cast_missile(lightning, world.actor->player.x + 4, world.actor->player.y, clock_ms));
        assert(world.actor->pmode == kModeSC && world.actor->seq.size() == 19);
    }
    std::printf("test_two_hands_blow: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_two_hands_blow: %s\n", error.what());
    return 1;
}
