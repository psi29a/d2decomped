// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2gs
// GAME/SCmd.cpp's S->C builders and their queue FUN_0053b280 against stock
// game.exe 1.14d's own output, recorded by tools/emu/scmd_senders.py inc:
// d2d::net::d2gs::scmd. No game data needed at runtime.
#include <d2gs/scmd.hpp>
#include <d2gs/wire.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <functional>
#include <map>
#include <optional>
#include <span>
#include <sstream>
#include <string>
#include <vector>

namespace {

namespace scmd = d2d::net::d2gs::scmd;
using d2d::net::d2gs::Bytes;
using Words = std::vector<std::uint32_t>;

constexpr const char* kFixture[] = {
#include "scmd_builders_cases.inc"
};

auto to_hex(const Bytes& bytes) -> std::string {
    std::string text;
    char pair[3] = {};
    for (const std::uint8_t byte : bytes) {
        std::snprintf(pair, sizeof pair, "%02x", unsigned(byte));
        text += pair;
    }
    return text;
}

auto from_hex(const std::string& text) -> Bytes {
    Bytes bytes;
    for (std::size_t at = 0; at + 1 < text.size(); at += 2) bytes.push_back(std::uint8_t(std::stoul(text.substr(at, 2), nullptr, 16)));
    return bytes;
}

// What the test answers for a builder: the packet's hex, or "fatal <site>" where game.exe exits.
auto said(const std::optional<Bytes>& packet, unsigned site) -> std::string {
    if (packet) return to_hex(*packet);
    char text[24] = {};
    std::snprintf(text, sizeof text, "fatal %x", site);
    return text;
}

auto u8(std::uint32_t word) -> std::uint8_t { return static_cast<std::uint8_t>(word); }
auto u16(std::uint32_t word) -> std::uint16_t { return static_cast<std::uint16_t>(word); }
auto word_of(const std::string& hex) -> std::uint32_t { return std::uint32_t(std::stoul(hex, nullptr, 16)); }

// EDX first, then the stack words; each builder reads them at its own widths.
const std::map<unsigned, std::function<std::string(const Words&)>> kBuilders = {
    { 0x53b320, [](const Words& arg) { return to_hex(scmd::id_only(u8(arg[0]))); } },
    { 0x53b340, [](const Words& arg) { return to_hex(scmd::game_flags(u8(arg[0]), u8(arg[1]), arg[2], arg[3] != 0, arg[4] != 0)); } },
    { 0x53b390, [](const Words& arg) { return to_hex(scmd::load_act(u8(arg[0]), u8(arg[1]), arg[2], arg[3], u16(arg[4]))); } },
    { 0x53b3d0, [](const Words& arg) { return to_hex(scmd::id_byte_dword(u8(arg[0]), u8(arg[1]), arg[2])); } },
    { 0x53b430,
      [](const Words& arg) { return to_hex(scmd::unit_hit(u8(arg[0]), u8(arg[1]), arg[2], u8(arg[3]), u8(arg[4]), u8(arg[5]))); } },
    { 0x53b4b0,
      [](const Words& arg) {
          return said(scmd::unit_stop(u8(arg[0]), u8(arg[1]), arg[2], u8(arg[3]), u16(arg[4]), u16(arg[5]), u8(arg[6]), u8(arg[7])),
                      0x53b4f5);
      } },
    { 0x53b520,
      [](const Words& arg) {
          return to_hex(scmd::move_to_unit(u8(arg[0]), u8(arg[1]), arg[2], u8(arg[3]), u8(arg[4]), arg[5], u16(arg[6]), u16(arg[7])));
      } },
    { 0x53b570,
      [](const Words& arg) {
          return said(scmd::move_to_xy(u8(arg[0]), u8(arg[1]), arg[2], u8(arg[3]), u16(arg[4]), u16(arg[5]), u8(arg[6]), u16(arg[7]),
                                       u16(arg[8])),
                      0x53b5bf);
      } },
    { 0x53b9f0,
      [](const Words& arg) { return to_hex(scmd::act_on_unit(u8(arg[0]), arg[1], u8(arg[2]), u8(arg[3]), arg[4], u8(arg[5]))); } },
    { 0x53ba40,
      [](const Words& arg) {
          return to_hex(scmd::act_at_xy(u8(arg[0]), arg[1], u8(arg[2]), u16(arg[3]), u16(arg[4]), u8(arg[5]), u8(arg[6])));
      } },
    { 0x53baa0,
      [](const Words& arg) {
          return to_hex(
              scmd::act_on_unit_from(u8(arg[0]), arg[1], u8(arg[2]), u8(arg[3]), arg[4], u8(arg[5]), u16(arg[6]), u16(arg[7])));
      } },
    { 0x53bb00,
      [](const Words& arg) {
          return to_hex(scmd::act_at_xy_from(u8(arg[0]), arg[1], u8(arg[2]), u16(arg[3]), u16(arg[4]), u8(arg[5]), u8(arg[6]),
                                             u16(arg[7]), u16(arg[8])));
      } },
    { 0x53bb70, [](const Words& arg) { return to_hex(scmd::monster_stop(arg[0], u16(arg[1]), u16(arg[2]), u8(arg[3]))); } },
    { 0x53bc10,
      [](const Words& arg) { return to_hex(scmd::reassign(u8(arg[0]), u8(arg[1]), arg[2], u16(arg[3]), u16(arg[4]), u8(arg[5]))); } },
    { 0x53bc50, [](const Words& arg) { return to_hex(scmd::map_reveal(u8(arg[0]), u16(arg[1]), u16(arg[2]))); } },
    { 0x53bdd0, [](const Words& arg) { return to_hex(scmd::experience(arg[0], arg[1])); } },
    { 0x53e9b0, [](const Words& arg) { return to_hex(scmd::gold(arg[0], arg[1])); } },
    { 0x53be40, [](const Words& arg) { return said(scmd::stat(u16(arg[0]), arg[1]), 0x53be5a); } },
    // present, the unit's id, then the stack words
    { 0x53bee0,
      [](const Words& arg) {
          return said(scmd::unit_stat(arg[0] != 0 ? arg[1] : scmd::kNoUnitId, u16(arg[2]), arg[3]), 0x53befe);
      } },
    { 0x53bfd0,
      [](const Words& arg) {
          return said(scmd::unit_stat_change(arg[0] != 0 ? arg[1] : scmd::kNoUnitId, u16(arg[2]), arg[3], arg[4]), 0x53bff0);
      } },
    { 0x53c0e0,
      [](const Words& arg) {
          return to_hex(scmd::skill_effect(u8(arg[0]), u16(arg[1]), u16(arg[2]), u8(arg[3]), arg[4], u8(arg[5]), arg[6], arg[7], arg[8]));
      } },
    { 0x53c150, [](const Words& arg) { return to_hex(scmd::heal(u8(arg[0]), arg[1], u8(arg[2]))); } },
    { 0x53c190, [](const Words& arg) { return to_hex(scmd::skill_move_stop(u8(arg[0]), arg[1], u16(arg[2]))); } },
    { 0x53e1a0, [](const Words& arg) { return to_hex(scmd::packet_a4(u16(arg[0]))); } },
    { 0x53c320,
      [](const Words& arg) {
          return to_hex(scmd::life_mana(u16(arg[0]), u16(arg[1]), u16(arg[2]), u16(arg[3]), u16(arg[4]), u8(arg[5]), u8(arg[6])));
      } },
    { 0x53c3f0,
      [](const Words& arg) { return to_hex(scmd::walk_verify(u16(arg[0]), u16(arg[1]), u16(arg[2]), u8(arg[3]), u8(arg[4]))); } },
    { 0x53c590,
      [](const Words& arg) { return to_hex(scmd::set_skill(u8(arg[0]), arg[1], u8(arg[2]), u16(arg[3]), arg[4])); } },
    { 0x53ca90, [](const Words& arg) { return to_hex(scmd::player_left(arg[0])); } },
    { 0x53cab0, [](const Words& arg) { return to_hex(scmd::trade_action(u8(arg[0]))); } },
    { 0x53cb30, [](const Words& arg) { return to_hex(scmd::pet_list(u8(arg[0]), u8(arg[1]), arg[2], arg[3], u16(arg[4]))); } },
    // 0x81 takes no EDX: arg[0] is unused
    { 0x53cb80,
      [](const Words& arg) { return to_hex(scmd::assign_merc(u8(arg[1]), arg[2], arg[3], u16(arg[4]), arg[5], arg[6])); } },
    { 0x53cbe0, [](const Words& arg) { return to_hex(scmd::trade_gold(u8(arg[1]), arg[0])); } },
    // present, the record's byte +0, its u32 +0xc
    { 0x53d2e0,
      [](const Words& arg) {
          return to_hex(arg[0] != 0 ? scmd::clear_cursor(u8(arg[1]), arg[2]) : scmd::clear_cursor(scmd::kNoUnitType, scmd::kNoUnitId));
      } },
    { 0x53d4d0,
      [](const Words& arg) {
          return to_hex(
              scmd::skill_at_xy(u8(arg[0]), arg[1], u16(arg[2]), u16(arg[3]), arg[4], u16(arg[5]), u8(arg[6]), arg[7] != 0));
      } },
    { 0x53dfb0, [](const Words& arg) { return to_hex(scmd::corpse(u8(arg[2]), arg[0], arg[1])); } },
    { 0x53e020, [](const Words&) { return to_hex(scmd::pong()); } },
    // the unit batch: its arguments are the ones scmd_senders.py's header lists
    { 0x53d9c0, [](const Words& arg) { return to_hex(scmd::roster_key(arg[0], u16(arg[1]))); } },
    { 0x53ddc0, [](const Words& arg) { return to_hex(scmd::relationship(arg[0], u8(arg[1]))); } },
    { 0x53de50, [](const Words& arg) { return to_hex(scmd::player_relation(arg[0], arg[1], u16(arg[2]))); } },
    { 0x53df00, [](const Words& arg) { return to_hex(scmd::assign_party(arg[0], u16(arg[1]))); } },
    { 0x53bc90, [](const Words& arg) { return to_hex(scmd::map_hide(u8(arg[0]), u16(arg[1]), u16(arg[2]))); } },
    { 0x53bcd0,
      [](const Words& arg) {
          return to_hex(scmd::assign_warp(u8(arg[0]), u8(arg[1]), arg[2], u8(arg[3]), { u16(arg[4]), u16(arg[5]) }));
      } },
    { 0x53bd10,
      [](const Words& arg) {
          return to_hex(scmd::assign_object(u8(arg[0]), u8(arg[1]), arg[2], u16(arg[3]), { u16(arg[4]), u16(arg[5]) }, u8(arg[6]),
                                            u8(arg[7])));
      } },
    { 0x53e260, [](const Words& arg) { return to_hex(scmd::set_state(u8(arg[0]), arg[1], u8(arg[2]))); } },
    { 0x53e290, [](const Words& arg) { return to_hex(scmd::end_state(u8(arg[0]), arg[1], u8(arg[2]))); } },
    { 0x53b710,
      [](const Words& arg) {
          const scmd::MonsterMove move{ arg[1], u8(arg[2]), u8(arg[5]), u8(arg[6]), u8(arg[10]), std::int32_t(arg[9]) };
          return to_hex(scmd::monster_to_xy(u8(arg[0]), move, { u16(arg[3]), u16(arg[4]) }, { u16(arg[7]), u16(arg[8]) }));
      } },
    { 0x53b5f0,
      [](const Words& arg) {
          const scmd::MonsterMove move{ arg[1], u8(arg[2]), u8(arg[5]), u8(arg[6]), u8(arg[10]), std::int32_t(arg[9]) };
          return to_hex(scmd::monster_to_unit(u8(arg[0]), move, { u16(arg[7]), u16(arg[8]) }, u8(arg[3]), arg[4]));
      } },
    { 0x53d530,
      [](const Words& arg) {
          std::optional<scmd::Place> unseen;
          if (arg[8] != 0) unseen = { u16(arg[9]), u16(arg[10]) };
          return to_hex(scmd::skill_on_unit(u8(arg[0]), arg[1], u8(arg[2]), arg[3], u16(arg[4]), u16(arg[5]), u8(arg[6]),
                                            arg[7] != 0, unseen));
      } },
    { 0x53c4a0,
      [](const Words& arg) {
          return to_hex(scmd::skill_level(u8(arg[0]), arg[1], u16(arg[2]), u8(arg[3]), u8(arg[5]), u8(arg[4])));
      } },
    { 0x53c5d0,
      [](const Words& arg) {
          std::vector<scmd::SkillEntry> skills;
          for (std::size_t at = 1; at + 1 < arg.size(); at += 2) skills.push_back({ u16(arg[at]), u8(arg[at + 1]) });
          return said(scmd::skill_list(arg[0], skills), 0x53c5ee);
      } },
    { 0x53b400, [](const Words& arg) { return to_hex(scmd::id_dword(u8(arg[0]), arg[1])); } },
    { 0x53b470,
      [](const Words& arg) { return to_hex(scmd::object_state(u8(arg[0]), u8(arg[1]), arg[2], u8(arg[3]), u8(arg[4]), arg[5])); } },
    { 0x53c1d0, [](const Words& arg) { return said(scmd::player_stat(u8(arg[0]), arg[1], u16(arg[2]), arg[3]), 0x53c1ea); } },
    { 0x53d850, [](const Words& arg) { return to_hex(scmd::unit_overlay(u8(arg[0]), arg[1], u16(arg[2]))); } },
    { 0x53d880,
      [](const Words& arg) {
          return to_hex(scmd::monster_enchants(arg[0], u8(arg[1]), { u16(arg[2]), u16(arg[3]), u16(arg[4]), u16(arg[5]) }));
      } },
    { 0x53e0a0, [](const Words& arg) { return to_hex(scmd::hut_spawn(arg[0], u16(arg[1]))); } },
    { 0x53e0e0, [](const Words& arg) { return to_hex(scmd::merc_revive_cost(u16(arg[0]), arg[1])); } },
    { 0x53e110, [](const Words&) { return to_hex(scmd::weapon_switch()); } },
    { 0x53d220, [](const Words& arg) { return to_hex(scmd::stackable_used(u8(arg[0]), arg[1] != 0, arg[4], u16(arg[3]))); } },
    { 0x53d370, [](const Words& arg) { return to_hex(scmd::check_equipment(u8(arg[0]), arg[1])); } },
    { 0x53d3c0, [](const Words& arg) { return to_hex(scmd::check_equipment_48(u8(arg[0]), arg[1], u8(arg[2]))); } },
    { 0x53da40, [](const Words& arg) { return to_hex(scmd::assign_corpse(u8(arg[2]), arg[0], arg[1])); } },
    { 0x53d900, [](const Words& arg) { return to_hex(scmd::portal_state(u8(arg[0]), u8(arg[1]), arg[2])); } },
    { 0x53db20, [](const Words& arg) { return to_hex(scmd::skill_hotkey(u8(arg[0]), arg[1], arg[2] != 0, arg[3])); } },
};

// The copy builders: how many bytes of the caller's record each sends.
const std::map<unsigned, std::size_t> kRecords = {
    { 0x53c8d0, 0x28 }, { 0x53c900, 10 }, { 0x53d700, 0x61 }, { 0x53d710, 6 }, { 0x53d780, 8 }, { 0x53d7e0, 15 }, { 0x53d8d0, 7 },
    { 0x53d960, 0x15 }, { 0x53dfe0, 2 }, { 0x53e060, 0x1a }, { 0x53cad0, 0x15 }, { 0x53d830, 0x26 }, { 0x53d840, 0x2a },
    { 0x53d7b0, 7 }, { 0x53da10, 0x20 }, { 0x53dff0, 6 },
    { 0x53e8d0, 0x200 },   // as many as it is told: the fixture's record is that long
};

auto text_of(const std::string& hex) -> std::string {
    std::string text;
    if (hex == "-") return text;
    for (const std::uint8_t byte : from_hex(hex)) text += static_cast<char>(byte);
    return text;
}

// What each player's client queued, in their order: args from 3 on are 1 for a player with a client.
auto to_everyone(const std::vector<std::string>& args, const Bytes& packet) -> std::string {
    std::vector<scmd::PacketQueue> queues(args.size() - 3);
    std::vector<scmd::PacketQueue*> clients;
    for (std::size_t player = 0; player < queues.size(); ++player) clients.push_back(args[player + 3] == "1" ? &queues[player] : nullptr);
    scmd::send_to_all(clients, packet);
    std::string text;
    for (std::size_t player = 0; player < queues.size(); ++player) {
        if (queues[player].blocks().empty()) continue;
        if (clients[player] == nullptr || queues[player].blocks().size() != 1) return "a wrong queue";
        text += (text.empty() ? "" : " ") + to_hex(queues[player].blocks().front());
    }
    return text.empty() ? "-" : text;
}

// The builders with byte strings among their arguments (`-` an empty one).
const std::map<unsigned, std::function<std::string(const std::vector<std::string>&)>> kTextBuilders = {
    { 0x53c940,
      [](const std::vector<std::string>& args) {
          const std::string name = text_of(args.at(5)), first = text_of(args.at(6)), second = text_of(args.at(7));
          return to_hex(scmd::player_joined({ word_of(args.at(0)), u8(word_of(args.at(1))), name, u16(word_of(args.at(2))),
                                              u16(word_of(args.at(3))), u16(word_of(args.at(4))), first, second }));
      } },
    { 0x53db90,
      [](const std::vector<std::string>& args) {
          return to_hex(scmd::portal_owner(word_of(args.at(0)), text_of(args.at(3)), word_of(args.at(1)), word_of(args.at(2))));
      } },
    { 0x53c750,
      [](const std::vector<std::string>& args) {
          const auto byte = [&](std::size_t index) { return u8(word_of(args.at(index))); };
          const std::string name = text_of(args.at(7)), message = text_of(args.at(8));
          return said(scmd::chat({ byte(0), byte(1), byte(2), byte(3), word_of(args.at(4)), byte(5), byte(6), name, message }),
                      0x53c78f);
      } },
    { 0x53c850, [](const std::vector<std::string>& args) { return said(scmd::event_message(from_hex(args.at(0))), 0x53c88a); } },
    { 0x53de20,
      [](const std::vector<std::string>& args) {
          return to_everyone(args, scmd::player_relation(word_of(args.at(0)), word_of(args.at(1)), u16(word_of(args.at(2)))));
      } },
    { 0x53dec0,
      [](const std::vector<std::string>& args) {
          return to_everyone(args, scmd::assign_party(word_of(args.at(0)), u16(word_of(args.at(1)))));
      } },
    { 0x53df80,
      [](const std::vector<std::string>& args) {
          return to_everyone(args, scmd::corpse(u8(word_of(args.at(2))), word_of(args.at(0)), word_of(args.at(1))));
      } },
    { 0x53e130,
      [](const std::vector<std::string>& args) {
          const Bytes records = args.at(0) == "-" ? Bytes{} : from_hex(args.at(0));
          std::vector<scmd::UnitPlace> units;
          for (std::size_t at = 0; at + 9 <= records.size(); at += 9)
              units.push_back({ records[at], d2d::net::d2gs::read_u32(records, at + 1),
                                { d2d::net::d2gs::read_u16(records, at + 5), d2d::net::d2gs::read_u16(records, at + 7) } });
          const Bytes packet = scmd::unit_places(units);
          return packet.empty() ? std::string("-") : to_hex(packet);
      } },
};

// The senders of 0x9c and 0x9d and what each says became of the item; FUN_0053ef30's two are by their code.
using scmd::ItemEvent;
const std::map<unsigned, ItemEvent> kInWorld = {
    { 0x53ec00, ItemEvent::New }, { 0x53ec20, ItemEvent::PickedUp }, { 0x53ec90, ItemEvent::Dropped },
    { 0x53ecf0, ItemEvent::InView }, { 0x53ed50, ItemEvent::IntoGrid }, { 0x53edb0, ItemEvent::Updated },
    { 0x53ee10, ItemEvent::GridSwapped }, { 0x53ee70, ItemEvent::IntoBelt }, { 0x53eed0, ItemEvent::OutOfBelt },
    { 0x53eef0, ItemEvent::BeltSwapped }, { 0x53ef10, ItemEvent::OntoCursor }, { 0x53ef30, ItemEvent::IntoStore },
};
const std::map<unsigned, ItemEvent> kOwned = {
    { 0x53d090, ItemEvent::Equipped }, { 0x53d0b0, ItemEvent::HandsSwapped }, { 0x53d0d0, ItemEvent::Unequipped },
    { 0x53d0f0, ItemEvent::BodySwapped }, { 0x53d110, ItemEvent::WeaponsSwitched }, { 0x53d2c0, ItemEvent::UnequippedIntoGrid },
    { 0x53d350, ItemEvent::Placed14 }, { 0x53d420, ItemEvent::Placed15 }, { 0x53d4b0, ItemEvent::OneOntoCursor },
};

// A sender's whole answer: the item's packet, then one for each thing in it. The arguments: 53ef30's code (another
// than its two sends nothing), the owner's type and id, whether the flags keep the contents back, then the item and
// what it holds, category:id:bits each.
auto item_answer(unsigned address, const std::vector<std::string>& args) -> std::string {
    const std::uint32_t code = word_of(args.at(0));
    if (address == 0x53ef30 && code != 0x38 && code != 0x39) return "-";
    std::vector<Bytes> bits;
    std::vector<scmd::ItemPiece> pieces;
    bits.reserve(args.size());
    for (std::size_t at = 4; at < args.size(); ++at) {
        std::stringstream fields(args[at]);
        std::string category, item_id, hex;
        std::getline(fields, category, ':');
        std::getline(fields, item_id, ':');
        std::getline(fields, hex);
        const Bytes& written = bits.emplace_back(from_hex(hex));
        pieces.push_back({ u8(word_of(category)), word_of(item_id), written });
    }
    const scmd::ItemPiece& item = pieces.at(0);
    const auto owned = kOwned.find(address);
    const bool is_owned = owned != kOwned.end();
    const ItemEvent in_world = is_owned ? ItemEvent::New : code == 0x39 ? ItemEvent::OutOfStore : kInWorld.at(address);
    const auto packet = is_owned ? scmd::item_owned(owned->second, item, u8(word_of(args.at(1))), word_of(args.at(2)))
                                 : scmd::item_in_world(in_world, item);
    if (!packet) return said(packet, is_owned ? 0x53cfa8 : 0x53eb10);
    std::string text = to_hex(*packet);
    const auto contents = scmd::item_contents(item.item_id, word_of(args.at(3)) != 0, std::span(pieces).subspan(1));
    if (!contents) return said(std::nullopt, 0x53cfa8);
    for (const Bytes& held : *contents) text += " " + to_hex(held);
    return text;
}

auto split_on(const std::string& text, char mark) -> std::vector<std::string> {
    std::vector<std::string> parts;
    std::stringstream stream(text);
    for (std::string part; std::getline(stream, part, mark);) parts.push_back(part);
    return parts;
}

// FUN_0053e2e0's packet from its fixture line: the id, class, x, y, life, mode, then each block of its bits, - for one
// it leaves out.
auto monster_answer(const std::vector<std::string>& args) -> std::string {
    scmd::MonsterAssign monster;
    monster.unit_id = word_of(args.at(0));
    monster.monster_class = u16(word_of(args.at(1)));
    monster.place = { u16(word_of(args.at(2))), u16(word_of(args.at(3))) };
    monster.life = u8(word_of(args.at(4)));
    monster.mode = word_of(args.at(5));

    std::vector<scmd::MonsterAssign::Component> components;
    if (args.at(6) != "-")
        for (const auto& part : split_on(args[6], ',')) {
            const auto pair = split_on(part, ':');
            components.push_back({ u8(word_of(pair.at(0))), int(word_of(pair.at(1))) });
        }
    monster.components = components;

    Bytes mods;
    if (args.at(7) != "-") {
        const auto parts = split_on(args[7], ':');
        const std::uint32_t flags = word_of(parts.at(0));
        if (parts.at(2) != "-") mods = from_hex(parts[2]);
        auto& boss = monster.boss.emplace(scmd::MonsterAssign::Boss{});
        boss.champion = (flags & 4) != 0;
        boss.unique = (flags & 8) != 0;
        boss.superunique = (flags & 2) != 0;
        boss.minion = (flags & 0x10) != 0;
        boss.ghostly = (flags & 0x40) != 0;
        boss.super_row = u16(word_of(parts.at(1)));
        boss.mods = mods;
        boss.name_seed = u16(word_of(parts.at(3)));
        if (parts.at(4) != "-") boss.hirer = word_of(parts[4]);
    }
    if (args.at(8) != "-") monster.owner = word_of(args[8]);

    std::vector<scmd::MonsterAssign::Stat> stats;
    if (args.at(9) != "-") {
        if (args[9] != "none")
            for (const auto& part : split_on(args[9], ',')) {
                const auto fields = split_on(part, ':');
                stats.push_back({ u16(word_of(fields.at(0))), u16(word_of(fields.at(1))), std::int32_t(word_of(fields.at(2))),
                                  int(word_of(fields.at(3))), int(word_of(fields.at(4))) });
            }
        monster.stats = stats;
    }
    return to_hex(scmd::assign_monster(monster));
}

// The bytes game.exe never writes are its stack's, filled with 0xaa for the fixture; d2d sends zeros there. From
// `first`, `count` of them: they must be the fill, and read as zeros the rest must match.
auto with_unwritten_zero(const std::string& want, std::size_t first, std::size_t count) -> std::string {
    std::string zeroed = want;
    for (std::size_t digit = 2 * first; digit < 2 * (first + count); ++digit) {
        if (zeroed.at(digit) != 'a') return "not the stack fill at " + std::to_string(digit / 2);
        zeroed[digit] = '0';
    }
    return zeroed;
}

// FUN_0053b280 on a client whose tail block holds `before` bytes (-1: no block): where the packet went and the
// block's length after.
auto queue_answer(const std::vector<std::string>& args) -> std::string {
    const long before = std::stol(args[0], nullptr, 16);
    const auto size = std::stoul(args[1], nullptr, 16);
    scmd::PacketQueue queue;
    if (before >= 0) queue.push(Bytes(std::size_t(before), 0));
    const std::size_t blocks = queue.blocks().size();
    queue.push(Bytes(size, 0x5a));
    char text[32] = {};
    std::snprintf(text, sizeof text, "%s %zx", queue.blocks().size() == blocks && blocks != 0 ? "append" : "new",
                  queue.blocks().back().size());
    return text;
}

auto check_line(const std::string& line) -> bool {
    const auto bar = line.find(" | ");
    std::stringstream stream(line.substr(0, bar));
    std::string want = line.substr(bar + 3);
    std::string token;
    stream >> token;
    const auto address = unsigned(std::stoul(token, nullptr, 16));
    std::vector<std::string> args;
    while (stream >> token) args.push_back(token);
    std::string got;
    if (address == 0x53b280) {
        got = queue_answer(args);
    } else if (address == 0x53db70) {
        // game.exe's four bytes after 0x7e are its stack's (filled with 0xaa); d2d's are zero (deviations.md)
        // so the fixture must show the stack fill and d2d the zeros, whatever else matches
        got = to_hex(scmd::load_act_cofs());
        if (want == "7eaaaaaaaa" && got == "7e00000000") return true;
        std::fprintf(stderr, "mismatch: %s\n  d2d: %s (want game.exe 7eaaaaaaaa, d2d 7e00000000)\n", line.c_str(), got.c_str());
        return false;
    } else if (address == 0x53e8f0) {
        // EDX, stack words 0, 2 and 3, then the name's bytes (- none)
        const Bytes name = args.at(4) == "-" ? Bytes{} : from_hex(args.at(4));
        const auto word = [&](std::size_t index) { return std::uint32_t(std::stoul(args.at(index), nullptr, 16)); };
        got = to_hex(scmd::assign_player(word(0), u8(word(1)), name, u16(word(2)), u16(word(3))));
    } else if (kInWorld.contains(address) || kOwned.contains(address)) {
        got = item_answer(address, args);
    } else if (address == 0x53e2e0) {
        got = monster_answer(args);
    } else if (const auto texts = kTextBuilders.find(address); texts != kTextBuilders.end()) {
        got = texts->second(args);
    } else if (const auto copy = kRecords.find(address); copy != kRecords.end()) {
        got = to_hex(scmd::record(from_hex(args.at(0)), copy->second));
    } else {
        const auto builder = kBuilders.find(address);
        if (builder == kBuilders.end()) {
            std::fprintf(stderr, "no builder for %x\n", address);
            return false;
        }
        Words words;
        for (const auto& arg : args) words.push_back(std::uint32_t(std::stoul(arg, nullptr, 16)));
        got = builder->second(words);
    }
    if (address == 0x53c4a0) want = with_unwritten_zero(want, 11, 1);
    if (address == 0x53db90) {
        const std::size_t kept = std::min<std::size_t>(text_of(args.at(3)).size(), 15);
        want = with_unwritten_zero(want, 5 + kept + 1, 15 - kept);
    }
    if (address == 0x53e130 && want != "-") want = with_unwritten_zero(want, want.size() / 2 - 9, 9);
    if (got == want) return true;
    std::fprintf(stderr, "mismatch: %s\n  d2d: %s\n", line.c_str(), got.c_str());
    return false;
}

// 0x5b's two strings at their fields' ends and past them, where game.exe's client can't hold them: cut, with the
// length word still the packet's size.
auto join_strings_cut() -> bool {
    const auto joined = [](std::size_t first_size, std::size_t second_size) {
        const std::string first(first_size, 'a'), second(second_size, 'b');
        scmd::PlayerJoin join;
        join.first = first;
        join.second = second;
        return scmd::player_joined(join);
    };
    const auto full = joined(4, 27);
    const std::string texts = to_hex(std::vector<std::uint8_t>(full.begin() + 0x22, full.end()));
    std::string want = "6161616100";
    for (int letter = 0; letter < 27; ++letter) want += "62";
    want += "00";
    return texts == want && full.size() == 0x43 && full[1] == 0x43 && full[2] == 0 && joined(3, 26).size() == 0x41
        && joined(5, 27) == full && joined(4, 28) == full && joined(0x10000, 0x10000) == full;
}

} // namespace

int main() try {
    int failed = 0;
    if (!join_strings_cut()) {
        std::printf("0x5b: the client's strings aren't cut at their fields\n");
        ++failed;
    }
    for (const char* line : kFixture) failed += check_line(line) ? 0 : 1;
    std::printf("%zu cases, %d mismatches\n", std::size(kFixture), failed);
    return failed == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "error: %s\n", error.what());
    return 1;
}
