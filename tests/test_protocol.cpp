// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The command codec (apps/d2d/protocol.hpp): every command survives its
// wire form, and malformed messages are refused.
#include <protocol.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <variant>
#include <vector>

using namespace d2d::game;

// Every command through encode / decode, then through the local transport.
int main() try {
    const std::vector<Command> all{
        cmd::Move{ 12.5f, 3.25f, true }, cmd::UseSkill{ 36, 1.f, 2.f, 77, true }, cmd::UseSkill{ 0, 4.f, 5.f, -1, false }, cmd::UseSkill{ 0, 4.f, 5.f, 9, true, -1, true },
        cmd::Interact{ 9 }, cmd::Pickup{ 41 }, cmd::Resurrect{}, cmd::Phrase{ 0 }, cmd::Phrase{ 7 }, cmd::Transmute{}, cmd::CloseStorage{ false }, cmd::CloseStorage{ true }, cmd::StatPoint{ 3, 5 }, cmd::SkillPoint{ 12 },
        cmd::SelectSkill{ 98, false }, cmd::UseBelt{ 2 }, cmd::UseItem{ 23 }, cmd::ToCursor{ 17 }, cmd::Drop{ 17 }, cmd::ToGrid{ 5, -1, 3 }, cmd::ToBody{ 4 },
        cmd::ToBelt{ 7 }, cmd::OpenTrade{ 3, true }, cmd::OpenTrade{ 3, false }, cmd::OpenHire{ 8 }, cmd::Buy{ 2 }, cmd::Buy{ 5, true },
        cmd::Sell{ 55 }, cmd::Repair{ -1 }, cmd::Identify{}, cmd::IdentifyWith{ 7, 12 }, cmd::Hire{ 1 }, cmd::CloseTrade{}, cmd::Run{ true }, cmd::Run{ false },
        cmd::Chat{ 4 }, cmd::Chat{ -1 }, cmd::QuestMessage{ 3, 76 }, cmd::Respec{ 2 }, cmd::Waypoint{ 5, 3 }, cmd::Caravan{ 6 }, cmd::Imbue{ 7, 31 }, cmd::SwapWeapons{}, cmd::AutoBelt{ 9 },
        cmd::EquipFromBag{ 44 }, cmd::Pickup{ 42, true }, cmd::Stack{ 8 }, cmd::ToCube{ 6 }, cmd::DoorHover{ 12 }, cmd::QuestWatched{ 0x25 }, cmd::UpdateQuests{} };
    for (const auto& command : all) {
        const auto bytes = encode(command);
        const auto back = decode(bytes);
        assert(back && back->index() == command.index());
        assert(encode(*back) == bytes);                      // same fields: the same bytes
    }
    // A charged entry's cast keeps its item.
    {
        const auto back = decode(encode(cmd::UseSkill{ 54, 3.f, 4.f, -1, false, 812 }));
        const auto* use = back ? std::get_if<cmd::UseSkill>(&*back) : nullptr;
        assert(use && use->skill == 54 && use->item == 812 && !use->left && !use->stand);
        const auto held = decode(encode(cmd::UseSkill{ 0, 3.f, 4.f, 17, true, -1, true }));   // shift held (stand still)
        const auto* shift = held ? std::get_if<cmd::UseSkill>(&*held) : nullptr;
        assert(shift && shift->unit == 17 && shift->left && shift->stand);
        const auto player_target = decode(encode(cmd::UseSkill{ 0, 3.f, 4.f, 23, true, -1, false, 0 }));
        const auto* player = player_target ? std::get_if<cmd::UseSkill>(&*player_target) : nullptr;
        assert(player && player->unit == 23 && player->unit_type == 0);
    }
    // Direct-input intent survives LAN encoding; ordinary input stays opt-out.
    {
        const cmd::UseSkill pointer{ 4, 5.f, 6.f, -1, true };
        assert(!pointer.direct);
        auto direct = pointer;
        direct.direct = true;
        const auto back = decode(encode(direct));
        assert(back && std::get<cmd::UseSkill>(*back).direct);
        auto malformed = encode(direct);
        malformed.back() = 2;
        assert(!decode(malformed));
        malformed.pop_back();
        assert(!decode(malformed));
        const auto retail = decode(encode(pointer));
        assert(retail && !std::get<cmd::UseSkill>(*retail).direct);
    }
    // Through the transport, in order.
    LocalTransport transport;
    for (const auto& command : all) transport.send(command);
    const auto got = transport.receive();
    assert(got.size() == all.size() && transport.receive().empty());
    for (std::size_t i = 0; i < all.size(); ++i) assert(got[i].index() == all[i].index());
    // Malformed: empty, unknown id, short, trailing bytes.
    auto message = encode(cmd::Pickup{ 1 });
    assert(!decode({}) && !decode(std::vector<std::uint8_t>{ 0xee }));
    assert(!decode(std::span(message).first(message.size() - 1)));
    message.push_back(0);
    assert(!decode(message));
    const auto equipped = decode(encode(cmd::EquipFromBag{ 44 }));
    const auto* from_bag = equipped ? std::get_if<cmd::EquipFromBag>(&*equipped) : nullptr;
    assert(from_bag && from_bag->item == 44);
    assert(!decode(std::vector<std::uint8_t>{ opcode::kEquipFromBag }));
    // A pick-up into the hand keeps its flag (C->S 0x16's third word); only 0 or 1 goes.
    const auto to_hand = decode(encode(cmd::Pickup{ 42, true }));
    const auto* picked = to_hand ? std::get_if<cmd::Pickup>(&*to_hand) : nullptr;
    assert(picked && picked->item == 42 && picked->to_cursor);
    auto bad_flag = encode(cmd::Pickup{ 42, true });
    bad_flag.back() = 2;
    assert(!decode(bad_flag));
    const auto into_cube = decode(encode(cmd::ToCube{ 6 }));
    assert(into_cube && std::get_if<cmd::ToCube>(&*into_cube) && std::get<cmd::ToCube>(*into_cube).cube == 6);
    std::puts("ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
