// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): two players trading (PLAYER/PlrTrade.cpp, C->S 0x13
// on a player and 0x4f's buttons 2, 3, 4, 7 and 8). The exchange itself is
// rules::accept_player_trade. docs/research/re/player-trade.md.
#include "world.hpp"

#include "gamedata.hpp"
#include "inventory.hpp"
#include "level.hpp"
#include "protocol.hpp"
#include "world_trade.hpp"

#include <d2s_items.hpp>
#include <log.hpp>
#include <monsters.hpp>
#include <player_trade.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <wear.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <optional>
#include <string>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::game {

namespace {

using State = PlayerTrade::State;
using d2d::d2s::Item;
namespace item_location = d2d::d2s::item_location;
namespace item_panel = d2d::d2s::item_panel;

constexpr int kAskReach = 8;                       // FUN_00548b00 case 0: farther, the asker walks up first
constexpr int kTradeReach = 0x33;                  // ... and this far or more, nothing
constexpr std::uint32_t kNoticeMs = 1000;          // FUN_00566e60: player data +0x54
constexpr std::uint32_t kRestMs = 5000;            // FUN_00566e60: +0x58, after a trade
constexpr std::uint32_t kLockMs = 10000;           // FUN_00567400: the backup's +0x14
// S->C 0x5a's events (FUN_00566d90, the client's FUN_0049eb10).
constexpr int kBusyNotice = 8, kSoonNotice = 9, kCubeNotice = 10;

// The item lies on the trade page (game.exe's page 2).
bool offered(const Item& item) { return item.location == item_location::kStored && item.panel == item_panel::kTrade; }

// Neither dying, dead nor a co-op ghost.
bool alive(const World::Player& player) {
    return player.pmode != kModeDT && player.pmode != kModeDD && !player.ghost && player.character.stats.values[d2d::d2s::kLife] > 0;
}

// How far apart two players stand, in subtiles (rules::unit_distance, a player's size 2).
int apart(const World::Player& one, const World::Player& other) {
    const auto subtile = [](float cell) { return int(std::floor(cell * 5)); };
    return d2d::rules::unit_distance(subtile(one.player.x) - subtile(other.player.x), subtile(one.player.y) - subtile(other.player.y), 2, 2);
}

// The player's items, the one in hand and, after a weapon switch, the hands
// change places with the trade's backup.
void swap_backup(World::Player& player) {
    auto& backup = *player.trade.backup;
    std::swap(player.character.items, backup.items);
    std::swap(player.held, backup.held);
    auto& header = player.character.header;
    if (header.weapon_set == backup.weapon_set) return;
    header.weapon_set = std::exchange(backup.weapon_set, header.weapon_set);
    header.left_skill = std::exchange(backup.left_skill, header.left_skill);
    header.right_skill = std::exchange(backup.right_skill, header.right_skill);
    header.left_swap = std::exchange(backup.left_swap, header.left_swap);
    header.right_swap = std::exchange(backup.right_swap, header.right_swap);
}

// FUN_00566b30: what the player has as the window opens.
void make_backup(World::Player& player) {
    const auto& header = player.character.header;
    auto& backup = player.trade.backup.emplace();
    backup.items = player.character.items;
    backup.held = player.held;
    backup.weapon_set = header.weapon_set;
    backup.left_skill = header.left_skill; backup.right_skill = header.right_skill;
    backup.left_swap = header.left_swap; backup.right_swap = header.right_swap;
}

// What a player offers: each item's id and count.
std::vector<std::pair<int, int>> offer_of(const World::Player& player) {
    std::vector<std::pair<int, int>> offer;
    for (const auto& item : player.character.items)
        if (offered(item)) offer.emplace_back(item.id, item.quantity);
    return offer;
}

// A command that moves an item of the player's: none before the window is open.
bool moves_item(const Command& command) {
    return std::visit([](const auto& message) {
        using T = std::decay_t<decltype(message)>;
        return std::is_same_v<T, cmd::ToCursor> || std::is_same_v<T, cmd::ToGrid> || std::is_same_v<T, cmd::ToBody> || std::is_same_v<T, cmd::ToBelt>
            || std::is_same_v<T, cmd::AutoBelt> || std::is_same_v<T, cmd::EquipFromBag> || std::is_same_v<T, cmd::Stack> || std::is_same_v<T, cmd::ScrollToBook>
            || std::is_same_v<T, cmd::ToCube>;
    }, command);
}

// The commands a player in a trade or a request may still send (their items'
// moves are asked further in trade_allows). game.exe refuses these by FUN_005678a0, in
// each handler: Drop (0x54ab40), DropGold (0x54c800), MercItem (0x54d430),
// ObjectItem (0x54c380), UseItem (0x55e170), IdentifyWith (0x561ed0), UseBelt
// (0x562390) and Socket (0x54b650); a pick-up and a talk by FUN_00535060. d2d
// refuses the other NPC, object and waypoint commands with them.
bool may_send(const Command& command) {
    return moves_item(command) || std::visit([](const auto& message) {
        using T = std::decay_t<decltype(message)>;
        return std::is_same_v<T, cmd::Move> || std::is_same_v<T, cmd::UseSkill> || std::is_same_v<T, cmd::Run> || std::is_same_v<T, cmd::Say>
            || std::is_same_v<T, cmd::Phrase> || std::is_same_v<T, cmd::PartyScreen> || std::is_same_v<T, cmd::StatPoint> || std::is_same_v<T, cmd::SkillPoint>
            || std::is_same_v<T, cmd::SelectSkill> || std::is_same_v<T, cmd::SwapWeapons> || std::is_same_v<T, cmd::UpdateQuests>
            || std::is_same_v<T, cmd::QuestWatched> || std::is_same_v<T, cmd::DismissEffect> || std::is_same_v<T, cmd::Chat> || std::is_same_v<T, cmd::CloseTrade>
            || std::is_same_v<T, cmd::CloseStorage> || std::is_same_v<T, cmd::DoorHover>;
    }, command);
}

}  // namespace

// Puts the acting player's backup in for the length of a save, so a save made
// mid-trade holds what they had before it (FUN_00531bb0 -> FUN_005675e0).
World::SavedAsBefore::SavedAsBefore(Player& saved) : player(saved.trade.backup ? &saved : nullptr) {
    if (player) swap_backup(*player);
}

World::SavedAsBefore::~SavedAsBefore() {
    if (player) swap_backup(*player);
}

// A 0x5a line about a trade to `player` (FUN_00566d90): `event` its number, `name` who it names.
auto World::trade_notice(Player& player, int event, const std::string& name) -> void {
    player.events.push_back(ev::Message{ ev::Message::trade, name, {}, event });
}

// The other side of the player's trade; null when they aren't in one, or it isn't mutual.
auto World::trade_partner(const Player& player) -> Player* {
    if (!player.trade.on()) return nullptr;
    Player* const other = player_by_id(player.trade.with);
    return other && other->trade.on() && other->trade.with == player.id ? other : nullptr;
}

// What the player's client is told of their trade (S->C 0x77, 0x78, 0x79 and
// the items on page 1, FUN_00568770's copies of the other's offer).
auto World::trade_view(const Player& player) const -> View::Trade {
    View::Trade told;
    if (!player.trade.on()) return told;
    told.state = player.trade.state;
    told.with = player.trade.with;
    told.our_gold = player.trade.gold;
    told.revision = player.trade.revision;
    told.locked = player.trade.locked_until && now < *player.trade.locked_until;
    const auto is_other = [&](const Player& other) { return other.id == player.trade.with; };
    const auto here_now = std::ranges::find_if(players, [&](const auto& other) { return is_other(*other); });
    const auto away = std::ranges::find_if(elsewhere, [&](const Player* other) { return is_other(*other); });
    if (here_now == players.end() && away == elsewhere.end()) return told;
    const Player& other = here_now != players.end() ? **here_now : **away;
    told.name = other.character.name;
    told.they_accepted = other.trade.state == State::accepted;
    told.their_gold = other.trade.gold;
    std::ranges::copy_if(other.character.items, std::back_inserter(told.theirs), offered);
    return told;
}

// Both accepts taken back, the window open (FUN_00567020: S->C 0x77 6 to both).
auto World::trade_reopen(Player& one, Player& other) -> void {
    one.trade.state = other.trade.state = State::open;
}

// The player's items as the trade's backup has them (FUN_005678f0), then what
// a change of gear and of tomes asks for. An item that came in meanwhile (no
// command lets one) is kept all the same.
auto World::trade_restore(Player& player, std::uint32_t now_ms) -> void {
    if (!player.trade.backup) return;
    Player* const was = actor;
    act_as(player);
    swap_backup(player);
    auto later = std::move(*player.trade.backup);
    player.trade.backup.reset();
    if (later.held) later.items.push_back(std::move(*later.held));
    auto& items = player.character.items;
    for (auto& item : later.items) {
        if (std::ranges::contains(items, item.id, &Item::id) || (player.held && player.held->id == item.id)) continue;
        std::optional<Item> extra{ std::move(item) };
        stow_held(*game_data, player.character.header.cls, items, extra);
    }
    settle_requirements(*game_data, player.character);
    hand_skills(now_ms);
    fight.gear_worn(now_ms);
    tome_rebuild();
    act_as(*was);
}

// A trade or a request over (FUN_005679e0, FUN_00568640): each has back what
// they had. `rest`: neither trades again for 5 s (+0x58: the cancel button's).
auto World::trade_end(Player& player, std::uint32_t now_ms, bool rest) -> void {
    Player* const other = trade_partner(player);
    for (Player* const side : { &player, other }) {
        if (!side) continue;
        trade_restore(*side, now_ms);
        side->trade.state = State::none;
        side->trade.with = -1;
        side->trade.gold = 0;
        side->trade.revision = 0;
        side->trade.locked_until.reset();
        if (rest) side->trade.ended_at = now_ms;
    }
}

// The acting player asks `other` (FUN_00566e60). A busy asker does nothing; a
// busy target, or either having ended a trade in the last 5 s, a line at most
// once a second; both must be in a town.
// ponytail: a classic game's quest gate (FUN_005b5810) isn't here: which quest isn't traced.
auto World::trade_ask(Player& other, std::uint32_t now_ms) -> void {
    Player& asker = *actor;
    if (player_busy(asker) || !alive(asker) || !alive(other)) return;
    const auto notice = [&](int event, const std::string& name) {
        if (asker.trade.notice_at && now_ms - *asker.trade.notice_at <= kNoticeMs) return;
        asker.trade.notice_at = now_ms;
        trade_notice(asker, event, name);
    };
    const auto resting = [&](const Player& player) { return player.trade.ended_at && now_ms - *player.trade.ended_at < kRestMs; };
    if (player_busy(other)) { notice(kBusyNotice, other.character.name); return; }
    if (resting(other)) { notice(kSoonNotice, other.character.name); return; }
    if (resting(asker)) { notice(kSoonNotice, {}); return; }
    if (level_of(asker) != level_of(other) || !in_town(level_of(asker))) return;
    asker.trade.state = State::asking;
    asker.trade.with = other.id;
    other.trade.state = State::asked;
    other.trade.with = asker.id;
    asker.trade.walk = other.trade.walk = -1;
    d2d::log::info("{} asks {} to trade", asker.character.name, other.character.name);
}

// The asked player says yes (FUN_00568060 button 3): the window opens for
// both, each one's backup made. An item in either's hand ends it: game.exe's
// client answers no by itself then (0x4b8cf0, action 1).
auto World::trade_open(Player& other, std::uint32_t now_ms) -> void {
    if (actor->trade.state != State::asked || other.trade.state != State::asking || actor->held || other.held) {
        trade_end(*actor, now_ms, false);
        return;
    }
    for (Player* const side : { actor, &other }) {
        // Nothing they were on the way to brings an item in later.
        side->interact_npc = side->pick_item = side->take_corpse = side->take_portal = side->take_warp = -1;
        make_backup(*side);
        side->trade.gold = 0;
        side->trade.revision = 1;
        side->trade.locked_until.reset();
    }
    trade_reopen(*actor, other);
    d2d::log::info("{} and {} trade", actor->character.name, other.character.name);
}

// Both have accepted, the acting player last (FUN_00567c70): the exchange. A
// refusal empties both offers and leaves the window up (FUN_00567b00); one for
// want of room or for the gold cap has its player say so (S->C 0x77 9 / 0xa).
auto World::trade_complete(Player& other, std::uint32_t now_ms) -> void {
    using d2d::rules::TradeFailure;
    Player& last = *actor;
    const auto ids_of = [](const Player& player) {
        std::vector<int> ids;
        for (const auto& [id, quantity] : offer_of(player)) ids.push_back(id);
        return ids;
    };
    const auto last_ids = ids_of(last), other_ids = ids_of(other);
    const auto purse = [](const Player& player) { return int(player.character.stats.values[d2d::d2s::kGold]); };
    int last_gold = purse(last), other_gold = purse(other);
    const auto side = [&](Player& player, int& gold, const std::vector<int>& ids) {
        const auto& grid = game_data->inv_layout[std::size_t(player.character.header.cls % 7)];
        return d2d::rules::TradeSide{ player.character.items, gold, int(player.character.stats.values[d2d::d2s::kLevel]), grid.cols > 0 ? grid.cols : 10,
                                      grid.rows > 0 ? grid.rows : 4, player.trade.gold, ids, [this, &player](const Item& item) {
                                          Player* const was = actor;
                                          act_as(player);
                                          const bool may = loot.may_take(item);
                                          act_as(*was);
                                          return may;
                                      } };
    };
    const auto result = d2d::rules::accept_player_trade(game_data->rules, side(last, last_gold, last_ids), side(other, other_gold, other_ids));
    if (result.failure != TradeFailure::none) {
        for (Player* const each : { &last, &other }) {
            trade_restore(*each, now_ms);
            make_backup(*each);
            each->trade.gold = 0;
            each->trade.ended_at = now_ms;                 // FUN_00568060 stamps +0x58 either way
            ++each->trade.revision;
        }
        trade_reopen(last, other);
        if (result.failure == TradeFailure::no_room || result.failure == TradeFailure::gold_cap) {
            act_as(result.side == 0 ? last : other);
            loot.cant_carry(now_ms);
            act_as(last);
        }
        d2d::log::info("the trade of {} and {} is refused ({}, side {})", last.character.name, other.character.name, int(result.failure), result.side);
        return;
    }
    last.character.stats.values[d2d::d2s::kGold] = last_gold;
    other.character.stats.values[d2d::d2s::kGold] = other_gold;
    for (Player* const each : { &last, &other }) each->trade.backup.reset();   // theirs is what they hold now
    trade_end(last, now_ms, true);
    for (Player* const each : { &last, &other }) {
        act_as(*each);
        settle_requirements(*game_data, each->character);
        fight.gear_worn(now_ms);
        tome_rebuild();
    }
    act_as(last);
    ++trades_done;
    d2d::log::info("{} and {} traded", last.character.name, other.character.name);
}

// The acting player's gold offer (FUN_00568060 button 8): more than they carry
// ends the trade; else at most what the other's purse has room for. d2d takes
// both accepts back here; game.exe leaves that to its client (FUN_004b9110).
auto World::trade_gold(Player& other, std::uint32_t amount, std::uint32_t now_ms) -> void {
    const auto& stats = actor->character.stats.values;
    if (std::int64_t(amount) > stats[d2d::d2s::kGold]) { trade_end(*actor, now_ms, false); return; }
    const auto& theirs = other.character.stats.values;
    const auto room = std::max<std::int64_t>(theirs[d2d::d2s::kLevel] * 10000 - theirs[d2d::d2s::kGold], 0);
    const int gold = int(std::min<std::int64_t>(amount, room));
    if (gold == actor->trade.gold) return;
    actor->trade.gold = gold;
    ++actor->trade.revision;
    ++other.trade.revision;
    trade_reopen(*actor, other);
}

// The trade's own commands, the acting player's; false for any other. An
// accept names the offers it was pressed on (their revision): an older one is
// dropped, so it can't take an offer that changed on its way.
auto World::trade_command(const Command& command, std::uint32_t now_ms) -> bool {
    if (const auto* ask = std::get_if<cmd::TradeWith>(&command)) {
        Player* const other = player_by_id(ask->player);
        const auto by_host = [&](const Player& player) { return player.own_screen || &player == &lead(); };   // d2d's screen shows its first player's trade alone
        if (!other || other == actor || actor->trade.on() || !by_host(*actor) || !by_host(*other)) return true;
        if (level_of(*other) != level_of(*actor) || apart(*actor, *other) >= kTradeReach) return true;
        if (apart(*actor, *other) <= kAskReach) { trade_ask(*other, now_ms); return true; }
        carry_out(cmd::Move{ other->player.x, other->player.y, true }, now_ms);
        actor->take_warp = -1;
        actor->target_x = other->player.x; actor->target_y = other->player.y;
        actor->trade.walk = other->id;
        return true;
    }
    const auto* button = std::get_if<cmd::TradeButton>(&command);
    if (!button) return false;
    Player* const other = trade_partner(*actor);
    if (!other) return true;
    using Kind = cmd::TradeButton::Kind;
    const bool open = actor->trade.open() && other->trade.open();
    switch (button->kind) {
        case Kind::cancel: trade_end(*actor, now_ms, true); break;
        case Kind::answer: if (!open) trade_open(*other, now_ms); break;
        case Kind::accept:
            if (!open || actor->trade.state != State::open || actor->held || button->value != actor->trade.revision) break;
            if (actor->trade.locked_until && now_ms < *actor->trade.locked_until) break;
            actor->trade.state = State::accepted;
            if (other->trade.state == State::accepted) trade_complete(*other, now_ms);
            break;
        case Kind::take_back: if (open) trade_reopen(*actor, *other); break;
        case Kind::gold: if (open) trade_gold(*other, button->value, now_ms); break;
    }
    return true;
}

// The gate before an item is lifted (FUN_00535610 -> FUN_00567620), `item` the
// one lifted if known: none before the window is open. Then it takes both
// accepts back, and refuses the player who had accepted (they lift it the next
// time), the Horadric Cube with items in it (a line says so) and a quest item
// the other already carries.
// ponytail: an item with flag 0x1000 is refused too; what sets it isn't traced.
auto World::trade_lift(const d2d::d2s::Item* item) -> bool {
    Player* const other = trade_partner(*actor);
    if (!other || !actor->trade.open() || !other->trade.open()) return false;
    bool may = actor->trade.state != State::accepted;
    const auto base = item ? game_data->rules.item_base.find(item->code) : game_data->rules.item_base.end();
    if (base != game_data->rules.item_base.end() && base->second.quest) {
        const auto in_cube = [](const Item& held) { return held.location == item_location::kStored && held.panel == item_panel::kCube; };
        if (item->code == "box" && std::ranges::any_of(actor->character.items, in_cube)) {
            may = false;
            trade_notice(*actor, kCubeNotice, {});
        }
        if (carries(*other, item->code)) may = false;
    }
    trade_reopen(*actor, *other);
    return may;
}

// May the acting player send this now? Out of a trade, anything. In one, what
// may_send lists; a skill that reads a scroll or tome (0x5be230), a belt
// changed with something in it (FUN_00567840) and a move onto the stash's or
// the Cube's grid not; an item lifted, or swapped into the hand, by trade_lift.
// A charged item's cast goes on, and its charge comes back if the trade is
// cancelled, as in game.exe (bugs.md 175).
auto World::trade_allows(const Command& command) -> bool {
    if (!actor->trade.on()) return true;
    if (!may_send(command)) return false;
    const auto& items = actor->character.items;
    const auto item_of = [&](int id) {
        const auto found = std::ranges::find(items, id, &Item::id);
        return found == items.end() ? nullptr : &*found;
    };
    const auto worn_at = [&](int slot) {
        const auto found = std::ranges::find_if(items, [&](const Item& item) { return item.location == item_location::kEquipped && item.slot == slot; });
        return found == items.end() ? nullptr : &*found;
    };
    const bool belt_used = std::ranges::contains(items, item_location::kBelt, &Item::location);
    constexpr int kWornBelt = d2d::d2s::body_location::kBelt;
    if (const auto* use = std::get_if<cmd::UseSkill>(&command)) {
        const auto* skill = game_data->skills.get(use->skill);
        return !skill || skill->srvdofunc != d2d::rules::ServerDoFunction::kBookOrScroll;
    }
    if (const auto* lift = std::get_if<cmd::ToCursor>(&command)) {
        const auto* item = item_of(lift->item);
        if (!item || actor->held || (belt_used && item == worn_at(kWornBelt))) return false;
        return trade_lift(item);
    }
    const auto* const equip = std::get_if<cmd::EquipFromBag>(&command);
    const auto* const to_belt = std::get_if<cmd::AutoBelt>(&command);
    if (equip || to_belt) {
        const auto* item = item_of(equip ? equip->item : to_belt->item);
        return item && trade_lift(item);
    }
    if (const auto* body = std::get_if<cmd::ToBody>(&command)) {
        if (belt_used && body->slot == kWornBelt) return false;
        const auto* worn = worn_at(body->slot);
        return !worn ? actor->trade.open() : trade_lift(worn);
    }
    if (const auto* grid = std::get_if<cmd::ToGrid>(&command)) {
        if (!actor->held || (grid->panel != item_panel::kInventory && grid->panel != item_panel::kTrade)) return false;
        const auto [width, height] = d2d::rules::item_size(game_data->rules, actor->held->code);
        for (const auto& item : items) {
            if (item.location != item_location::kStored || item.panel != grid->panel) continue;
            const auto [item_width, item_height] = d2d::rules::item_size(game_data->rules, item.code);
            if (item.column < grid->col + width && grid->col < item.column + item_width && item.row < grid->row + height && grid->row < item.row + item_height)
                return trade_lift(&item);
        }
    }
    return actor->trade.open() || !moves_item(command);
}

// The acting player's offer after a command, `before` what it was: any change
// is a new revision and takes both accepts back (FUN_00568770), and an item
// out of it, or fewer of a stack, locks Accept for 10 s (FUN_00567400: S->C
// 0x77 0xe, till the 0xd event sends 0xf).
auto World::trade_offer_moved(const std::vector<std::pair<int, int>>& before, std::uint32_t now_ms) -> void {
    Player* const other = trade_partner(*actor);
    const auto after = offer_of(*actor);
    if (!other || after == before) return;
    const bool less = std::ranges::any_of(before, [&](const auto& was) {
        return std::ranges::none_of(after, [&](const auto& now_in) { return now_in.first == was.first && now_in.second >= was.second; });
    });
    for (Player* const side : { actor, other }) {
        ++side->trade.revision;
        if (less) side->trade.locked_until = now_ms + kLockMs;
    }
    trade_reopen(*actor, *other);
}

// A command from the acting player: a trade's own, or one their trade lets
// through, its offer looked at again after.
auto World::apply(const Command& command, std::uint32_t now_ms) -> void {
    if (std::holds_alternative<cmd::Interact>(command) || std::holds_alternative<cmd::Pickup>(command) || std::holds_alternative<cmd::UseSkill>(command)
        || (std::holds_alternative<cmd::Move>(command) && std::get<cmd::Move>(command).fresh))
        actor->trade.walk = -1;
    if (trade_command(command, now_ms) || !trade_allows(command)) return;
    if (!actor->trade.open()) { carry_out(command, now_ms); return; }
    const auto before = offer_of(*actor);
    carry_out(command, now_ms);
    trade_offer_moved(before, now_ms);
}

// Each frame, before the levels' turns: a player walking up to another asks
// once in reach (FUN_00548a50's retry), and a trade whose two can't go on
// ends. game.exe ends one as a player dies or leaves (FUN_00568640), and its
// client asks for the end once its player is out of town (FUN_004b8730). The
// same level and the reach asked in are d2d's own (deviations.md 41).
auto World::trades_frame(std::uint32_t now_ms) -> void {
    Player& was = *actor;
    for (const auto& player : players) {
        if (player->trade.on()) {
            const Player* const other = trade_partner(*player);
            if (!other || !alive(*player) || !alive(*other) || level_of(*player) != level_of(*other) || !in_town(level_of(*player))
                || apart(*player, *other) >= kTradeReach)
                trade_end(*player, now_ms, false);
        }
        if (player->trade.walk < 0) continue;
        Player* const other = player_by_id(player->trade.walk);
        const bool here_too = other && level_of(*other) == level_of(*player) && alive(*player);
        if (here_too && apart(*player, *other) <= kAskReach) {
            player->trade.walk = -1;
            player->player.walking = false;
            player->player.path.clear();
            act_as(*player);
            trade_ask(*other, now_ms);
        } else if (!here_too || !player->player.walking) {
            player->trade.walk = -1;
        } else {
            player->target_x = other->player.x; player->target_y = other->player.y;   // they walk too
        }
    }
    act_as(was);
}

}  // namespace d2d::game
