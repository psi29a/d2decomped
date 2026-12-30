// SPDX-License-Identifier: GPL-3.0-or-later
// S->C packets as the host's GAME/SCmd.cpp builds them, and the per-client
// queue that bundles them (docs/research/re/net-packets.md "Verified in the
// emulator: server packet builders"). Sans-IO: each builder returns the
// packet's bytes. Where a builder takes the id from its caller, the first
// parameter is that id.
#pragma once

#include <d2gs/wire.hpp>

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>
#include <vector>

namespace d2d::net::d2gs::scmd {

// A unit type at or past this makes the stop / move builders fatal.
inline constexpr std::uint8_t kUnitTypes = 6;
// A stat index at or past this makes the stat builders fatal.
inline constexpr std::uint16_t kStatLimit = 0xff;
// What 0x42 sends when it has no unit.
inline constexpr std::uint8_t kNoUnitType = 6;
inline constexpr std::uint32_t kNoUnitId = 0xffffffff;

// The per-client queue's block: packets go out bundled a block at a time.
inline constexpr std::size_t kQueueBlock = 0x200;

// The packets queued for one client, in blocks of at most kQueueBlock bytes.
class PacketQueue {
public:
    // Appends to the last block when it still fits, else starts a new one.
    void push(std::span<const std::uint8_t> packet);
    [[nodiscard]] auto blocks() const -> const std::vector<Bytes>& { return queued; }
    void clear() { queued.clear(); }

private:
    std::vector<Bytes> queued;
};

// The id alone: 0x00 loading, 0x02, 0x04, 0x05, 0x06 ...
auto id_only(std::uint8_t id) -> Bytes;
// 0x01 game flags.
auto game_flags(std::uint8_t id, std::uint8_t difficulty, std::uint32_t flags, bool expansion, bool ladder) -> Bytes;
// 0x03 load act.
auto load_act(std::uint8_t id, std::uint8_t act, std::uint32_t map_seed, std::uint32_t game_80, std::uint16_t area) -> Bytes;
// 0x0c hit.
auto unit_hit(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command, std::uint8_t hit_class,
              std::uint8_t life) -> Bytes;
// 0x0d stop; nullopt where game.exe stops on a fatal error (unit type >= kUnitTypes).
auto unit_stop(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command, std::uint16_t x,
               std::uint16_t y, std::uint8_t flag, std::uint8_t life) -> std::optional<Bytes>;
// 0x10 move to a unit.
auto move_to_unit(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command,
                  std::uint8_t target_type, std::uint32_t target_id, std::uint16_t x, std::uint16_t y) -> Bytes;
// 0x0f move to x, y; nullopt as unit_stop.
auto move_to_xy(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command, std::uint16_t target_x,
                std::uint16_t target_y, std::uint8_t flag, std::uint16_t x, std::uint16_t y) -> std::optional<Bytes>;
// The monster-act shapes the client reads as 0x6a, 0x69, 0x6c and 0x6b.
auto act_on_unit(std::uint8_t id, std::uint32_t unit_id, std::uint8_t mode, std::uint8_t target_type, std::uint32_t target_id,
                 std::uint8_t flag) -> Bytes;
auto act_at_xy(std::uint8_t id, std::uint32_t unit_id, std::uint8_t mode, std::uint16_t x, std::uint16_t y, std::uint8_t flag,
               std::uint8_t extra) -> Bytes;
auto act_on_unit_from(std::uint8_t id, std::uint32_t unit_id, std::uint8_t mode, std::uint8_t target_type,
                      std::uint32_t target_id, std::uint8_t flag, std::uint16_t x, std::uint16_t y) -> Bytes;
auto act_at_xy_from(std::uint8_t id, std::uint32_t unit_id, std::uint8_t mode, std::uint16_t target_x, std::uint16_t target_y,
                    std::uint8_t flag, std::uint8_t extra, std::uint16_t x, std::uint16_t y) -> Bytes;
// 0x6d monster stop.
auto monster_stop(std::uint32_t unit_id, std::uint16_t x, std::uint16_t y, std::uint8_t life) -> Bytes;
// 0x15 reassign.
auto reassign(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t x, std::uint16_t y,
              std::uint8_t flag) -> Bytes;
// 0x1a / 0x1b / 0x1c: experience from `before` to `now`.
auto experience(std::uint32_t now, std::uint32_t before) -> Bytes;
// 0x19 gold +=, or the gold stat set (0x1d / 0x1e / 0x1f, stat 0x0e).
auto gold(std::uint32_t now, std::uint32_t before) -> Bytes;
// 0x1d / 0x1e / 0x1f: the player's stat; nullopt at stat >= kStatLimit.
auto stat(std::uint16_t stat, std::uint32_t value) -> std::optional<Bytes>;
// 0x9e / 0x9f / 0xa0: another unit's stat; nullopt as stat().
auto unit_stat(std::uint32_t unit_id, std::uint16_t stat, std::uint32_t value) -> std::optional<Bytes>;
// 0xa1 / 0xa2 / 0xa0: another unit's stat change; nullopt as stat().
auto unit_stat_change(std::uint32_t unit_id, std::uint16_t stat, std::uint32_t before, std::uint32_t now)
    -> std::optional<Bytes>;
// 0xa3 a skill's effect.
auto skill_effect(std::uint8_t flag, std::uint16_t skill, std::uint16_t level, std::uint8_t source_type, std::uint32_t source_id,
                  std::uint8_t target_type, std::uint32_t target_id, std::uint32_t word_10, std::uint32_t word_14) -> Bytes;
// 0xab heal.
auto heal(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t life) -> Bytes;
// 0xa5 stop a skill's move.
auto skill_move_stop(std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t skill) -> Bytes;
// 0xa4.
auto packet_a4(std::uint16_t value) -> Bytes;
// 0x95 life, mana, stamina and position (bit-packed).
auto life_mana(std::uint16_t life, std::uint16_t mana, std::uint16_t stamina, std::uint16_t x, std::uint16_t y,
               std::uint8_t delta_x, std::uint8_t delta_y) -> Bytes;
// 0x96 walk verify (bit-packed).
auto walk_verify(std::uint16_t stamina, std::uint16_t x, std::uint16_t y, std::uint8_t delta_x, std::uint8_t delta_y) -> Bytes;
// 0x23 set skill.
auto set_skill(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t slot, std::uint16_t skill, std::uint32_t owner)
    -> Bytes;
// 0x7a pet list: a pet added (1) or removed (0).
auto pet_list(std::uint8_t added,std::uint8_t row, std::uint32_t pet_id, std::uint32_t owner_id, std::uint16_t monster_class) -> Bytes;
// 0x81 assign merc.
auto assign_merc(std::uint8_t row, std::uint32_t merc_id, std::uint32_t owner_id, std::uint16_t monster_class,
                 std::uint32_t word_c, std::uint32_t word_10) -> Bytes;
// 0x42 clear cursor (kNoUnitType / kNoUnitId for none).
auto clear_cursor(std::uint8_t unit_type, std::uint32_t unit_id) -> Bytes;
// 0x4d skill at x, y, or 0x9a when `alternate`.
auto skill_at_xy(std::uint8_t caster_type, std::uint32_t caster_id, std::uint16_t x, std::uint16_t y, std::uint32_t skill,
                 std::uint16_t word_f, std::uint8_t level, bool alternate) -> Bytes;
// 0x8f pong.
auto pong() -> Bytes;
// The id, a byte and a dword.
auto id_byte_dword(std::uint8_t id, std::uint8_t byte, std::uint32_t word) -> Bytes;
// 0x07 map reveal: the level and a room's x, y.
auto map_reveal(std::uint8_t level, std::uint16_t x, std::uint16_t y) -> Bytes;
// 0x5c a player left.
auto player_left(std::uint32_t player_id) -> Bytes;
// 0x77 a trade button's action.
auto trade_action(std::uint8_t action) -> Bytes;
// 0x79 trade gold: 1 ours, 0 theirs.
auto trade_gold(std::uint8_t ours, std::uint32_t gold) -> Bytes;
// 0x7e; its four bytes after the id are zero here (game.exe's are its stack's).
auto load_act_cofs() -> Bytes;
// 0x8e a corpse added (1) or removed, its player and the corpse's own unit.
auto corpse(std::uint8_t added, std::uint32_t player_id, std::uint32_t corpse_id) -> Bytes;
// 0x59 assign player: its first 16 name bytes.
auto assign_player(std::uint32_t player_id, std::uint8_t class_id, std::span<const std::uint8_t> name, std::uint16_t x,
                   std::uint16_t y) -> Bytes;
// 0x75 party roster: a player as one client sees it (FUN_0053da90).
auto party_roster(std::uint32_t player_id, std::uint16_t party, std::uint16_t level, std::uint16_t relation,
                  std::uint16_t button) -> Bytes;
// The builders that send the first `size` bytes of a record the caller filled
// (its first byte is the id): 0x53 act data, 0x2c, 0x50, 0x58, 0x63 ...
auto record(std::span<const std::uint8_t> filled, std::size_t size) -> Bytes;

// A place in subtiles, as the packets carry it.
struct Place { std::uint16_t x = 0, y = 0; };

// 0x08 map hide: map_reveal's fields.
auto map_hide(std::uint8_t level, std::uint16_t x, std::uint16_t y) -> Bytes;
// 0x09 assign warp: its LvlWarp row.
auto assign_warp(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t warp_class, Place place) -> Bytes;
// 0x51 assign object: its Objects.txt row, mode and interact type.
auto assign_object(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t object_class, Place place,
                   std::uint8_t mode, std::uint8_t interact) -> Bytes;
// 0xa7 a state set without stats, 0xa9 a state ended.
auto set_state(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t state) -> Bytes;
auto end_state(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t state) -> Bytes;

// A monster's move as the host's unit has it; the builders below make the wire's path type and velocity of it.
struct MonsterMove {
    std::uint32_t monster_id = 0;
    std::uint8_t command = 0;
    std::uint8_t flag = 0;         // 0x67 +0xa, 0x68 +0xf
    std::uint8_t path_type = 0;    // the path's own, +0x3c
    std::uint8_t path_byte = 0;    // the path's +0x91
    std::int32_t velocity = 0;     // stat 0x43
};
// 0x67 to x, y; a path of type 5 or 6 (after a target) goes to the path's own `path_end` instead.
auto monster_to_xy(std::uint8_t id, const MonsterMove& move, Place aim, Place path_end) -> Bytes;
// 0x68 to a unit, from where the monster is.
auto monster_to_unit(std::uint8_t id, const MonsterMove& move, Place from, std::uint8_t target_type, std::uint32_t target_id)
    -> Bytes;

// 0x4c skill on a unit, or 0x99 when `alternate`; with `unseen_at` (the target's place, when this client's rooms
// don't hold it) skill_at_xy's packet there.
auto skill_on_unit(std::uint8_t caster_type, std::uint32_t caster_id, std::uint8_t target_type, std::uint32_t target_id,
                   std::uint16_t skill, std::uint16_t word_e, std::uint8_t level, bool alternate,
                   std::optional<Place> unseen_at) -> Bytes;
// 0x21 skill level: the points in it and the bonus on top; its last byte is zero here (game.exe's is its stack's).
auto skill_level(std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t skill, std::uint8_t base, std::uint8_t bonus,
                 std::uint8_t byte_2) -> Bytes;
// 0x94 skill list: every skill with its base level; nullopt at 256 or more, fatal in game.exe.
struct SkillEntry { std::uint16_t skill = 0; std::uint8_t level = 0; };
auto skill_list(std::uint32_t unit_id, std::span<const SkillEntry> skills) -> std::optional<Bytes>;

// 0x5b a player joined. The strings end at a NUL or their end; the name keeps 15 bytes.
struct PlayerJoin {
    std::uint32_t player_id = 0;
    std::uint8_t class_id = 0;
    std::string_view name;
    std::uint16_t level = 0;
    std::uint16_t party = 0xffff;    // 0xffff none
    std::uint16_t word_20 = 0;
    std::string_view first, second;  // from +0x22: the client's own two strings; 4 and 27 bytes are kept
};
auto player_joined(const PlayerJoin& join) -> Bytes;
// 0x65 the roster's sort key.
auto roster_key(std::uint32_t player_id, std::uint16_t key) -> Bytes;
// 0x82 a portal's owner: the end in the receiver's area and the other. The name keeps 15 bytes.
auto portal_owner(std::uint32_t owner_id, std::string_view name, std::uint32_t here_id, std::uint32_t there_id) -> Bytes;
// 0x8b the party button's state toward a player.
auto relationship(std::uint32_t player_id, std::uint8_t state) -> Bytes;
// 0x8c a player's relation flags toward another.
auto player_relation(std::uint32_t player_id, std::uint32_t toward_id, std::uint16_t flags) -> Bytes;
// 0x8d a player's party, 0xffff none (kNoUnitId for no player).
auto assign_party(std::uint32_t player_id, std::uint16_t party) -> Bytes;

// 0x26 chat; nullopt where game.exe stops on a fatal error (a message of 256 bytes or more). The name keeps 15 bytes.
struct ChatLine {
    std::uint8_t id = 0x26, type = 0, language = 0, unit_type = 0;
    std::uint32_t unit_id = 0;
    std::uint8_t colour = 0, byte_9 = 0;
    std::string_view name, message;
};
auto chat(const ChatLine& line) -> std::optional<Bytes>;
// 0x5a event message from its 40-byte record; nullopt when the name at +8 has no NUL in its 16 bytes (fatal), or the
// record is short.
auto event_message(std::span<const std::uint8_t> filled) -> std::optional<Bytes>;

// The id and a dword: 0x5f's shape.
auto id_dword(std::uint8_t id, std::uint32_t word) -> Bytes;
// 0x0e object state: the object's mode.
auto object_state(std::uint8_t id, std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t command, std::uint8_t byte_7,
                  std::uint32_t mode) -> Bytes;
// 0x20 another player's stat; nullopt as stat().
auto player_stat(std::uint8_t id, std::uint32_t player_id, std::uint16_t stat, std::uint32_t value) -> std::optional<Bytes>;
// 0x11 an overlay on a unit: its Overlay.txt row.
auto unit_overlay(std::uint8_t unit_type, std::uint32_t unit_id, std::uint16_t overlay) -> Bytes;
// 0x3f a stackable used: the cursor to show (0xff when `cleared`), its item (0 none) and skill.
auto stackable_used(std::uint8_t cursor, bool cleared, std::uint32_t item_id, std::uint16_t skill) -> Bytes;
// 0x47 and 0x48: the unit's equipment checked again (kNoUnitType / kNoUnitId for none).
auto check_equipment(std::uint8_t unit_type, std::uint32_t unit_id) -> Bytes;
auto check_equipment_48(std::uint8_t unit_type, std::uint32_t unit_id, std::uint8_t byte_2) -> Bytes;
// 0x57 a monster turned boss: its name seed, first three mods and whether it is a champion.
struct MonsterEnchant { std::uint16_t name_seed = 0, mods_0_1 = 0, mod_2 = 0, champion = 0; };
auto monster_enchants(std::uint32_t unit_id, std::uint8_t unit_type, const MonsterEnchant& enchant) -> Bytes;
// 0x60 a portal's state and the area it leads to.
auto portal_state(std::uint8_t state, std::uint8_t area, std::uint32_t object_id) -> Bytes;
// 0x74 a corpse's items: 0 leaves them on it.
auto assign_corpse(std::uint8_t flag, std::uint32_t player_id, std::uint32_t corpse_id) -> Bytes;
// 0x7b a skill hotkey: the skill keeps 12 bits.
auto skill_hotkey(std::uint8_t slot, std::uint32_t skill, bool left, std::uint32_t item_id) -> Bytes;
// 0x97 the weapon switch.
auto weapon_switch() -> Bytes;
// 0x98 the class an Evil Hut spawns.
auto hut_spawn(std::uint32_t unit_id, std::uint16_t monster_class) -> Bytes;
// 0x9b a dead merc's name and what it costs to raise.
auto merc_revive_cost(std::uint16_t name, std::uint32_t cost) -> Bytes;

// The clients of a game's players, a null one for a player without: one packet to each.
auto send_to_all(std::span<PacketQueue* const> clients, std::span<const std::uint8_t> packet) -> void;
// 0x16 where the players near this client stand, nearest first; empty for nobody. Nine zero bytes trail it (game.exe's
// are its queue's), which its length counts.
struct UnitPlace {
    std::uint8_t unit_type = 0;
    std::uint32_t unit_id = 0;
    Place place;
};
auto unit_places(std::span<const UnitPlace> units) -> Bytes;

// What 0x9c (up to OntoCursor, but the four of a body) and 0x9d say became of an item; the values are the packets'.
enum class ItemEvent : std::uint8_t {
    New = 0x00, PickedUp = 0x01, Dropped = 0x02, InView = 0x03, IntoGrid = 0x04,
    Equipped = 0x06, HandsSwapped = 0x07, Unequipped = 0x08, BodySwapped = 0x09,
    Updated = 0x0a, IntoStore = 0x0b, OutOfStore = 0x0c, GridSwapped = 0x0d,
    IntoBelt = 0x0e, OutOfBelt = 0x0f, BeltSwapped = 0x10, UnequippedIntoGrid = 0x11, OntoCursor = 0x12,
    Contained = 0x13, Placed14 = 0x14, Placed15 = 0x15, OneOntoCursor = 0x16, WeaponsSwitched = 0x17
};
// An item as both packets carry it: `bits` is its network bitstream (net-packets.md), the caller's to write.
struct ItemPiece {
    std::uint8_t category = 0;
    std::uint32_t item_id = kNoUnitId;
    std::span<const std::uint8_t> bits;
};
// 0x9c an item in the world; nullopt where game.exe stops on a fatal error (a packet past 0xfc bytes).
auto item_in_world(ItemEvent event, const ItemPiece& item) -> std::optional<Bytes>;
// 0x9d an item a unit has (kNoUnitType / kNoUnitId for nobody); nullopt as item_in_world.
auto item_owned(ItemEvent event, const ItemPiece& item, std::uint8_t owner_type, std::uint32_t owner_id) -> std::optional<Bytes>;
// What follows an item's own packet: a 0x9d for each thing inside it. `sealed` is the item's flag 0x20 as sent, which
// keeps them back. nullopt as item_in_world.
auto item_contents(std::uint32_t item_id, bool sealed, std::span<const ItemPiece> inside) -> std::optional<std::vector<Bytes>>;

// 0xac a monster, an NPC, a merc or a summons comes into view.
struct MonsterAssign {
    struct Component { std::uint8_t value = 0; int choices = 0; };   // of MonStats2's `choices`
    struct Boss {
        bool champion = false, unique = false, superunique = false, minion = false, ghostly = false;
        std::uint16_t super_row = 0;               // SuperUniques.txt's, sent for a superunique
        std::span<const std::uint8_t> mods;        // up to nine, to the first 0
        std::uint16_t name_seed = 0;
        std::optional<std::uint32_t> hirer;        // whose merc it is
    };
    // A stat and what ItemStatCost sends of it: no value bits, not sent.
    struct Stat { std::uint16_t stat = 0, param = 0; std::int32_t value = 0; int value_bits = 0, param_bits = 0; };

    std::uint32_t unit_id = 0;
    std::uint16_t monster_class = 0;
    Place place;
    std::uint8_t life = 0;                         // of 128
    std::uint32_t mode = 1;                        // dead, dying and 0xc are sent, all else as 1
    std::span<const Component> components;         // sixteen, or none when all are 0
    std::optional<Boss> boss;
    std::optional<std::uint32_t> owner;            // a player's id
    std::optional<std::span<const Stat>> stats;    // its stat list's first sixteen
};
auto assign_monster(const MonsterAssign& monster) -> Bytes;

} // namespace d2d::net::d2gs::scmd
