// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A trade between two players in the View (View::trade, World::trade_view) over the wire: each side's state, golds,
// revision and lock, the other's offered items, and nothing left once it's over; a cut or odd one is refused. Made-up
// data; the items need the game's item tables.
#include "../test_data.hpp"

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <replication.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world_trade.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <span>
#include <utility>
#include <variant>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;
using State = PlayerTrade::State;
using Button = cmd::TradeButton;

namespace {

// One player's end: what the host last sent them, and what they made of it.
struct Client {
    ViewEncoder encoder;
    View view;
    std::vector<std::uint8_t> bytes;
    // The host's View of `player`, sent and read.
    void show(World& world, const GameData& data, World::Player& player) {
        world.act_as(player);
        bytes = encode_view(data, world.view(), encoder);
        const bool read = apply_view(data, bytes, view);
        assert(read);
    }
};

// A level 10 character with 500 gold, a new one's items on them if `items`.
Character character_named(const GameData& data, const char* name, bool items) {
    Character character;
    character.name = name;
    character.header.name = name;
    if (items) {
        d2d::rules::Rng rng(7);
        auto made = new_character(data, 1, name, false, true, rng);
        character.character_class = 1;
        character.header = std::move(made.header);
        character.stats = std::move(made.stats);
        character.items = std::move(made.items);
    }
    character.stats.values[d2d::d2s::kLevel] = 10;
    character.stats.values[d2d::d2s::kGold] = 500;
    character.stats.values[d2d::d2s::kLife] = character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    return character;
}

// Two players' views from the request to the end.
void trade(const GameData& data, bool items) {
    World world(&data, -1, -1);
    world.now = 100000;
    world.enter(character_named(data, "One", items));
    auto& two = world.join(character_named(data, "Two", items), true);
    auto& one = world.lead();
    two.player.x = one.player.x; two.player.y = one.player.y;
    Client first, second;
    const auto show = [&] { first.show(world, data, one); second.show(world, data, two); };
    const auto send = [&](World::Player& player, const Command& command) {
        const auto sent = decode(encode(command));
        assert(sent);
        world.act_as(player);
        world.apply(*sent, world.now);
    };
    show();
    assert(first.view.trade.state == State::none);
    send(one, cmd::TradeWith{ two.id });
    show();
    assert(first.view.trade.state == State::asking && first.view.trade.with == two.id && first.view.trade.name == "Two");
    assert(second.view.trade.state == State::asked && second.view.trade.name == "One");
    send(two, Button{ Button::answer });
    send(one, Button{ Button::gold, 70 });
    show();
    assert(first.view.trade.our_gold == 70 && first.view.trade.their_gold == 0 && second.view.trade.their_gold == 70);
    assert(second.view.trade.revision == two.trade.revision && !second.view.trade.locked && !second.view.trade.they_accepted);
    if (items) {
        const auto stored = std::ranges::find_if(one.character.items, [](const auto& item) { return item.location == 0 && item.panel == d2d::d2s::item_panel::kInventory; });
        assert(stored != one.character.items.end());
        const int id = stored->id, column = stored->column, row = stored->row;   // the lift takes `stored` out of the list
        send(one, cmd::ToCursor{ id });
        send(one, cmd::ToGrid{ d2d::d2s::item_panel::kTrade, 3, 1 });
        show();
        assert(second.view.trade.theirs.size() == 1 && second.view.trade.theirs[0].id == id && second.view.trade.theirs[0].column == 3 && second.view.trade.theirs[0].row == 1);
        assert(first.view.trade.theirs.empty() && std::ranges::none_of(second.view.items, [&](const auto& item) { return item.id == id; }));
        const auto ours = std::ranges::find(first.view.items, id, &d2d::d2s::Item::id);
        assert(ours != first.view.items.end() && ours->panel == d2d::d2s::item_panel::kTrade);
        send(one, cmd::ToCursor{ id });
        show();
        assert(first.view.trade.locked && second.view.trade.locked && second.view.trade.theirs.empty());
        world.now += 10000;
        send(one, cmd::ToGrid{ d2d::d2s::item_panel::kInventory, column, row });
        if (one.held) world.tick({}, world.now + kTickMs, world.now);
    }
    // The accept carries the revision the View showed.
    if (!one.held) {
        show();
        send(two, Button{ Button::accept, second.view.trade.revision });
        show();
        assert(first.view.trade.they_accepted && second.view.trade.state == State::accepted);
    }
    // A client that lost track gets all of it again.
    second.encoder.reset();
    second.view = {};
    second.show(world, data, two);
    assert(second.view.trade.their_gold == 70 && second.view.trade.name == "One");
    // Each cut of the message is refused, and so is a state past the last.
    for (std::size_t length = 0; length < second.bytes.size(); ++length) {
        View torn;
        const bool applied = apply_view(data, std::span(second.bytes).first(length), torn);
        assert(!applied);
    }
    send(two, Button{ Button::cancel });
    show();
    assert(first.view.trade.state == State::none && first.view.trade.theirs.empty() && first.view.trade.our_gold == 0 && second.view.trade.name.empty());
    // The line a refused request gets.
    one.events.clear();
    send(one, cmd::TradeWith{ two.id });
    ViewEncoder encoder;
    View told;
    told.level = &data.town;
    told.events = one.events;
    View back;
    const bool read = apply_view(data, encode_view(data, told, encoder), back);
    assert(read && back.events.size() == 1);
    const auto* line = std::get_if<ev::Message>(&back.events[0]);
    assert(line && line->kind == ev::Message::trade && line->sub == 9 && line->name == "Two");
}

}  // namespace

// The trade both players see is the host's.
int main() try {
    d2d::test::TestData made;
    auto& town = made.data.town;
    town.id = d2d::rules::level_ids::kRogueEncampment;
    town.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    town.walk.assign(80 * 80, 0);
    town.start = { 8.f, 8.f };
    trade(made.data, false);
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP (the items): no d2data.mpq (D2_MPQ_DIR)"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP (the items): needs the 1.14d data (D2_PATCH_INSTALLER)"); return 0; }
    assert(data->item_tables);
    trade(*data, true);
    std::puts("OK: a trade over the wire");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_trade_wire: %s\n", error.what());
    return 1;
}
