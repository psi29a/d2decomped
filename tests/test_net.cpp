// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// The D2GS codec and the join session against a scripted host, over a
// synthetic Huffman table (no game.exe bytes): docs/design/net-join-plan.md
// M1-M3.
#include <allow.hpp>
#include <ansi.hpp>
#include <d2gs/bit_buffer.hpp>
#include <d2gs/c2s.hpp>
#include <d2gs/exe_tables.hpp>
#include <d2gs/frame.hpp>
#include <d2gs/huffman.hpp>
#include <d2gs/s2c.hpp>
#include <d2gs/s2c_names.hpp>
#include <d2gs/split.hpp>
#include <d2gs/wire.hpp>
#include <join.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <random>
#include <span>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::net;
using d2gs::Bytes;

namespace {

// A complete code that isn't game.exe's: two symbols of 7 bits, four of
// 9, the rest 8 (Kraft sum exactly 1).
auto synthetic_lengths() -> d2gs::CodeLengths {
    d2gs::CodeLengths lengths{};
    lengths.fill(8);
    lengths[0x00] = 7;   // the two 7-bit codes take 2 * 2^-8 more...
    lengths[0x01] = 9;   // ...which four 9-bit ones give back
    lengths[0x02] = 9;
    lengths[0x03] = 9;
    lengths[0x04] = 9;
    lengths[0x05] = 7;
    return lengths;
}

auto synthetic_sizes() -> d2gs::SizeTable {
    d2gs::SizeTable sizes{};
    sizes[0x00] = 1; sizes[0x01] = 8; sizes[0x02] = 1; sizes[0x03] = 12; sizes[0x04] = 1;
    sizes[0x05] = 1; sizes[0x06] = 1; sizes[0x59] = 26; sizes[0x8f] = 33; sizes[0xb0] = 1; sizes[0xb4] = 5;
    sizes[0xaf] = -1; sizes[0xb3] = -1;
    return sizes;
}

auto save_of(std::size_t size) -> std::vector<std::uint8_t> {
    std::vector<std::uint8_t> save(size, 0);
    save[0] = 0x55; save[1] = 0xaa; save[2] = 0x55; save[3] = 0xaa;
    const char name[] = "Tester";
    for (std::size_t i = 0; i < sizeof name - 1; ++i) save[0x14 + i] = static_cast<std::uint8_t>(name[i]);
    save[0x28] = 3;   // paladin
    return save;
}

} // namespace

// The D2GS codec (FUN_0045ee20's stat lists among it) and a scripted join.
int main() try {
    // Huffman: refuses a bad code, round trips any bytes.
    const auto lengths = synthetic_lengths();
    assert(d2gs::check_lengths(lengths));
    auto broken = lengths;
    broken[0x10] = 0;
    assert(!d2gs::check_lengths(broken) && !d2gs::Huffman::build(broken));
    const auto huffman = d2gs::Huffman::build(lengths);
    assert(huffman);
    std::mt19937 random(7);
    for (int round = 0; round < 300; ++round) {
        Bytes input(random() % 600);
        for (auto& byte : input) byte = static_cast<std::uint8_t>(random());
        Bytes packed, unpacked;
        huffman->compress(input, packed);
        huffman->decompress(packed, unpacked);
        assert(unpacked == input);
    }

    // Frames: 1-byte headers under 0xf0, 2-byte past; split across reads.
    assert(d2gs::read_frame_header(Bytes{ 0x05, 0x00 })->size == 5 && d2gs::read_frame_header(Bytes{ 0x05, 0x00 })->header_size == 1);
    assert(d2gs::read_frame_header(Bytes{ 0xf1, 0x23 })->size == 0x123 && d2gs::read_frame_header(Bytes{ 0xf1, 0x23 })->header_size == 2);
    assert(!d2gs::read_frame_header(Bytes{ 0x05 }));
    {
        const Bytes payload{ 0x01, 0x00, 0x04, 0x00, 0x10, 0x00, 0x01, 0x00, 0x00, 0x02 };
        const auto frame = d2gs::encode_frame(*huffman, payload);
        assert(frame);
        d2gs::FrameReader reader;
        reader.append(std::span(*frame).first(1));
        assert(reader.next(*huffman) && !*reader.next(*huffman));
        reader.append(std::span(*frame).subspan(1));
        const auto whole = reader.next(*huffman);
        assert(whole && *whole && **whole == payload);
    }

    // The splitter: fixed sizes, a packet across appends, an unknown id is a Desync.
    {
        d2gs::Splitter splitter(synthetic_sizes());
        splitter.append(Bytes{ 0x02, 0x04, 0x01, 0, 0 });
        assert(**splitter.next() == Bytes{ 0x02 } && **splitter.next() == Bytes{ 0x04 } && !*splitter.next());
        splitter.append(Bytes{ 0, 0, 0, 0, 0 });
        assert((*splitter.next())->size() == 8);
        splitter.append(Bytes{ 0x77 });
        assert(!splitter.next());
    }

    // d2proxy's --allow: addresses and ranges, the default private ones.
    {
        const std::vector<Range> lan{ *parse_range("192.168.50.0/24"), *parse_range("127.0.0.1") };
        assert(allowed(lan, "192.168.50.68") && allowed(lan, "127.0.0.1") && !allowed(lan, "192.168.51.1") && !allowed(lan, "8.8.8.8"));
        assert(!parse_range("192.168.1") && !parse_range("1.2.3.256") && !parse_range("1.2.3.4/33") && !parse_range("a.b.c.d") && parse_range("0.0.0.0/0"));
        assert(allowed({ *parse_range("0.0.0.0/0") }, "8.8.8.8") && !allowed(lan, "not an address"));
    }

    // The C->S splitter (what d2proxy decodes): fixed sizes from the table,
    // chat to its second NUL, the save chunk by its length, 0xff 16.
    {
        d2gs::C2sSizeTable sizes{};
        sizes[0x13] = 9; sizes[0x6b] = 1; sizes[0x15] = -1; sizes[0x6c] = -1;
        d2gs::C2sSplitter splitter(sizes);
        splitter.append(Bytes{ 0x6b, 0x13, 1, 0, 0, 0, 0x11, 0, 0 });
        assert(**splitter.next() == Bytes{ 0x6b } && !*splitter.next());   // 0x13 still partial
        splitter.append(Bytes{ 0, 0x15, 1, 0, 'h', 'i', 0, 'B', 0, 0x6c, 2, 2, 0, 0, 0, 0xaa, 0xbb, 0 });
        assert((*splitter.next())->size() == 9);
        assert((**splitter.next() == Bytes{ 0x15, 1, 0, 'h', 'i', 0, 'B', 0 }));
        assert((*splitter.next())->size() == 9 && !*splitter.next());
        splitter.append(Bytes{ 0x71 });
        assert(!splitter.next());                                           // past 0x70: refused, as the host does
    }

    // C->S: 0x68 is 37 bytes; a save goes out in 0xff chunks that add up to it.
    {
        const auto join = d2gs::c2s::join_request(3, "Tester");
        assert(join.size() == d2gs::c2s::kJoinSize && join[0] == 0x68 && join[7] == 3 && join[8] == 0x0e && join[0x15] == 'T');
        // 0x44, an object's item panel (FUN_00478700): 17 bytes, our unit, the object, the item, the action.
        const auto place = d2gs::c2s::object_item(0x11223344, 0x55, 0x66, 3);
        assert(place.size() == 17 && place[0] == 0x44 && place[1] == 0x44 && place[4] == 0x11 && place[5] == 0x55 && place[9] == 0x66 && place[13] == 3 && place[16] == 0);
        // 0x3d, a door under the cursor (FUN_00466de0 -> FUN_00478680): 5 bytes, the object.
        const auto hover = d2gs::c2s::door_hover(0x01020304);
        assert(hover.size() == 5 && hover[0] == 0x3d && hover[1] == 0x04 && hover[4] == 0x01);
        const auto save = save_of(2516);
        const auto chunks = d2gs::c2s::save_chunks(save);
        std::size_t total = 0;
        for (const auto& chunk : chunks) {
            assert(chunk[0] == 0x6c && chunk.size() == chunk[1] + 7u && d2gs::read_u32(chunk, 2) == 2516);
            total += chunk[1];
        }
        assert(chunks.size() == 10 && total == 2516);
        assert(d2gs::c2s::ping(1234).size() == 13);
        // Into a hand (FUN_0063dd90's codes 1 / 5 / 2 / 7): 0x1a / 0x1d / 0x1b / 0x1e.
        assert(d2gs::c2s::equip(7, 4, false)[0] == 0x1a && d2gs::c2s::equip(7, 4, true)[0] == 0x1d);
        assert(d2gs::c2s::equip(7, 4, false, true)[0] == 0x1b && d2gs::c2s::equip(7, 5, true, true)[0] == 0x1e);
        assert((d2gs::c2s::equip(7, 5, true, true) == d2d::net::Bytes{ 0x1e, 7, 0, 0, 0, 5, 0, 0, 0 }));
        assert((d2gs::c2s::stack(7, 9) == d2d::net::Bytes{ 0x21, 7, 0, 0, 0, 9, 0, 0, 0 }));   // code 6: onto a hand's stack
        // Chat to all: type 1, language 0, the message, no target (54a5d0 wants size > length + 4).
        assert((d2gs::c2s::chat("hi") == d2d::net::Bytes{ 0x15, 0x01, 0x00, 'h', 'i', 0x00, 0x00, 0x00 }));
        assert((d2gs::c2s::chat("hi", "Mi") == d2d::net::Bytes{ 0x15, 0x02, 0x00, 'h', 'i', 0x00, 'M', 'i', 0x00, 0x00 }));   // "@Mi hi": a whisper
        // 0x3c: the hand's skill (bit 31 the left) and a charged entry's item, else -1.
        assert((d2gs::c2s::select_skill(54, true, 0x1234) == d2d::net::Bytes{ 0x3c, 54, 0, 0, 0x80, 0x34, 0x12, 0, 0 }));
        assert((d2gs::c2s::select_skill(0, false) == d2d::net::Bytes{ 0x3c, 0, 0, 0, 0, 0xff, 0xff, 0xff, 0xff }));
        // 0x31: 9 bytes, the host's size check (54ba90); Atma's 304 heard.
        assert((d2gs::c2s::quest_message(0x12345678, 304) == d2d::net::Bytes{ 0x31, 0x78, 0x56, 0x34, 0x12, 0x30, 0x01, 0x00, 0x00 }));
        // FUN_00597e20 sends A1/S1 through these two correction-bearing forms.
        const d2d::net::Bytes point_packet{ 0x6b, 123, 0, 0, 0, 12, 111, 0, 222, 0, 0, 0, 77, 1, 188, 1 };
        const auto at_point = d2gs::s2c::monster_command(point_packet);
        assert(at_point && at_point->id == 123 && at_point->command == 12 && !at_point->target);
        assert(at_point->point && at_point->point->first == 111 && at_point->point->second == 222);
        assert(at_point->correction && at_point->correction->first == 333 && at_point->correction->second == 444);
        const d2d::net::Bytes unit_packet{ 0x6c, 123, 0, 0, 0, 10, 0, 142, 2, 0, 0, 0, 77, 1, 188, 1 };
        const auto at_unit = d2gs::s2c::monster_command(unit_packet);
        assert(at_unit && at_unit->command == 10 && !at_unit->point && at_unit->correction == at_point->correction);
        assert(at_unit->target && at_unit->target->first == 0 && at_unit->target->second == 654);
        assert(!d2gs::s2c::monster_command(std::span(point_packet).first(15)));
        auto uncorrected = point_packet;
        uncorrected[0] = 0x69;
        uncorrected.resize(12);
        const auto command_without_correction = d2gs::s2c::monster_command(uncorrected);
        assert(command_without_correction && !command_without_correction->correction);
        // FUN_0045df00 and FUN_0045df60 dispatch the two skill packet forms.
        const d2d::net::Bytes council_target{ 0x4c, 1, 63, 0, 0, 0, 62, 0, 3, 0, 1, 0, 0, 0, 0, 0 };
        const d2d::net::Bytes council_point{ 0x4d, 1, 63, 0, 0, 0, 62, 0, 0, 0, 3, 0x4b, 0x16, 0x83, 0x13, 0, 0 };
        const auto target_cast = d2gs::s2c::unit_skill(council_target);
        assert(target_cast && target_cast->type == 1 && target_cast->id == 63 && target_cast->skill == 62 && target_cast->level == 3 && !target_cast->point);
        assert(target_cast->target && target_cast->target->first == 0 && target_cast->target->second == 1);
        const auto point_cast = d2gs::s2c::unit_skill(council_point);
        assert(point_cast && point_cast->type == 1 && point_cast->id == 63 && point_cast->skill == 62 && point_cast->level == 3 && !point_cast->target);
        assert(point_cast->point && point_cast->point->first == 5707 && point_cast->point->second == 4995);
        assert(!d2gs::s2c::unit_skill(std::span(council_target).first(15)));
        assert(!d2gs::s2c::unit_skill(std::span(council_point).first(16)));
        // FUN_0045ee20 reads the selected ItemStatCost fields as signed.
        std::array<std::pair<int, int>, 97> send_widths{};
        send_widths[67] = send_widths[68] = {10, 0};
        send_widths[93] = send_widths[96] = {9, 0};
        // The same stat list is decoded by game.exe in council_host_packets.py.
        const std::array<std::uint8_t, 11> state_bytes{ 0x43, 0xc4, 0x27, 0xe2, 0x7c, 0x17, 0x0a, 0x60, 0xec, 0xff, 0x07 };
        d2gs::BitReader state_bits(state_bytes);
        const auto rates = d2gs::s2c::read_state_stats(state_bits, send_widths);
        assert(rates && rates->animation.velocity == -30 && rates->animation.attack_rate == -50
            && rates->animation.ias == 20 && rates->animation.frw == -10);
        d2gs::BitReader truncated_state(std::span<const std::uint8_t>(state_bytes).first(10));
        assert(!d2gs::s2c::read_state_stats(truncated_state, send_widths));
        // Stat 69 (other_animrate) alone, -50: a chill's list, which the client rates a leap by.
        send_widths[69] = {10, 0};
        const std::array<std::uint8_t, 4> other_bytes{ 0x45, 0x9c, 0xff, 0x0f };
        d2gs::BitReader other_bits(other_bytes);
        const auto other = d2gs::s2c::read_state_stats(other_bits, send_widths);
        assert(other && other->animation.other_rate == -50 && !other->animation.empty());
        // Stat 0xa9 (169, a charge skill's stacks) with its skill 233 and level 3, then the end (0x1ff).
        std::array<std::pair<int, int>, 352> charged_widths{};
        charged_widths[0xa9] = {12, 0}; charged_widths[0x15e] = {9, 0}; charged_widths[0x15f] = {8, 0};
        d2d::net::Bytes charged_bytes(9, 0);
        std::size_t bit_at = 0;
        const auto put = [&](std::uint32_t value, int width) {
            for (int bit = 0; bit < width; ++bit, ++bit_at) if ((value >> bit) & 1) charged_bytes[bit_at / 8] |= std::uint8_t(1u << (bit_at % 8));
        };
        put(0xa9, 9); put(4, 12); put(0x15e, 9); put(233, 9); put(0x15f, 9); put(3, 8); put(0x1ff, 9);
        d2gs::BitReader charged_bits{std::span<const std::uint8_t>(charged_bytes)};
        const auto charged = d2gs::s2c::read_state_stats(charged_bits, charged_widths);
        assert(charged && charged->charges == 4 && charged->skill == 233 && charged->level == 3);
        // 0x27 mode 1: Atma's greeting (kind 0) and a topic (kind 2); a lone
        // kind 3 is a number, not lines. 0x5d's record 8 (Radament) is word 9.
        d2d::net::Bytes info(40, 0);
        info[0] = 0x27; info[1] = 1; info[2] = 0x44; info[6] = 2;
        info[8] = 0; info[10] = 0x30; info[11] = 0x01;
        info[12] = 2; info[14] = 0x36; info[15] = 0x01;
        const auto lines = d2gs::s2c::npc_lines(info);
        assert(lines && lines->id == 0x44 && lines->lines.size() == 2 && lines->lines[0].message == 304 && lines->lines[0].greet && !lines->lines[1].greet);
        info[6] = 1; info[8] = 3;
        assert(!d2gs::s2c::npc_lines(info));
        // 0x01's flags (bit 1: the roster by 0x65's word) and 0x65's signed word.
        const std::array<std::uint8_t, 8> flags_packet = { 0x01, 2, 0x06, 0x08, 0x10, 0x00, 1, 0 };
        assert(d2gs::s2c::game_flags(flags_packet) == 0x00100806u && d2gs::s2c::roster_by_sort_key(0x00100806u) && !d2gs::s2c::roster_by_sort_key(0x00100804u));
        const std::array<std::uint8_t, 7> kills = { 0x65, 0x07, 0, 0, 0, 0xfe, 0xff };
        assert(d2gs::s2c::roster_key(kills) && d2gs::s2c::roster_key(kills)->id == 7 && d2gs::s2c::roster_key(kills)->sort_key == -2);
        assert(!d2gs::s2c::roster_key(std::span(kills).first(6)) && !d2gs::s2c::game_flags(kills));
        assert(d2gs::s2c::quest_word_of_record(8) == 9 &&d2gs::s2c::quest_word_of_record(1) == 1 && d2gs::s2c::quest_word_of_record(30) == 34 && d2gs::s2c::quest_word_of_record(7) == -1);
    }
    {   // 0xac: Lord De Seis as a 1.14d host sent him (2026-10-18): unique + superunique row 37
        const std::array<std::uint8_t, 26> de_seis = { 0xac, 0x67, 0x01, 0x00, 0x00, 0x38, 0x01, 0x61, 0x1e, 0x38, 0x14, 0x80, 0x1a,
                                                       0x11, 0x00, 0x0a, 0x4d, 0x09, 0x40, 0x81, 0x87, 0x05, 0x80, 0x77, 0x22, 0x00 };
        const std::array<std::uint8_t, 16> doomknight3 = { 3, 1, 0, 1, 1, 0, 0, 0, 1, 1, 4, 4, 0, 0, 0, 0 };   // MonStats2 HDv..S8v counts
        const auto boss = d2gs::s2c::monster_boss(de_seis, doomknight3);
        assert(boss && boss->flags == 6 && boss->super == 37 && boss->mods == std::vector<int>({ 5, 30, 22 }) && boss->name_seed == 35294);
        const std::array<std::uint8_t, 14> plain = { 0xac, 0xba, 0, 0, 0, 0x38, 0x01, 0x75, 0x1e, 0xd3, 0x15, 0x80, 0x0e, 0x01 };
        assert(!d2gs::s2c::monster_boss(plain, doomknight3));
        assert(d2gs::s2c::monster_tail(de_seis, doomknight3)->owner == 0);
        // A pet of player 5: no components, no boss, the owner bit and 31 bits of id.
        const std::array<std::uint8_t, 18> pet = { 0xac, 9, 0, 0, 0, 0x38, 0x01, 0x75, 0x1e, 0xd3, 0x15, 0x80, 18, 0xc0, 0x02, 0, 0, 0 };
        const auto pet_tail = d2gs::s2c::monster_tail(pet, doomknight3);
        assert(pet_tail && !pet_tail->boss && pet_tail->owner == 5);
    }
    assert(d2gs::s2c_name(0x59) == "assign player" && d2gs::s2c_name(0xb5).empty());

    // The join, against a scripted host.
    const d2gs::ExeTables tables{ lengths, synthetic_sizes() };
    auto frame = [&](Bytes payload) { return *d2gs::encode_frame(*huffman, payload); };
    {
        assert(!JoinSession::create(tables, save_of(0x2000)));   // past what the host takes
        assert(valid_join_name("Tester") && valid_join_name("Mule_abcd") && valid_join_name("O'Neil")
               && valid_join_name("AAAAAAAAAAAAAAA"));
        assert(!valid_join_name("") && !valid_join_name("X") && !valid_join_name("AAAAAAAAAAAAAAAA")
               && !valid_join_name("Bob Bitchen") && !valid_join_name("_Mule") && !valid_join_name("Mule_")
               && !valid_join_name("a-b-c") && !valid_join_name("A1"));
        auto session = JoinSession::create(tables, save_of(600));
        assert(session && session->name() == "Tester");
        auto step = session->receive(Bytes{ 0xaf, 0x01 }, 0);                       // raw hello
        assert(session->state() == JoinState::Uploading && step.to_send.size() == 1 + 3);
        assert(step.to_send[0][0] == 0x68 && step.to_send[1][0] == 0x6c);
        step = session->receive(frame({ 0x01, 0, 4, 0, 0x10, 0, 1, 0, 0x00, 0x02 }), 10);
        assert(session->state() == JoinState::Loading && step.to_send == std::vector<Bytes>{ { 0x6b } } && step.packets.size() == 3);
        step = session->receive(frame({ 0x04 }), 20);
        assert(session->state() == JoinState::InGame && step.to_send.empty());
        assert(session->tick(4000).empty() && session->tick(5020).size() == 1 && session->tick(6000).empty());
        assert(session->leave() == std::vector<Bytes>{ { 0x69 } } && session->state() == JoinState::Leaving);
        session->receive(frame({ 0xb3, 3, 1, 5, 0, 0, 0, 0xaa, 0xbb, 0xcc }), 30);
        assert(!session->take_save_back());
        session->receive(frame({ 0xb3, 2, 0, 5, 0, 0, 0, 0xdd, 0xee, 0xb0, 0x05, 0x06 }), 40);
        assert(session->save_back() == (Bytes{ 0xaa, 0xbb, 0xcc, 0xdd, 0xee }) && session->save_back_total() == 5);
        assert(session->take_save_back() == (Bytes{ 0xaa, 0xbb, 0xcc, 0xdd, 0xee }) && !session->take_save_back());
        assert(session->state() == JoinState::Closed);
    }
    {
        // The install's language (FUN_00525150) goes in the 0x68 at +0x14 (0x477fab) and each chat's +2
        // (0x7bb5dc, FUN_0047b090).
        auto session = JoinSession::create(tables, save_of(600), 10);
        assert(session);
        const auto step = session->receive(Bytes{ 0xaf, 0x01 }, 0);
        assert(step.to_send[0].size() == d2gs::c2s::kJoinSize && step.to_send[0][0x14] == 10);
        auto plain = JoinSession::create(tables, save_of(600));
        assert(plain);
        const auto plain_step = plain->receive(Bytes{ 0xaf, 0x01 }, 0);
        assert(plain_step.to_send[0][0x14] == 0);
        const auto said = d2gs::c2s::chat("hi", {}, 10);
        assert(said[0] == 0x15 && said[1] == 1 && said[2] == 10 && said[3] == 'h');
        // The message is the box's text in the ANSI code page (WideCharToMultiByte at 0x47cc3a, d2d's 1252), at most
        // 255 bytes: 300 e-acutes send 255 bytes of 0xe9.
        std::string accents;
        for (int letter = 0; letter < 300; ++letter) accents += "\xc3\xa9";
        const auto long_said = d2gs::c2s::chat(accents);
        assert(long_said.size() == 3 + 255 + 3 && long_said[3] == 0xe9 && long_said[3 + 254] == 0xe9 && long_said[3 + 255] == 0);
        // Typed text reaches the box as an ANSI window's WM_CHAR bytes (code page 1252, best-fit included, '?' for
        // none), each kept as a unit of that value: the euro is 0x80, U+0101 best-fits to 'a', U+0416 has none.
        assert(d2d::tbl::box_units("\xe2\x82\xac") == "\xc2\x80");
        assert(d2d::tbl::box_units("\xc4\x81\xd0\x96") == "a?");
        // Narrowed again on Enter, a box unit 0x80..0x9f but the five 1252 leaves undefined goes as '?' (bugs.md
        // #148): the typed euro goes as '?', 0x81 as itself.
        assert(d2d::tbl::ansi_from_text(d2d::tbl::box_units("\xe2\x82\xac"), 255) == "?");
        assert(d2d::tbl::ansi_from_text("\xc2\x81", 255) == "\x81");
        // A chat line's bytes come back a unit each (FUN_0049e280 -> FUN_00526f20), at most 255; in languages 6, 7, 9
        // and 0xc through the code page, and from a client of another language a byte past 0x7f drops the line.
        assert(d2d::tbl::chat_text("\xe9", 0, 0) == "\xc3\xa9");
        assert(d2d::tbl::chat_text("\xc3\xa9", 0, 0) == "\xc3\x83\xc2\xa9");
        assert(d2d::tbl::chat_text("\x80", 0, 0) == "\xc2\x80");
        assert(d2d::tbl::chat_text(std::string(300, 'a'), 0, 0)->size() == 255);
        assert(d2d::tbl::chat_text("\x80", 6, 6) == "\xe2\x82\xac");
        assert(d2d::tbl::chat_text("\x80", 7, 0xc) == "\xe2\x82\xac");
        assert(!d2d::tbl::chat_text("\x80", 6, 0));
        assert(d2d::tbl::chat_text("hi", 6, 0) == "hi");
    }
    {
        // Refused: B4, then the 01 00 02 the host still flushes gets no 6b.
        auto session = JoinSession::create(tables, save_of(600));
        session->receive(Bytes{ 0xaf, 0x01 }, 0);
        const auto step = session->receive(frame({ 0xb4, 0x10, 0, 0, 0, 0x01, 0, 4, 0, 0x10, 0, 1, 0, 0x00, 0x02 }), 5);
        assert(session->state() == JoinState::Refused && session->refused_reason() == 0x10 && step.to_send.empty());
    }
    {
        // A stream that can't be split ends the session.
        auto session = JoinSession::create(tables, save_of(600));
        session->receive(Bytes{ 0xaf, 0x01 }, 0);
        session->receive(frame({ 0x77, 0x01 }), 5);
        assert(session->state() == JoinState::Desync && !session->desync_reason().empty());
    }
    std::puts("test_net: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
