// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Two players trading in the World (world/player_trade.cpp, PLAYER/PlrTrade.cpp): asking, the window, the offers,
// the accepts and what takes them back, completing, and every way it ends. Whatever happens, no item and no gold is
// made or lost: `Whole` is checked after each. Made-up data; a save mid-trade is written with the game's MPQs too.
#include "../test_data.hpp"

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <quests.hpp>
#include <quests_act3.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <state_hash.hpp>
#include <world.hpp>
#include <world_trade.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>
#include <utility>
#include <variant>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;
using State = PlayerTrade::State;
using Button = cmd::TradeButton;
namespace item_location = d2d::d2s::item_location;
namespace item_panel = d2d::d2s::item_panel;

namespace {

constexpr int kScrollSkill = 5;

// A town, a level beside it, and items of one cell (gem), 2x2 (big), a quest item, a Cube and a belt.
d2d::test::TestData tables() {
    d2d::test::TestData made;
    auto& town = made.data.town;
    town.id = d2d::rules::level_ids::kRogueEncampment;
    town.ds1 = d2d::ds1::Map(32, 32, 1, 1);
    town.walk.assign(160 * 160, 0);
    town.start = { 8.f, 8.f };
    auto& rules = made.data.rules;
    for (const char* code : { "gem", "big", "qst", "box", "blt", "pot" }) { rules.item_info[code]; rules.item_base[code]; }
    rules.item_info["big"].width = rules.item_info["big"].height = 2;
    rules.item_base["qst"].quest = 1;
    rules.item_base["box"].quest = 10;
    rules.item_base["gem"].stackable = true;
    for (auto* grid : { &made.data.trade_layout[1], &made.data.inv_layout[0], &made.data.stash_layout[0], &made.data.cube_layout }) {
        grid->cols = 10;
        grid->rows = 4;
    }
    made.skill(kScrollSkill, "Read").srvdofunc = d2d::rules::ServerDoFunction::kBookOrScroll;
    return made;
}

// A level 10 character with `gold`, room for 100,000.
Character character_named(const char* name, int gold) {
    Character character;
    character.name = name;
    character.header.name = name;
    character.stats.values[d2d::d2s::kLevel] = 10;
    character.stats.values[d2d::d2s::kGold] = gold;
    character.stats.values[d2d::d2s::kLife] = character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    return character;
}

// Two players side by side in town, the second a LAN joiner.
struct Game {
    World world;
    std::uint32_t now = 100000;
    World::Player* one;
    World::Player* two;

    explicit Game(const GameData& data) : world(&data, -1, -1) {
        world.now = now;
        world.enter(character_named("One", 5000));
        two = &world.join(character_named("Two", 300), true);
        one = &world.lead();
        world.act_as(*one);
        give(*one, "gem", 0, 0);
        give(*one, "big", 2, 0);
        give(*two, "gem", 0, 0);
        give(*two, "pot", 1, 0);
    }
    // A new item in the player's bags: its id.
    int give(World::Player& player, const char* code, int column, int row) {
        auto& item = player.character.items.emplace_back();
        item.id = world.loot.next_id++;
        item.code = code;
        item.panel = item_panel::kInventory;
        item.column = column;
        item.row = row;
        return item.id;
    }
    void send(World::Player& player, const Command& command) {
        world.act_as(player);
        world.apply(command, now);
    }
    void press(World::Player& player, Button::Kind kind, std::uint32_t value = 0) { send(player, Button{ kind, value }); }
    void accept(World::Player& player) { press(player, Button::accept, player.trade.revision); }
    void tick(int count = 1) {
        for (; count > 0; --count) { world.tick({}, now + kTickMs, now); now += kTickMs; }
    }
    void open() {
        send(*one, cmd::TradeWith{ two->id });
        assert(one->trade.state == State::asking && two->trade.state == State::asked);
        press(*two, Button::answer);
        assert(one->trade.state == State::open && two->trade.state == State::open);
    }
    // The player's bag item `id` onto their side of the window.
    void offer(World::Player& player, int id, int column = 0) {
        send(player, cmd::ToCursor{ id });
        assert(player.held && player.held->id == id);
        send(player, cmd::ToGrid{ item_panel::kTrade, column, 0 });
        assert(!player.held);
    }
};

const d2d::d2s::Item* item_of(const World::Player& player, int id) {
    const auto found = std::ranges::find(player.character.items, id, &d2d::d2s::Item::id);
    return found == player.character.items.end() ? nullptr : &*found;
}

// Every item id in the game (bags, hands, floor) and all the gold.
struct Whole {
    std::vector<int> items;
    std::int64_t gold = 0;
    explicit Whole(const World& world) {
        for (const auto& player : world.players) {
            for (const auto& item : player->character.items) items.push_back(item.id);
            if (player->held) items.push_back(player->held->id);
            gold += player->character.stats.values[d2d::d2s::kGold];
        }
        for (const auto& lying : world.loot.ground) items.push_back(lying.id);
        std::ranges::sort(items);
    }
    bool operator==(const Whole&) const = default;
};

// Where a player's items lie: id, page, column, row.
std::vector<std::array<int, 4>> places(const World::Player& player) {
    std::vector<std::array<int, 4>> out;
    for (const auto& item : player.character.items) out.push_back({ item.id, item.panel, item.column, item.row });
    std::ranges::sort(out);
    return out;
}

// The last trade line a player was sent, and none kept: 0 none.
int line(World::Player& player) {
    int event = 0;
    for (const auto& told : std::exchange(player.events, {}))
        if (const auto* message = std::get_if<ev::Message>(&told); message && message->kind == ev::Message::trade) event = message->sub;
    return event;
}

// Neither player is in a trade, and nothing of one is left.
bool over(const Game& game) {
    return std::ranges::all_of(game.world.players, [](const auto& player) {
        return !player->trade.on() && !player->trade.backup && player->trade.gold == 0 && player->trade.with == -1
            && std::ranges::none_of(player->character.items, [](const auto& item) { return item.panel == item_panel::kTrade; });
    });
}

// The request (FUN_00566e60): who may ask whom, and what a refusal says.
void asking(const GameData& data) {
    Game game(data);
    auto& [world, now, one, two] = game;
    int told = 0;                                                // the last trade line, read once
    game.send(*one, cmd::TradeWith{ 99 });                       // no such player, and not oneself
    game.send(*one, cmd::TradeWith{ one->id });
    assert(over(game));
    two->storage_open = true;                                    // busy: a line, one a second at most
    game.send(*one, cmd::TradeWith{ two->id });
    told = line(*one);
    assert(over(game) && told == 8);
    game.send(*one, cmd::TradeWith{ two->id });
    told = line(*one);
    assert(told == 0);
    now += 1001;
    game.send(*one, cmd::TradeWith{ two->id });
    told = line(*one);
    assert(told == 8);
    two->storage_open = false;
    one->storage_open = true;                                    // a busy asker: nothing at all
    now += 1001;
    game.send(*one, cmd::TradeWith{ two->id });
    told = line(*one);
    assert(over(game) && told == 0);
    one->storage_open = false;

    game.press(*two, Button::answer);                            // an answer, an accept, gold with no trade
    game.accept(*two);
    game.press(*two, Button::gold, 100);
    assert(over(game));
    game.send(*one, cmd::TradeWith{ two->id });
    assert(world.player_busy(*one) && world.player_busy(*two));
    game.press(*one, Button::answer);                            // the asker can't answer for the other
    assert(over(game));
    game.send(*one, cmd::TradeWith{ two->id });
    game.press(*two, Button::cancel);                            // declined: neither trades for 5 s
    assert(over(game));
    game.send(*one, cmd::TradeWith{ two->id });
    told = line(*one);
    assert(over(game) && told == 9);
    now += 5000;
    game.open();
    game.press(*one, Button::cancel);
    assert(over(game));

    // Out of town, no; too far, no; farther than 8 subtiles, once walked there.
    now += 5000;
    two->player.x = one->player.x + 11;
    game.send(*one, cmd::TradeWith{ two->id });
    assert(over(game) && one->trade.walk < 0);
    two->player.x = one->player.x + 5;
    game.send(*one, cmd::TradeWith{ two->id });
    assert(over(game) && one->trade.walk == two->id);
    for (int frame = 0; frame < 200 && !one->trade.on(); ++frame) game.tick();
    assert(one->trade.state == State::asking && two->trade.state == State::asked);
    game.press(*one, Button::cancel);
    now += 5000;
    two->player.x = one->player.x + 5;
    game.send(*one, cmd::TradeWith{ two->id });                  // a click elsewhere drops it
    game.send(*one, cmd::Move{ 4.f, 4.f, true });
    game.tick(100);
    assert(over(game));

    // Local co-op's partner shares the host's screen, which shows its first player's trade alone.
    auto& partner = world.join(character_named("Three", 0), false);
    partner.player.x = one->player.x; partner.player.y = one->player.y;
    game.send(*one, cmd::TradeWith{ partner.id });
    game.send(partner, cmd::TradeWith{ one->id });
    assert(over(game) && !partner.trade.on());
}

// The whole of one: items and gold both ways, an accept taken back by each kind of change.
void completing(const GameData& data) {
    Game game(data);
    auto& [world, now, one, two] = game;
    const Whole before(world);
    const int big = one->character.items[1].id, pot = two->character.items[1].id;
    game.open();
    game.offer(*one, big);
    game.offer(*two, pot);
    game.press(*one, Button::gold, 1000);
    game.press(*two, Button::gold, 300);
    assert(one->trade.gold == 1000 && two->trade.gold == 300 && one->character.stats.values[d2d::d2s::kGold] == 5000);
    assert(one->trade.revision == two->trade.revision && one->trade.revision == 5);

    // An accept of an offer that has changed since is dropped.
    const auto seen = two->trade.revision;
    game.press(*one, Button::gold, 1);
    game.press(*two, Button::accept, seen);
    assert(two->trade.state == State::open);
    // A change takes both accepts back: gold, an item in, an item out.
    game.accept(*two);
    assert(two->trade.state == State::accepted && one->trade.state == State::open);
    game.press(*one, Button::gold, 1000);
    assert(two->trade.state == State::open);
    game.accept(*two);
    const int gem = one->character.items[0].id;
    game.offer(*one, gem, 4);
    assert(two->trade.state == State::open);
    game.accept(*two);
    game.press(*one, Button::take_back);
    assert(two->trade.state == State::open);
    // Out again: no accept for 10 s.
    game.send(*one, cmd::ToCursor{ gem });
    assert(one->held && one->trade.locked_until);
    game.send(*one, cmd::ToGrid{ item_panel::kInventory, 0, 0 });
    assert(!one->held);
    game.accept(*two);
    assert(two->trade.state == State::open);
    now += 9999;
    game.accept(*two);
    assert(two->trade.state == State::open);
    now += 1;
    // Nor with an item in the hand.
    game.send(*one, cmd::ToCursor{ gem });
    game.accept(*one);
    assert(one->trade.state == State::open);
    game.send(*one, cmd::ToGrid{ item_panel::kInventory, 0, 0 });
    game.accept(*two);
    // One who has accepted lifts nothing: the try takes it back.
    game.send(*two, cmd::ToCursor{ pot });
    assert(!two->held && two->trade.state == State::open);
    game.accept(*two);
    assert(Whole(world) == before && world.trades_done == 0);
    game.accept(*one);
    assert(over(game) && world.trades_done == 1 && Whole(world) == before);
    assert(item_of(*two, big) && item_of(*two, big)->panel == item_panel::kInventory && !item_of(*one, big));
    assert(item_of(*one, pot) && !item_of(*two, pot));
    assert(one->character.stats.values[d2d::d2s::kGold] == 4300 && two->character.stats.values[d2d::d2s::kGold] == 1000);
    game.accept(*one);                                           // pressed again: nothing to complete
    game.press(*two, Button::cancel);
    assert(Whole(world) == before && item_of(*two, big));
    game.send(*one, cmd::TradeWith{ two->id });                  // 5 s before the next
    const int told = line(*one);
    assert(over(game) && told == 9);
}

// A refused exchange: both have all of it back, the window stays, the offers are empty.
void refusals(const GameData& data) {
    for (const std::string why : { "room", "cap", "quest", "purse" }) {
        Game game(data);
        auto& [world, now, one, two] = game;
        const int big = one->character.items[1].id;
        if (why == "room")
            for (int cell = 2; cell < 40; ++cell) if (cell % 2 == 0) game.give(*two, "gem", cell % 10, cell / 10);
        int given = big;
        if (why == "quest") { given = game.give(*one, "qst", 5, 0); }
        const Whole before(world);
        const auto one_had = places(*one), two_had = places(*two);
        game.open();
        game.offer(*one, given);
        if (why == "quest") game.give(*two, "qst", 5, 2);        // one like it came to them since
        game.press(*one, Button::gold, 200);
        if (why == "cap") two->character.stats.values[d2d::d2s::kGold] = 100000;
        if (why == "purse") one->character.stats.values[d2d::d2s::kGold] = 100;
        const Whole during(world);
        game.accept(*one);
        game.accept(*two);
        assert(one->trade.state == State::open && two->trade.state == State::open && world.trades_done == 0);
        assert(one->trade.gold == 0 && one->trade.revision == two->trade.revision && places(*one) == one_had);
        assert(Whole(world) == during);
        if (why == "room") assert(during == before && places(*two) == two_had);
        game.press(*two, Button::cancel);
        assert(over(game) && Whole(world) == during);
    }
}

// Every way out from every state gives each player back exactly what they had.
void endings(const GameData& data) {
    enum End { by_one, by_two, too_much_gold, death, walked_off, level, disconnect, leader_gone, kEnds };
    Level moor;
    moor.id = d2d::rules::level_ids::kBloodMoor;
    for (int end = 0; end < kEnds; ++end)
        for (int stage = 0; stage < 5; ++stage) {                // asked, opened, offers up, one accepted, one with an item in the hand
            if (end == too_much_gold && stage == 0) continue;    // no gold to offer yet
            Game game(data);
            auto& [world, now, one, two] = game;
            const int big = one->character.items[1].id, pot = two->character.items[1].id;
            const auto one_had = places(*one), two_had = places(*two);
            const Whole before(world);
            if (stage == 0) game.send(*one, cmd::TradeWith{ two->id });
            else game.open();
            if (stage >= 2) { game.offer(*one, big); game.offer(*two, pot); game.press(*one, Button::gold, 50); }
            if (stage == 3) game.accept(*two);
            if (stage == 4) { game.send(*one, cmd::ToCursor{ big }); assert(one->held); }
            std::string left;
            switch (end) {
                case by_one: game.press(*one, Button::cancel); break;
                case by_two: game.press(*two, Button::cancel); break;
                case too_much_gold: game.press(*two, Button::gold, 301); break;
                case death: world.act_as(*two); world.fight.die(now); game.tick(); break;
                case walked_off: two->player.x = one->player.x + 11; game.tick(); break;
                case level: one->on_level = world.level; two->on_level = &moor; world.split_levels = true; world.trades_frame(now); break;
                case disconnect: left = "two"; world.leave(two->id); break;
                case leader_gone: left = "one"; world.leave(one->id); break;
                default: break;
            }
            assert(over(game));
            if (left.empty()) {
                assert(!one->held && !two->held && places(*one) == one_had && places(*two) == two_had);
                assert(Whole(world).items == before.items);
                if (end != death) assert(Whole(world).gold == before.gold);
            } else {
                assert(world.players.size() == 1);
                const auto& kept = *world.players.front();
                assert(!kept.held && places(kept) == (left == "two" ? one_had : two_had));
                assert(kept.character.stats.values[d2d::d2s::kGold] == (left == "two" ? 5000 : 300));
            }
        }
}

// What the host doesn't take from a client in a trade.
void untrusted(const GameData& data) {
    Game game(data);
    auto& [world, now, one, two] = game;
    const Whole before(world);
    const int gem = one->character.items[0].id, theirs = two->character.items[0].id;
    game.send(*one, cmd::ToCursor{ gem });
    game.send(*one, cmd::ToGrid{ item_panel::kTrade, 0, 0 });    // no trade, no such page
    assert(one->held);
    game.send(*one, cmd::ToGrid{ item_panel::kInventory, 0, 0 });
    game.open();
    game.offer(*two, theirs);
    game.send(*one, cmd::ToCursor{ theirs });                    // the other's item
    assert(!one->held);
    game.offer(*one, gem);
    const Command refused[] = { cmd::Drop{ gem }, cmd::DropGold{ 10 }, cmd::UseItem{ gem }, cmd::Sell{ gem }, cmd::Socket{ gem }, cmd::IdentifyWith{ gem, gem },
                                cmd::UseBelt{ 0 }, cmd::MercItem{ 1 }, cmd::ObjectItem{ 0, gem, true }, cmd::Pickup{ gem }, cmd::StashGold{ 10, true },
                                cmd::Interact{ 0 }, cmd::Transmute{}, cmd::Waypoint{ 0, 1 }, cmd::Imbue{ 0, gem }, cmd::ToGrid{ item_panel::kStash, 0, 0 },
                                cmd::UseSkill{ kScrollSkill, 1, 1 }, cmd::TradeWith{ two->id } };
    const auto held = places(*one);
    game.accept(*two);
    for (const auto& command : refused) {
        game.send(*one, command);
        assert(places(*one) == held && one->trade.state == State::open && two->trade.state == State::accepted);
    }
    // A hand's item on the ground, in the stash or in the Cube: not from here.
    game.press(*two, Button::take_back);
    game.send(*one, cmd::ToCursor{ gem });
    game.send(*one, cmd::Drop{ gem });
    game.send(*one, cmd::ToGrid{ item_panel::kStash, 0, 0 });
    game.send(*one, cmd::ToGrid{ item_panel::kCube, 0, 0 });
    game.send(*one, cmd::ToGrid{ item_panel::kTrade, 10, 0 });   // off the grid
    game.send(*one, cmd::ToGrid{ item_panel::kTrade, -1, 0 });
    assert(one->held && one->held->id == gem);
    game.press(*one, Button::gold, 0xffffffffu);                 // more than the purse: the trade ends
    assert(over(game) && Whole(world) == before);
    // No more than the other has room for.
    now += 5000;
    two->character.stats.values[d2d::d2s::kGold] = 99990;
    game.open();
    game.press(*one, Button::gold, 500);
    assert(one->trade.gold == 10);
    game.press(*one, Button::cancel);

    // The Cube with something in it stays put (and a line says so); empty it can go. A quest item the other has can't.
    now += 5000;
    const int box = game.give(*one, "box", 5, 0), inside = game.give(*one, "gem", 0, 0), quest = game.give(*one, "qst", 8, 0);
    one->character.items[one->character.items.size() - 2].panel = item_panel::kCube;
    game.give(*two, "qst", 8, 0);
    game.open();
    static_cast<void>(line(*one));
    game.send(*one, cmd::ToCursor{ box });
    const int told = line(*one);
    assert(!one->held && told == 10);
    game.send(*one, cmd::ToCursor{ quest });
    assert(!one->held);
    game.send(*one, cmd::ToCursor{ inside });
    game.send(*one, cmd::ToGrid{ item_panel::kInventory, 9, 3 });
    game.offer(*one, box);
    game.press(*one, Button::cancel);
    // A worn belt with potions in it stays on.
    now += 5000;
    const int belt = game.give(*one, "blt", 0, 0), drink = game.give(*one, "pot", 0, 0);
    auto& worn = one->character.items[one->character.items.size() - 2];
    worn.location = item_location::kEquipped; worn.slot = d2d::d2s::body_location::kBelt; worn.panel = 0;
    one->character.items.back().location = item_location::kBelt; one->character.items.back().panel = 0;
    game.open();
    game.send(*one, cmd::ToCursor{ belt });
    assert(!one->held && item_of(*one, drink));
}

// A save mid-trade holds what each had before it, and the trade goes on.
void saving(const GameData& data) {
    Game game(data);
    auto& [world, now, one, two] = game;
    const int big = one->character.items[1].id;
    const auto had = places(*one);
    game.open();
    game.offer(*one, big);
    const auto during = places(*one);
    {
        const World::SavedAsBefore before(*one);
        assert(places(*one) == had);
    }
    assert(places(*one) == during && one->trade.state == State::open);
    game.send(*one, cmd::ToCursor{ big });
    {
        const World::SavedAsBefore before(*one);
        assert(places(*one) == had && !one->held);
    }
    assert(one->held && one->held->id == big);
}

// A trade is in the state hash; a new game has none of it.
void hashed(const GameData& data) {
    Game game(data);
    auto& world = game.world;
    const auto rest = hash_state(world, data, game.now, 0).fnv;
    game.one->trade.gold = 1;
    assert(hash_state(world, data, game.now, 0).fnv != rest);
    game.one->trade.gold = 0;
    game.open();
    game.offer(*game.one, game.one->character.items[1].id);
    world.trades_done = 4;
    world.enter(character_named("New", 0));
    assert(over(game) && world.trades_done == 0 && !world.lead().trade.ended_at && !world.player_busy(world.lead()));
}

// While one asks the other, what moves no item goes on; items stay where they are.
void pending(const GameData& data) {
    Game game(data);
    auto& [world, now, one, two] = game;
    auto& third = world.join(character_named("Three", 0), true);
    const auto heard = [](World::Player& player) {
        return std::ranges::count_if(std::exchange(player.events, {}), [](const auto& event) {
            const auto* said = std::get_if<ev::Message>(&event);
            return said && said->kind == ev::Message::chat;
        });
    };
    game.send(*one, cmd::TradeWith{ two->id });
    for (World::Player* const side : { one, two }) {
        side->character.stats.values[d2d::d2s::kStatPts] = 1;
        game.send(*side, cmd::StatPoint{ 0 });
        assert(side->character.stats.values[d2d::d2s::kStatPts] == 0);
        game.send(*side, cmd::Say{ "hello" });
        world.hand_out_announced();
        const auto by_one = heard(*one), by_two = heard(*two), by_third = heard(third);
        assert(by_one == 1 && by_two == 1 && by_third == 0);     // FUN_0054a420: not one outside the trade
        const auto had = places(*side);
        game.send(*side, cmd::ToCursor{ side->character.items[0].id });
        game.send(*side, cmd::EquipFromBag{ side->character.items[0].id });
        assert(!side->held && places(*side) == had && side->trade.on());
    }
    const float from = one->player.x;
    game.send(*one, cmd::Move{ from + 1, one->player.y, true });
    game.tick(5);
    assert(one->player.x > from && one->trade.state == State::asking);
}

// A charge spent in a trade that's cancelled comes back, as game.exe has it (bugs.md 175); one in a trade done doesn't.
void charges(const GameData& data) {
    for (const bool done : { false, true }) {
        Game game(data);
        auto& [world, now, one, two] = game;
        const int wand = one->character.items[1].id;
        one->character.items[1].props = { d2d::d2s::ItemProp{ .stat = d2d::d2s::kChargedSkill, .param = 56 << 6 | 1, .value = 5 << 8 | 3 } };
        game.open();
        const bool spent = use_charge(one->character.items, { .item = wand, .skill = 56, .level = 1 });
        assert(spent && item_of(*one, wand)->props[0].value == (5 << 8 | 2));
        if (done) { game.accept(*one); game.accept(*two); }
        else game.press(*one, Button::cancel);
        assert(over(game) && item_of(*one, wand)->props[0].value == (5 << 8 | (done ? 2 : 3)));
    }
}

// Quests that take a party member's items: not a trader's (FUN_005678a0) for the staff and the orb. One that takes an
// offered item all the same (the Hellforge) takes back the accept given for it.
void quest_takes(const GameData& data) {
    for (const bool orb : { false, true })
        for (const bool trading : { true, false }) {
            auto town = data.town;
            Game game(data);
            auto& [world, now, one, two] = game;
            town.id = orb ? d2d::rules::level_ids::kKurastDocks : d2d::rules::level_ids::kLutGholein;
            auto& object = town.npcs.emplace_back();
            object.root = "objects";
            object.operate_fn = orb ? d2d::rules::operate_fn::kCompellingOrb : d2d::rules::operate_fn::kOrifice;
            auto& third = world.join(character_named("Three", 0), true);
            world.level = &town;
            one->party = two->party = third.party = 1;
            const char* const part = orb ? "qey" : "hst";
            const int id = game.give(*one, part, 5, 0);
            if (trading) {
                game.open();
                game.offer(*one, id);
                game.press(*two, Button::gold, 100);
                game.accept(*two);
            }
            world.act_as(third);
            if (orb) {
                game.give(third, d2d::rules::KhalimQuest::kWillCode, 0, 0);
                third.character.items.back().location = item_location::kEquipped;
                third.character.items.back().slot = d2d::d2s::body_location::kRightArm;
                for (int hit = 0; hit < 2; ++hit) { world.act_as(third); world.operate(0, now); }
            } else {
                d2d::d2s::Item staff;
                staff.id = 9000; staff.code = "hst";
                third.held = std::move(staff);
                world.operated[{ &town, 0 }] = now;
                world.object_item(cmd::ObjectItem{ 0, 9000, true }, now);
            }
            const auto& bits = one->character.header.quests[0];
            assert(d2d::rules::quest::bit(bits, orb ? 0x12 : 10, 0) && d2d::rules::quest::bit(bits, orb ? 0x12 : 10, 13));
            assert((item_of(*one, id) != nullptr) == trading);
            if (trading) assert(one->trade.open() && two->trade.state == State::accepted && item_of(*one, id)->panel == item_panel::kTrade);
        }
    Game game(data);
    auto& [world, now, one, two] = game;
    const int id = game.give(*one, "qst", 5, 0);
    game.open();
    game.offer(*one, id);
    game.press(*two, Button::gold, 100);
    game.accept(*two);
    world.act_as(*one);
    world.take_carried("qst");
    assert(!item_of(*one, id) && two->trade.state == State::open && two->trade.locked_until);
    game.accept(*one);
    game.accept(*two);
    assert(world.trades_done == 0 && two->character.stats.values[d2d::d2s::kGold] == 300);
}

// The commands' wire form, and what isn't one.
void wire_forms() {
    for (const auto kind : { Button::cancel, Button::answer, Button::accept, Button::take_back, Button::gold }) {
        const auto back = decode(encode(Button{ kind, 0x12345678u }));
        const auto* button = back ? std::get_if<Button>(&*back) : nullptr;
        assert(button && button->kind == kind && button->value == 0x12345678u);
    }
    auto bytes = encode(cmd::TradeWith{ 7 });
    const auto back = decode(bytes);
    assert(back && std::holds_alternative<cmd::TradeWith>(*back) && std::get<cmd::TradeWith>(*back).player == 7);
    bytes.back() = 1;                                            // another unit type
    assert(!decode(bytes));
    auto odd = encode(Button{ Button::gold, 1 });
    odd[1] = 6;                                                  // FUN_00568060 has no button 6
    assert(!decode(odd));
    odd[1] = 8; odd.pop_back();
    assert(!decode(odd));
    const auto touch = decode(encode(cmd::Interact{ 7 }));
    assert(touch && std::holds_alternative<cmd::Interact>(*touch));
}

// With the game's tables: a save written mid-trade reads back with the offered item in the bags.
void written(const GameData& data) {
    World world(&data, -1, -1);
    world.now = 100000;
    d2d::rules::Rng rng(7);
    const auto made_character = [&](const char* name) {
        auto made = new_character(data, 1, name, false, true, rng);
        Character character;
        character.character_class = 1;
        character.name = name;
        character.header = std::move(made.header);
        character.stats = std::move(made.stats);
        character.items = std::move(made.items);
        return character;
    };
    world.enter(made_character("One"));
    auto& two = world.join(made_character("Two"), true);
    auto& one = world.lead();
    two.player.x = one.player.x; two.player.y = one.player.y;
    world.act_as(one);
    const auto stored = std::ranges::find_if(one.character.items, [](const auto& item) { return item.location == item_location::kStored && item.panel == item_panel::kInventory; });
    assert(stored != one.character.items.end());
    const int id = stored->id;
    const std::string code = stored->code;
    const auto count = one.character.items.size();
    world.apply(cmd::TradeWith{ two.id }, world.now);
    world.act_as(two);
    world.apply(Button{ Button::answer }, world.now);
    world.act_as(one);
    assert(one.trade.open());
    world.apply(cmd::ToCursor{ id }, world.now);
    world.apply(cmd::ToGrid{ item_panel::kTrade, 0, 0 }, world.now);
    assert(item_of(one, id)->panel == item_panel::kTrade);
    const auto bytes = world.save_bytes({});
    assert(bytes);
    const auto items = d2d::d2s::parse_items(*bytes, *data.item_tables);
    assert(items.size() == count);
    assert(std::ranges::any_of(items, [&](const auto& item) { return item.code == code && item.panel == item_panel::kInventory; }));
    assert(std::ranges::none_of(items, [](const auto& item) { return item.panel == item_panel::kTrade; }));
    assert(item_of(one, id)->panel == item_panel::kTrade && one.trade.open());
}

}  // namespace

// Two players trade as game.exe has them, and nothing is made or lost.
int main() try {
    const auto made = tables();
    wire_forms();
    asking(made.data);
    completing(made.data);
    refusals(made.data);
    endings(made.data);
    untrusted(made.data);
    saving(made.data);
    pending(made.data);
    charges(made.data);
    quest_takes(made.data);
    hashed(made.data);
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP (the written save): no d2data.mpq (D2_MPQ_DIR)"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP (the written save): needs the 1.14d data (D2_PATCH_INSTALLER)"); return 0; }
    assert(data->item_tables);
    written(*data);
    std::puts("OK: two players trade");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_trade_world: %s\n", error.what());
    return 1;
}
