# SPDX-License-Identifier: GPL-3.0-or-later
"""The AnimData record game.exe gives a monster in its sequence mode (SQ, 14): FUN_00620f00, run natively.

    uv run python sq_record.py            # last line: ok: N classes, or the first that differs (exit 1)
    uv run python sq_record.py --break    # expects A1's record for SQ: must fail

FUN_00620f00(unit, type, class, mode) -> FUN_0066a9b0 -> FUN_0064f5b0 builds the record name from the MonStats2 token,
MonMode's token for the mode (SQ's is "xx") and the weapon class; FUN_0066a8f0 finds none for "xx", so FUN_0066a9b0
returns the default record at the AnimData table +0x404 (FUN_0066a770: 0x800 frames, speed 0x100). d2d times every
sequence row at that speed (ai.hpp sequence_step_ms). A1 and get-hit (KB, mode 13: FUN_0064f5b0's override table
0x745914 gives it "gh") are checked too, against the install's animdata.d2, so a wrong unit layout can't pass.
Runs natively on the data game.exe's own loader read (skill_tips.boot); nothing is hooked.
"""
import struct
import sys

import skill_tips
from emu import mpq_cache

HIRELINGS = {271: "RG", 338: "GU", 359: "IW", 560: "0A", 561: "0A"}   # act1hire, act2hire, act3hire, act5hire1 / 2
OTHERS = {0: "SK", 5: "ZM", 156: "AN"}                                 # skeleton1, zombie1, andariel: records not all 256


def animdata():
    blob, at, out = mpq_cache().read("data\\global\\animdata.d2"), 0, {}
    while at < len(blob):
        if at + 4 > len(blob):
            raise SystemExit("animdata.d2 is cut short")
        count = struct.unpack_from("<I", blob, at)[0]
        at += 4
        if at + 160 * count > len(blob):
            raise SystemExit("animdata.d2 is cut short")
        for _ in range(count):
            out[blob[at:at + 8].split(b"\0")[0].decode()] = struct.unpack_from("<II", blob, at + 8)
            at += 160
    return out


def main():
    broken = "--break" in sys.argv
    e = skill_tips.boot()
    records, table = animdata(), e.r32(0x96c8a4)
    unit = e.alloc(0x200)
    bad = checked = 0
    for cls, token in {**HIRELINGS, **OTHERS}.items():
        got = {}
        for mode in (14, 4, 13):
            e.mu.mem_write(unit, bytes(0x200))
            e.w32(unit, 1); e.w32(unit + 4, cls); e.w32(unit + 0x10, mode)
            e.call(0x620f00, unit, 1, cls, mode)
            record = e.r32(unit + 0x50)
            got[mode] = (bytes(e.mu.mem_read(record, 8)).split(b"\0")[0].decode(), e.r32(record + 8), e.r32(record + 0xc), record - table)
        name_a1, name_gh = got[4][0], got[13][0]
        want = {14: ("", 0x800, 0x100, 0x404),
                4: (name_a1, *records.get(name_a1, (-1, -1)), got[4][3]),
                13: (name_gh, *records.get(name_gh, (-1, -1)), got[13][3])}
        if broken: want[14] = want[4]
        if not (name_a1.startswith(token + "A1") and name_gh.startswith(token + "GH")): want[4] = want[13] = None
        checked += 1
        for mode in (14, 4, 13):
            if got[mode] != want[mode]:
                print(f"class {cls} mode {mode}: game.exe {got[mode]}, expected {want[mode]}")
                bad += 1
    if bad:
        print(f"{bad} of {checked * 3} differ")
        sys.exit(1)
    print(f"ok: {checked} classes, SQ on the default record (speed 256), A1 / GH on animdata.d2's")


if __name__ == "__main__":
    main()
