// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2gs
// S->C 0x75 as FUN_0053da90 builds it (tools/emu/scmd_party_roster.py runs game.exe's).
#include <d2gs/scmd.hpp>
#include <d2gs/wire.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

// FUN_0053da90's 13 bytes, each field a distinct value.
int main() try {
    using d2d::net::d2gs::Bytes;
    namespace scmd = d2d::net::d2gs::scmd;
    assert((scmd::party_roster(0x12345678, 0x0203, 0x0405, 0x0607, 0x0809) ==
            Bytes{ 0x75, 0x78, 0x56, 0x34, 0x12, 0x03, 0x02, 0x05, 0x04, 0x07, 0x06, 0x09, 0x08 }));
    std::puts("test_scmd_party_roster: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_scmd_party_roster: %s\n", error.what());
    return 1;
}
