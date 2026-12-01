// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// Differential check of d2s::parse_items, d2s::parse_net_item, and
// d2s::detail::write_item on saved and wire ears against frozen Game.exe
// 1.14d FUN_006312b0/FUN_0062af80/FUN_0062e430/FUN_0062a970 cases
// (tools/emu/d2s_ear_bitstream.py --inc). Runs without MPQs.

#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <string>
#include <vector>

namespace {

struct EarCase {
    const char* name;
    std::uint32_t file_version;
    bool is_save;
    int ear_class;
    int ear_level;
    const char* owner;
    int column;
    int row;
    int panel;
    std::vector<std::uint32_t> realm;
    std::vector<std::uint8_t> bytes;
};

auto to_byte_vec(const std::vector<std::uint8_t>& raw) -> std::vector<std::byte> {
    std::vector<std::byte> out;
    out.reserve(raw.size());
    for (const auto val : raw) out.push_back(std::byte{ val });
    return out;
}

auto wrap_save_with_items(std::uint32_t version, const std::vector<std::vector<std::byte>>& encoded_items) -> std::vector<std::byte> {
    std::vector<std::byte> save(0x2FD, std::byte{ 0 });
    const std::uint32_t magic = d2d::d2s::kMagic;
    std::memcpy(save.data(), &magic, 4);
    std::memcpy(save.data() + 4, &version, 4);
    // "JM" + u16 item count immediately at 0x2FD (the unit-test fallback path in parse_items).
    save.push_back(std::byte{ 'J' });
    save.push_back(std::byte{ 'M' });
    const auto count = std::uint16_t(encoded_items.size());
    save.push_back(std::byte(count & 0xffu));
    save.push_back(std::byte((count >> 8) & 0xffu));
    for (const auto& item_bytes : encoded_items) save.insert(save.end(), item_bytes.begin(), item_bytes.end());
    return save;
}

}  // namespace

int main() try {
    const std::vector<EarCase> cases = {
#include "d2s_ear_bitstream_cases.inc"
    };

    d2d::d2s::ItemTables tables;
    tables.compact.insert("ear");
    tables.compact.insert("isc");

    // A second compact item appended right after each frozen ear to catch any
    // bitstream length/alignment drift (especially 5- and 13-char names where
    // omitting the trailing realm bit shifts the next JM header by a full byte).
    d2d::d2s::Item follower;
    follower.code = "isc";
    follower.simple = true;
    follower.identified = true;
    follower.version = 101;
    follower.location = 0;
    follower.column = 7;
    follower.row = 2;
    follower.panel = 1;

    for (const auto& test_case : cases) {
        const auto frozen_bytes = to_byte_vec(test_case.bytes);
        if (!test_case.is_save) {
            const auto net = d2d::d2s::parse_net_item(frozen_bytes, tables);
            assert(net.has_value());
            assert(net->item.code == "ear");
            assert(net->item.ear_class == test_case.ear_class);
            assert(net->item.ear_level == test_case.ear_level);
            assert(net->item.owner == test_case.owner);
            assert(net->item.column == test_case.column);
            assert(net->item.row == test_case.row);
            assert(net->item.panel == test_case.panel);
            assert(net->item.realm.empty());
            continue;
        }

        // 1. Parse Game.exe's exact ear bytes followed immediately by a second item.
        d2d::d2s::detail::BitWriter follower_writer;
        d2d::d2s::detail::write_item(follower_writer, follower, tables, test_case.file_version);
        const auto save = wrap_save_with_items(test_case.file_version, { frozen_bytes, follower_writer.out });
        const auto parsed = d2d::d2s::parse_items(save, tables);
        assert(parsed.size() == 2);
        const auto& ear = parsed[0];
        assert(ear.code == "ear");
        assert(ear.simple);
        assert(ear.ear_class == test_case.ear_class);
        assert(ear.ear_level == test_case.ear_level);
        assert(ear.owner == test_case.owner);
        assert(ear.column == test_case.column);
        assert(ear.row == test_case.row);
        assert(ear.panel == test_case.panel);
        assert(ear.realm == test_case.realm);
        assert(parsed[1].code == "isc" && parsed[1].column == 7 && parsed[1].row == 2);

        // 2. Write the parsed ear back and verify byte-for-byte identity with Game.exe.
        d2d::d2s::detail::BitWriter ear_writer;
        d2d::d2s::detail::write_item(ear_writer, ear, tables, test_case.file_version);
        if (ear_writer.out != frozen_bytes) {
            std::fprintf(stderr, "FAIL %s: write_item produced %zu bytes, expected %zu\n",
                         test_case.name, ear_writer.out.size(), frozen_bytes.size());
            assert(ear_writer.out == frozen_bytes);
        }

        // 3. Verify write_item marks ears compact even when ItemTables::compact is empty.
        d2d::d2s::Item fresh_ear;
        fresh_ear.code = "ear";
        fresh_ear.identified = true;
        fresh_ear.version = 101;
        fresh_ear.location = 0;
        fresh_ear.column = test_case.column;
        fresh_ear.row = test_case.row;
        fresh_ear.panel = test_case.panel;
        fresh_ear.ear_class = test_case.ear_class;
        fresh_ear.ear_level = test_case.ear_level;
        fresh_ear.owner = test_case.owner;
        fresh_ear.realm = test_case.realm;
        d2d::d2s::detail::BitWriter empty_tables_writer;
        d2d::d2s::detail::write_item(empty_tables_writer, fresh_ear, d2d::d2s::ItemTables{}, test_case.file_version);
        assert(empty_tables_writer.out == frozen_bytes);
    }

    std::printf("OK: %zu frozen Game.exe FUN_0062af80/FUN_0062a970 ear bitstream cases\n", cases.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
