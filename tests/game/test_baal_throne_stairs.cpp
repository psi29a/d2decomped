// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d BaalThrone (FUN_005ef320, MonAI 134), BaalToStairs
// (FUN_005ef620 / FUN_005ef5e0, MonAI 138), and MonAI search types:
// - BaalThrone: wait clamped to frame + 1 (FUN_005416b0), Skill1 <= 0 / null
//   target / self aurastate / target auratargetstate early exits leaving seed
//   untouched, SuperUnique 61+wave lookup guard before Baal Corpse Explode,
//   wave spawn 61+n and morph to baalcrabstairs after wave 5.
// - BaalToStairs: near-room search over object 563 using unit_range
//   (FUN_006416d0) for both <= 25 range and < aip1 entry, plus search type 1.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <npc.hpp>
#include <outdoor.hpp>
#include <quests_act5.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct BaalCase {
    int kind;
    int p0;
    int p1;
    int p2;
    int p3;
    int p4;
    int p5;
    int p6;
    int p7;
    int p8;
    int p9;
    int p10;
    std::uint32_t seed_lo;
    std::uint32_t seed_hi;
    int want_act;
    int want_val;
    int want_state;
    int want_state2;
    int want_state3;
    int want_taunt;
    std::uint32_t want_seed_lo;
    std::uint32_t want_seed_hi;
    const char* name;
};

constexpr BaalCase kCases[] = {
#include "../baal_throne_stairs_cases.inc"
};

constexpr int kKindThrone = 0;

constexpr int kActNone = 0;
constexpr int kActIdle = 1;
constexpr int kActCast = 2;
constexpr int kActWave = 3;
constexpr int kActLeave = 4;
constexpr int kActEnter = 5;
constexpr int kActWalk = 6;

constexpr int kBaalThroneRow = 0x21F;
constexpr int kBaalStairsRow = 0x220;
constexpr int kFriendRow = 0x221;
constexpr int kRowLimit = 0x230;

constexpr int kSkillDecrepify = 87;
constexpr int kSkillBaalCe = 285;
constexpr int kSkillBaalWave = 286;
constexpr int kBaseFrame = 1000;
constexpr std::uint32_t kNowMs = std::uint32_t(kBaseFrame) * 40u;
constexpr int kOriginX = 50;
constexpr int kOriginY = 50;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

Level make_open_level(int level_id) {
    Level level;
    level.id = level_id;
    level.ds1 = d2d::ds1::Map(50, 50, 1, 1);
    level.walk.assign(std::size_t(50 * 5 * 50 * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 50, .height = 50 });
    return level;
}

d2d::test::TestData make_fixture(int baal_size, int skill1_id, int aip1, bool su_missing, bool su_bad_cls) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.mon_bin.resize(kRowLimit);
    for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& decrep = fixture.skill(kSkillDecrepify, "Decrepify");
    decrep.aurastate = "self_aura_test";
    decrep.auratarget = "decrepify";
    decrep.srvdofunc = d2d::rules::ServerDoFunction::kCurse;

    fixture.skill(kSkillBaalCe, "Baal Corpse Explode").srvdofunc = d2d::rules::ServerDoFunction::kBaalCorpseExplode;
    fixture.skill(kSkillBaalWave, "Baal Spawn Monsters");
    data.mon_seqs["S3"] = { { "S3", 0, 1 } };

    auto& throne_type = fixture.monster(kBaalThroneRow, "baalthrone");
    throne_type.ai_name = "BaalThrone";
    throne_type.size = baal_size;
    throne_type.can_walk = true;
    throne_type.velocity = 4;
    throne_type.diff[0].aidist = 80;
    throne_type.diff[0].aip = { aip1, 0, 0, 0, 0, 0, 0, 0 };
    if (skill1_id == kSkillDecrepify) throne_type.skill[0] = "Decrepify";
    else if (skill1_id > 0) throne_type.skill[0] = "UnknownSkill";
    throne_type.sk_mode[0] = "S3";
    data.mon_npc[kBaalThroneRow].shape = UnitShape::monster(baal_size, false, false, false);

    auto& stairs_type = fixture.monster(kBaalStairsRow, "baalcrabstairs");
    stairs_type.ai_name = "BaalToStairs";
    stairs_type.size = baal_size;
    stairs_type.can_walk = true;
    stairs_type.velocity = 4;
    stairs_type.diff[0].aidist = 80;
    stairs_type.diff[0].aip = { aip1, 0, 0, 0, 0, 0, 0, 0 };
    data.mon_npc[kBaalStairsRow].shape = UnitShape::monster(baal_size, false, false, false);

    auto& friend_type = fixture.monster(kFriendRow, "wave_friend");
    friend_type.size = 1;
    friend_type.can_walk = true;
    data.mon_npc[kFriendRow].shape = UnitShape::monster(1, false, false, false);

    const std::size_t su_count = su_missing ? 61u : 66u;
    data.superuniques.resize(su_count);
    if (!su_missing) {
        for (std::size_t su_idx = 61; su_idx <= 65; ++su_idx) {
            data.superuniques[su_idx].name = "subject";
            data.superuniques[su_idx].type = su_bad_cls ? -1 : kFriendRow;
        }
    }
    return fixture;
}

std::vector<Foe> make_player_foes(int sub_x, int sub_y, bool has_target_state = false) {
    std::vector<Foe> foes(1);
    foes[0].id = -2;
    foes[0].x = subtile_center(sub_x);
    foes[0].y = subtile_center(sub_y);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].threat = 14;
    if (has_target_state) foes[0].states.push_back("decrepify");
    return foes;
}

void run_throne_case(const BaalCase& row) {
    const int others = row.p0;
    const int waves = row.p1;
    const int flags = row.p2;
    const int next_frame = row.p3;
    const int skill1 = row.p4;
    const int aip1 = row.p5;
    const bool has_target = row.p6 != 0;
    const bool self_state = row.p7 != 0;
    const bool target_state = row.p8 != 0;
    const bool su_missing = row.p9 != 0;
    const bool su_bad_cls = row.p10 != 0;

    d2d::test::TestData fixture = make_fixture(3, skill1, aip1, su_missing, su_bad_cls);
    auto& data = fixture.data;
    const Level level = make_open_level(d2d::rules::level_ids::kThroneOfDestruction);
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };

    std::vector<Monster> pack;
    Monster baal = make_monster(data, kBaalThroneRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
    baal.id = 1;
    baal.aware = true;
    baal.ai_state = waves;
    baal.ai_state2 = flags;
    baal.ai_state3 = next_frame;
    baal.seed.low = row.seed_lo;
    baal.seed.high = row.seed_hi;
    if (self_state) baal.self_state = { kSkillDecrepify, 1, kNowMs + 4000u };
    pack.push_back(std::move(baal));
    if (others) {
        Monster ally = make_monster(data, kFriendRow, subtile_center(kOriginX + 5), subtile_center(kOriginY), spawn, 0);
        ally.id = 2;
        ally.align = 0;
        pack.push_back(std::move(ally));
    }

    std::vector<Foe> foes = make_player_foes(kOriginX + 5, kOriginY, target_state);
    if (!has_target) foes[0].alive = false;
    monster_update(data, level, pack[0], foes, loop_rng, kNowMs, 0.04f, crowd, shots, pack);

    const auto& after = pack[0];
    int got_act = kActNone;
    int got_val = 0;
    if (after.baal_leaves) {
        got_act = kActLeave;
        got_val = int((after.next_act - kNowMs) / 40u);
    } else if (after.baal_wave >= 0) {
        got_act = kActWave;
        got_val = after.baal_wave;
    } else if (after.mode == "S3") {
        got_act = kActCast;
        got_val = after.skill;
    } else if (after.next_act > kNowMs) {
        got_act = kActIdle;
        got_val = int((after.next_act - kNowMs) / 40u);
    }

    if (got_act != row.want_act || got_val != row.want_val
        || after.ai_state != row.want_state || after.ai_state2 != row.want_state2
        || after.ai_state3 != row.want_state3 || int(after.taunt_sound) != row.want_taunt
        || after.seed.low != row.want_seed_lo || after.seed.high != row.want_seed_hi) {
        std::fprintf(stderr, "FAIL %s: act=%d(%d) state=%d,%d,%d taunt=%d seed=%08x/%08x want act=%d(%d) state=%d,%d,%d taunt=%d seed=%08x/%08x\n",
                     row.name, got_act, got_val, after.ai_state, after.ai_state2, after.ai_state3,
                     int(after.taunt_sound), after.seed.low, after.seed.high,
                     row.want_act, row.want_val, row.want_state, row.want_state2, row.want_state3,
                     row.want_taunt, row.want_seed_lo, row.want_seed_hi);
        assert(false);
    }
}

void run_stairs_case(const BaalCase& row) {
    const int unit_type = row.p0;
    const int obj_id = row.p1;
    const int baal_size = row.p2;
    const int portal_size = row.p3;
    const int dx = row.p4;
    const int dy = row.p5;
    const int aip1 = row.p6;
    const bool has_portal = row.p7 != 0;

    d2d::test::TestData fixture = make_fixture(baal_size, 0, aip1, false, false);
    auto& data = fixture.data;
    Level level = make_open_level(d2d::rules::level_ids::kThroneOfDestruction);
    if (has_portal && unit_type == 2) {
        Npc portal;
        portal.object_id = obj_id;
        portal.x = subtile_center(kOriginX + dx);
        portal.y = subtile_center(kOriginY + dy);
        portal.size_x = portal_size;
        portal.size_y = portal_size;
        level.npcs.push_back(std::move(portal));
    }

    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };

    std::vector<Monster> pack;
    Monster baal = make_monster(data, kBaalStairsRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
    baal.id = 1;
    baal.aware = true;
    baal.seed.low = row.seed_lo;
    baal.seed.high = row.seed_hi;
    pack.push_back(std::move(baal));

    std::vector<Foe> foes = make_player_foes(kOriginX + 5, kOriginY);
    monster_update(data, level, pack[0], foes, loop_rng, kNowMs, 0.04f, crowd, shots, pack);

    const auto& after = pack[0];
    int got_act = kActNone;
    int got_val = 0;
    if (after.baal_in && after.gone) {
        got_act = kActEnter;
    } else if (after.mode == "WL") {
        got_act = kActWalk;
        got_val = after.path_type;
    } else if (after.next_act > kNowMs) {
        got_act = kActIdle;
        got_val = int((after.next_act - kNowMs) / 40u);
    }

    if (got_act != row.want_act || got_val != row.want_val
        || after.ai_state != row.want_state || after.ai_state2 != row.want_state2
        || after.ai_state3 != row.want_state3 || int(after.taunt_sound) != row.want_taunt
        || after.seed.low != row.want_seed_lo || after.seed.high != row.want_seed_hi) {
        std::fprintf(stderr, "FAIL %s: act=%d(%d) state=%d,%d,%d taunt=%d seed=%08x/%08x want act=%d(%d) state=%d,%d,%d taunt=%d seed=%08x/%08x\n",
                     row.name, got_act, got_val, after.ai_state, after.ai_state2, after.ai_state3,
                     int(after.taunt_sound), after.seed.low, after.seed.high,
                     row.want_act, row.want_val, row.want_state, row.want_state2, row.want_state3,
                     row.want_taunt, row.want_seed_lo, row.want_seed_hi);
        assert(false);
    }
}

void run_extra_checks() {
    // 1) MonAI search types (0x73ca18).
    const int wussie_search = search_type("Wussie", 0);
    const int throne_search = search_type("BaalThrone", 0);
    const int stairs_search = search_type("BaalToStairs", 0);
    assert(wussie_search == 2);
    assert(throne_search == 2);
    assert(stairs_search == 1);

    // 2) BaalToStairs with no target runs search-type-1 miss path (does not enter portal).
    {
        d2d::test::TestData fixture = make_fixture(3, 0, 6, false, false);
        auto& data = fixture.data;
        Level level = make_open_level(d2d::rules::level_ids::kThroneOfDestruction);
        Npc portal;
        portal.object_id = d2d::rules::EveQuest::kChamberPortal;
        portal.x = subtile_center(kOriginX + 2);
        portal.y = subtile_center(kOriginY);
        portal.size_x = 4;
        level.npcs.push_back(std::move(portal));

        const Crowd crowd;
        std::vector<Missile> shots;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Monster> pack;
        Monster baal = make_monster(data, kBaalStairsRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        baal.id = 1;
        pack.push_back(std::move(baal));
        std::vector<Foe> dead_foes = make_player_foes(kOriginX + 5, kOriginY);
        dead_foes[0].alive = false;
        monster_update(data, level, pack[0], dead_foes, loop_rng, kNowMs, 0.04f, crowd, shots, pack);
        assert(!pack[0].baal_in && !pack[0].gone);
    }

    // 3) BaalToStairs ignores object 563 in a non-adjacent room even when unit_range <= 25.
    {
        d2d::test::TestData fixture = make_fixture(3, 0, 6, false, false);
        auto& data = fixture.data;
        Level split;
        split.id = d2d::rules::level_ids::kThroneOfDestruction;
        split.ds1 = d2d::ds1::Map(50, 25, 1, 1);
        split.walk.assign(std::size_t(50 * 5 * 25 * 5), 0);
        split.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 });
        split.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 26, .y = 0, .width = 20, .height = 20 });
        // Room 0 ends at tile 20 (subtile 99); Room 1 starts at tile 26 (subtile 130), gap = 6 tiles.
        // Baal (size 3) at (99, 50) vs portal (size 12) at (130, 50): unit_range(31, 0, 3, 12) = 24 <= 25.
        Npc portal;
        portal.object_id = d2d::rules::EveQuest::kChamberPortal;
        portal.x = subtile_center(130);
        portal.y = subtile_center(50);
        portal.size_x = 12;
        split.npcs.push_back(portal);

        const Crowd crowd;
        std::vector<Missile> shots;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Monster> pack;
        Monster baal = make_monster(data, kBaalStairsRow, subtile_center(99), subtile_center(50), spawn, 0);
        baal.id = 1;
        baal.aware = true;
        pack.push_back(std::move(baal));
        std::vector<Foe> foes = make_player_foes(98, 50);
        monster_update(data, split, pack[0], foes, loop_rng, kNowMs, 0.04f, crowd, shots, pack);
        assert(!pack[0].baal_in && pack[0].mode != "WL" && pack[0].next_act == kNowMs + 25u * 40u);

        // Control: identical geometry (dx = -31, size 12, unit_range = 24 <= 25) inside Room 0 walks.
        split.npcs.clear();
        portal.x = subtile_center(68);
        split.npcs.push_back(std::move(portal));
        pack[0].mode = "NU";
        pack[0].next_act = kNowMs;
        monster_update(data, split, pack[0], foes, loop_rng, kNowMs, 0.04f, crowd, shots, pack);
        assert(pack[0].mode == "WL" && pack[0].path_type == 7);
    }

    // 4) BaalToStairs falls back to monster.chamber_portal when level.npcs has no object 563.
    {
        d2d::test::TestData fixture = make_fixture(3, 0, 6, false, false);
        auto& data = fixture.data;
        const Level level = make_open_level(d2d::rules::level_ids::kThroneOfDestruction);
        const Crowd crowd;
        std::vector<Missile> shots;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Monster> pack;
        Monster baal = make_monster(data, kBaalStairsRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
        baal.id = 1;
        baal.aware = true;
        baal.chamber_portal = std::pair{ kOriginX + 4, kOriginY };
        pack.push_back(std::move(baal));
        std::vector<Foe> foes = make_player_foes(kOriginX + 5, kOriginY);
        monster_update(data, level, pack[0], foes, loop_rng, kNowMs, 0.04f, crowd, shots, pack);
        assert(pack[0].baal_in && pack[0].gone);
    }

    // 5) BaalThrone aurastate blocks cast while active (curse, self_state, frenzy, states) and allows once expired.
    for (int slot = 0; slot < 4; ++slot) {
        for (int active = 1; active >= 0; --active) {
            d2d::test::TestData fixture = make_fixture(3, kSkillDecrepify, 100, false, false);
            auto& data = fixture.data;
            const Level level = make_open_level(d2d::rules::level_ids::kThroneOfDestruction);
            const Crowd crowd;
            std::vector<Missile> shots;
            d2d::rules::Rng spawn{ 0x5eed };
            d2d::rules::Rng loop_rng{ 7 };
            std::vector<Monster> pack;
            Monster baal = make_monster(data, kBaalThroneRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            baal.id = 1;
            baal.aware = true;
            const std::uint32_t until = active ? kNowMs + 4000u : kNowMs;
            const Monster::SkillState held{ kSkillDecrepify, 1, until };
            if (slot == 0) baal.curse = held;
            else if (slot == 1) baal.self_state = held;
            else if (slot == 2) baal.frenzy = held;
            else baal.states.push_back(held);
            const std::uint32_t start_seed = baal.seed.low;
            pack.push_back(std::move(baal));
            Monster ally = make_monster(data, kFriendRow, subtile_center(kOriginX + 5), subtile_center(kOriginY), spawn, 0);
            ally.id = 2;
            ally.align = 0;
            pack.push_back(std::move(ally));
            std::vector<Foe> foes = make_player_foes(kOriginX + 5, kOriginY);
            monster_update(data, level, pack[0], foes, loop_rng, kNowMs, 0.04f, crowd, shots, pack);
            if (active) {
                assert(pack[0].mode == "NU" && pack[0].next_act == kNowMs + 10u * 40u && pack[0].seed.low == start_seed);
            } else {
                assert(pack[0].mode == "S3" && pack[0].skill == kSkillDecrepify);
            }
        }
    }
}

}  // namespace

int main() try {
    int throne_count = 0;
    int stairs_count = 0;
    for (const auto& row : kCases) {
        if (row.kind == kKindThrone) {
            run_throne_case(row);
            ++throne_count;
        } else {
            run_stairs_case(row);
            ++stairs_count;
        }
    }
    run_extra_checks();
    std::printf("test_baal_throne_stairs: ok (%d throne + %d stairs oracle cases + 5 behavioral checks)\n",
                throne_count, stairs_count);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_baal_throne_stairs: %s\n", error.what());
    return 1;
}
