// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Act 3 opening (a3q0) and Lam Esen's Tome (a3q1) against game.exe's own
// functions (tools/emu/quest_lam_esen_steps.py): Hratli's greeting, join,
// chain, talk, alert, log (with party tome), take, pickup, drop, enter
// (single and 3-player), said (single and 3-player), talk_closed, and
// hand-in credit/chain. No game data.
//   test_quest_lam_esen_steps CASES   d2d's answers, to diff with the oracle's
#include <act1/chain.hpp>
#include <act3/blackened_temple.hpp>
#include <act3/blade.hpp>
#include <act3/guardian.hpp>
#include <act3/hratli.hpp>
#include <act3/khalim.hpp>
#include <act3/lam_esen.hpp>
#include <d2s_items.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <world.hpp>

#include <array>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;
using Hratli = d2d::rules::HratliGreeting;
using LamEsen = d2d::rules::LamEsenQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {

constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_lam_esen_steps_cases.inc"
};

Numbers msg_row(const std::vector<d2d::rules::QuestMsg>& msgs) {
    Numbers out{ static_cast<long long>(msgs.size()) };
    for (const auto& msg : msgs) {
        out.push_back(msg.string);
        out.push_back(msg.greet ? 1 : 0);
    }
    return out;
}

bool in_act3_level(int level_id) { return level_id >= 75 && level_id <= 102; }

Numbers init() {
    LamEsen tome;
    d2d::test::QuestParty party(LamEsen::kQuest, { ids::kKurastDocks, ids::kKurastDocks, ids::kKurastDocks });
    auto& world = party.world;
    world.khalim.open = world.blade.open = world.lam_esen.open = false;
    world.temple.open = false;
    world.guardian.open = true;
    world.guardian.state = 0;
    world.act3_chain();
    return {
        tome.state,
        tome.log,
        4,
        world.guardian.state == 1 ? d2d::rules::BlackenedTempleQuest::kQuest - 2 : 0,
        LamEsen::kQuest,
        Hratli::kQuest,
        0,
    };
}

Numbers chain(int state, bool is_open) {
    d2d::test::QuestParty party(LamEsen::kQuest, { ids::kKurastDocks, ids::kKurastDocks, ids::kKurastDocks });
    auto& world = party.world;
    world.khalim.open = world.blade.open = false;
    world.lam_esen.open = is_open;
    world.lam_esen.state = state;
    world.temple.open = false;
    world.guardian.open = true;
    world.guardian.state = 0;
    world.act3_chain();
    return { world.lam_esen.state, world.guardian.state == 1 ? 1 : 0 };
}

Numbers told(std::span<const int> fields) {
    d2d::test::QuestParty party(LamEsen::kQuest, { ids::kKurastDocks, ids::kKurastDocks, ids::kKurastDocks });
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[idx], -1);
    party.world.lam_esen.open = true;
    party.world.lam_esen.state = 1;
    party.world.act3_said(LamEsen::kAlkor, LamEsen::kInit);
    return { party.word(0), party.word(1), party.word(2) };
}

Numbers crowd(std::span<const int> fields) {
    d2d::test::QuestParty party(LamEsen::kQuest, { ids::kKurastDocks, ids::kKurastDocks, ids::kKurastDocks });
    for (std::size_t idx = 0; idx < 3; ++idx) party.set(idx, fields[4 + idx], -1);
    party.world.lam_esen.open = true;
    party.world.lam_esen.state = fields[2];
    party.world.lam_esen.log = fields[3];
    Level from_lvl{};
    Level into_lvl{};
    from_lvl.id = fields[0];
    into_lvl.id = fields[1];
    party.world.act3_enter(from_lvl, into_lvl);
    return { party.world.lam_esen.state, party.world.lam_esen.log, party.word(0), party.word(1), party.word(2) };
}

Numbers handin(std::span<const int> fields) {
    const std::array<int, 3> level_ids{ fields[3], fields[5], fields[7] };
    d2d::test::QuestParty party(LamEsen::kQuest, level_ids);
    auto& world = party.world;
    for (std::size_t idx = 0; idx < 3; ++idx) {
        party.set(idx, fields[2 + 2 * idx], -1);
        party.players[idx]->character.stats.values[d2d::d2s::kStatPts] = 0;
    }
    world.lam_esen.open = fields[1] != 0;
    world.lam_esen.state = 4;
    world.lam_esen.log = 2;
    world.lam_esen.first = true;
    if (fields[0] != 0) {
        d2d::d2s::Item book;
        book.code = LamEsen::kTome;
        book.identified = true;
        book.id = 42;
        party.players[0]->character.items.push_back(std::move(book));
    }
    world.act3_said(LamEsen::kAlkor, LamEsen::kSuccess);
    Numbers out{
        world.lam_esen.state,
        d2d::rules::quest::bit(world.game_bits, LamEsen::kQuest, 13) ? 1 : 0,
    };
    for (std::size_t idx = 0; idx < 3; ++idx) {
        out.push_back(party.players[idx]->character.stats.values[d2d::d2s::kStatPts]);
        out.push_back(party.word(idx));
    }
    return out;
}

Numbers answer(const std::string& kind, std::span<const int> fields) {
    const auto want = [&](std::size_t count) {
        if (fields.size() != count) throw std::invalid_argument("a case of " + kind);
    };
    if (kind == "init") { want(0); return init(); }
    if (kind == "block") {
        want(1);
        if (fields[0] < 0 || fields[0] >= int(std::size(LamEsen::kBlocks)))
            throw std::invalid_argument("block index out of range: " + std::to_string(fields[0]));
        return d2d::test::block_row(LamEsen::kBlocks, fields[0]);
    }
    if (kind == "chain") { want(2); return chain(fields[0], fields[1] != 0); }
    if (kind == "told") { want(3); return told(fields); }
    if (kind == "crowd") { want(7); return crowd(fields); }
    if (kind == "handin") { want(8); return handin(fields); }

    d2d::rules::QuestBits bits{};
    d2d::rules::QuestBits game_bits{};
    if (kind == "hratli_talk") {
        want(3);
        d2d::test::set_quest_word(bits, Hratli::kQuest, fields[2]);
        return msg_row(Hratli::talk(bits, fields[0], fields[1]));
    }
    if (kind == "hratli_alert") {
        want(2);
        d2d::test::set_quest_word(bits, Hratli::kQuest, fields[1]);
        return { Hratli::alert(bits, fields[0]) ? 1 : 0 };
    }
    if (kind == "hratli_said") {
        want(3);
        d2d::test::set_quest_word(bits, Hratli::kQuest, fields[2]);
        Hratli::said(bits, game_bits, fields[0], fields[1]);
        return {
            d2d::test::quest_word(bits, Hratli::kQuest),
            d2d::rules::quest::bit(game_bits, Hratli::kQuest, 13) ? 1 : 0,
        };
    }
    if (kind == "hratli_join") {
        want(1);
        d2d::test::set_quest_word(bits, Hratli::kQuest, fields[0]);
        Hratli::join(bits, game_bits);
        return { d2d::rules::quest::bit(game_bits, Hratli::kQuest, 13) ? 1 : 0 };
    }

    LamEsen tome;
    constexpr int kLead = 1;
    if (kind == "join") {
        want(2);
        d2d::test::set_quest_word(bits, LamEsen::kQuest, fields[0]);
        tome.join(bits, game_bits, fields[1] != 0, kLead);
        return {
            tome.state, tome.log, tome.holders, tome.stand_taken ? 1 : 0, tome.held ? 1 : 0,
            tome.holders_list.has(kLead) ? 1 : 0,
            d2d::rules::quest::bit(game_bits, LamEsen::kQuest, 13) ? 1 : 0,
        };
    }
    if (kind == "talk") {
        want(6);
        d2d::test::set_quest_word(bits, LamEsen::kQuest, fields[1]);
        tome.state = fields[2];
        tome.open = fields[3] != 0;
        if (fields[5] != 0) tome.rewarded.add(kLead);
        return msg_row(tome.talk(bits, fields[0], fields[4] != 0, kLead));
    }
    if (kind == "alert") {
        want(4);
        d2d::test::set_quest_word(bits, LamEsen::kQuest, fields[1]);
        tome.state = fields[2];
        return { tome.alert(bits, fields[0], fields[3] != 0) ? 1 : 0 };
    }
    if (kind == "log") {
        want(10);
        d2d::test::QuestParty party(LamEsen::kQuest, { fields[9], fields[9], fields[9] });
        auto& world = party.world;
        auto& lead = *party.players[0];
        d2d::test::set_quest_word(lead.character.header.quests[0], 0xf, fields[0]);
        d2d::test::set_quest_word(lead.character.header.quests[0], LamEsen::kQuest, fields[1]);
        world.lam_esen.state = fields[2];
        world.lam_esen.open = fields[3] != 0;
        world.lam_esen.held = fields[6] != 0;
        world.lam_esen.holders = fields[7];
        world.fight.remote_monsters = fields[8] == 0;
        if (fields[4] != 0) {
            d2d::d2s::Item book;
            book.code = LamEsen::kTome;
            book.identified = true;
            book.id = 42;
            lead.character.items.push_back(std::move(book));
        }
        if (fields[5] != 0) {
            lead.party = 1;
            party.players[1]->party = 1;
            d2d::d2s::Item partner_book;
            partner_book.code = LamEsen::kTome;
            partner_book.identified = true;
            partner_book.id = 43;
            party.players[1]->character.items.push_back(std::move(partner_book));
        }
        d2d::rules::QuestLogStates log_states{};
        world.act3_log(log_states, lead.character.header.quests[0]);
        return { log_states[LamEsen::kQuest] };
    }
    if (kind == "take") {
        want(5);
        tome.open = fields[0] != 0;
        tome.stand_taken = fields[1] == 2;
        d2d::test::set_quest_word(bits, LamEsen::kQuest, fields[2]);
        tome.state = fields[3];
        tome.log = fields[4];
        const bool dropped = tome.take(bits);
        return {
            dropped ? 1 : 0, tome.stand_taken ? 1 : 0, tome.held ? 1 : 0, tome.holders,
            tome.state, tome.log, tome.news ? 1 : 0,
        };
    }
    if (kind == "pickup") {
        want(1);
        tome.open = fields[0] != 0;
        tome.state = 1;
        tome.log = 0;
        tome.picked_up(kLead);
        return { tome.state, tome.log, tome.news ? 1 : 0, tome.holders_list.has(kLead) ? 1 : 0 };
    }
    if (kind == "drop") {
        want(2);
        tome.open = fields[0] != 0;
        tome.state = 4;
        tome.log = 2;
        if (fields[1] != 0) tome.holders_list.add(kLead);
        tome.dropped(kLead);
        return { tome.state, tome.log, tome.news ? 1 : 0, tome.holders_list.has(kLead) ? 1 : 0 };
    }
    if (kind == "enter") {
        want(7);
        d2d::test::set_quest_word(bits, LamEsen::kQuest, fields[2]);
        tome.state = fields[3];
        tome.log = fields[4];
        tome.open = fields[5] != 0;
        if (fields[6] != 0) tome.rewarded.add(kLead);
        tome.enter(bits, fields[0], fields[1], kLead);
        return {
            tome.state, tome.log, tome.news ? 1 : 0, tome.rewarded.has(kLead) ? 1 : 0,
            d2d::test::quest_word(bits, LamEsen::kQuest),
        };
    }
    if (kind == "said") {
        want(9);
        d2d::test::set_quest_word(bits, LamEsen::kQuest, fields[2]);
        tome.state = fields[3];
        tome.log = fields[4];
        tome.open = fields[5] != 0;
        tome.first = fields[7] != 0;
        const auto heard = tome.said(bits, game_bits, fields[0], fields[1], fields[6] != 0, in_act3_level(fields[8]), kLead);
        return {
            tome.state, tome.log, heard.takes_tome ? 1 : 0, heard.stat_points,
            tome.first ? 1 : 0, tome.rewarded.has(kLead) ? 1 : 0, heard.chain ? 1 : 0,
            d2d::rules::quest::bit(game_bits, LamEsen::kQuest, 13) ? 1 : 0,
            d2d::test::quest_word(bits, LamEsen::kQuest),
        };
    }
    if (kind == "closed") {
        want(4);
        tome.flourish = fields[2] != 0;
        tome.flourish_player = fields[3] != 0 ? kLead : kLead + 99;
        const bool played = tome.talk_closed(fields[0], kLead, fields[1]);
        return { played ? 1 : 0, tome.flourish ? 1 : 0 };
    }
    throw std::invalid_argument("an unknown case kind: " + kind);
}

// Handing in the Tome chains only from Lam Esen's downstream step (FUN_005b7cd0):
// Khalim's Will and the Blade stay at 0, and the Guardian advances to 1.
void check_tome_chain() {
    d2d::test::QuestParty party(LamEsen::kQuest, { ids::kKurastDocks, ids::kKurastDocks, ids::kKurastDocks });
    auto& world = party.world;
    world.khalim.open = true;
    world.khalim.state = 0;
    world.blade.open = true;
    world.blade.state = 0;
    world.temple.open = true;
    world.temple.state = 7;
    world.guardian.open = true;
    world.guardian.state = 0;
    world.lam_esen.open = true;
    world.lam_esen.state = 4;
    world.lam_esen.first = true;
    d2d::d2s::Item book;
    book.code = LamEsen::kTome;
    book.identified = true;
    book.id = 77;
    party.players[0]->character.items.push_back(std::move(book));
    world.act3_said(LamEsen::kAlkor, LamEsen::kSuccess);
    if (world.lam_esen.state != 5 || world.khalim.state != 0 || world.blade.state != 0 || world.guardian.state != 1)
        throw std::runtime_error("Lam Esen hand-in chain touched Khalim/Blade or missed Guardian");
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc <= 1) check_tome_chain();
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_lam_esen_steps: %s\n", error.what());
    return 1;
}
