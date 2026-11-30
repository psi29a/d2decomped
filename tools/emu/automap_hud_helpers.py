# SPDX-License-Identifier: GPL-3.0-or-later
"""Run six game.exe 1.14d automap HUD and reveal helpers on synthetic state.

    uv run python automap_hud_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_0044b7c0 (ret 0) and FUN_0044b7f0 (ret 0): return non-empty game name
  (DAT_007a0438 + 0x1f) and password (+ 0x245), or 0 when base is null or the
  string is empty.
- FUN_00453e70 (ECX = level_id, ret 0): looks up Levels row via FUN_0061db70;
  missing row -> FUN_00524a30(0x150d); level 8 checks FUN_004b92e0(0, 1) and
  selects string 0x13b8 (nonzero) or 0x13b7 (zero); else returns row + 0x16e.
- FUN_00459150 (stdcall room, ret 4): saves current automap layer *DAT_007a5164
  (-1 if null), switches to the room's level-def layer (+8) via FUN_00458d40,
  calls FUN_00458f40(room, 1, layer), and restores the saved layer if != -1.
- FUN_0045a050 (ret 0): gets player room (FUN_004646a0); on null does nothing;
  else resolves level name via FUN_0061a1b0 and FUN_00453e70, measures with
  FUN_00501820, draws right-aligned at (DAT_007a5220 - w - 0x10, DAT_007a51bc)
  with color 4 / style 0 via FUN_00502320, and advances DAT_007a51bc += 0x10.
- FUN_0045a120 (ret 0): fetches IP (FUN_0040df60), converts via FUN_00526320
  into a zeroed 300-word buffer, measures and draws right-aligned via
  FUN_00501820 / FUN_00502320, and advances DAT_007a51bc += 0x10.

Hooked, not claimed: FUN_0061db70, FUN_004b92e0, FUN_00524a30, FUN_0061a1b0,
FUN_0061e470, FUN_00458d40, FUN_00458f40, FUN_004646a0, FUN_00501820,
FUN_00502320, FUN_0040df60, FUN_00526320. Their arguments and call order are
recorded and asserted. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("automap_hud_helpers.py requires assertions; do not use python -O")

GAME_INFO_PTR = 0x7A0438
CUR_LAYER_PTR = 0x7A5164
HUD_Y_CURSOR = 0x7A51BC
HUD_RIGHT_EDGE = 0x7A5220
CALL_LIMIT = 100000


def check_game_info_strings(engine):
    """FUN_0044b7c0 (+0x1f) and FUN_0044b7f0 (+0x245) return pointer iff base and string are non-empty."""
    info = engine.alloc(0x300)
    cases = 0

    # Null base -> both return 0.
    engine.w32(GAME_INFO_PTR, 0)
    assert engine.call(0x44B7C0, limit=CALL_LIMIT) == 0
    assert engine.call(0x44B7F0, limit=CALL_LIMIT) == 0
    cases += 2

    # Non-null base with empty strings -> both return 0.
    engine.w32(GAME_INFO_PTR, info)
    engine.mu.mem_write(info + 0x1F, b"\x00")
    engine.mu.mem_write(info + 0x245, b"\x00")
    assert engine.call(0x44B7C0, limit=CALL_LIMIT) == 0
    assert engine.call(0x44B7F0, limit=CALL_LIMIT) == 0
    cases += 2

    # Non-empty strings -> return exact field pointers.
    engine.mu.mem_write(info + 0x1F, b"BaalRun01\x00")
    engine.mu.mem_write(info + 0x245, b"x\x00")
    assert engine.call(0x44B7C0, limit=CALL_LIMIT) == info + 0x1F
    assert engine.call(0x44B7F0, limit=CALL_LIMIT) == info + 0x245
    cases += 2
    return cases


def check_level_name(engine):
    """FUN_00453e70: missing -> 0x150d; level 8 -> quest branch 0x13b8/0x13b7; else row + 0x16e."""
    row_ret = [0]
    quest_ret = [0]
    calls = []

    engine.hook(0x61DB70, lambda m: (calls.append(("row", m.arg(0))), row_ret[0])[1], 1)
    engine.hook(0x4B92E0, lambda m: (calls.append(("quest", m.arg(0), m.arg(1))), quest_ret[0])[1], 2)
    engine.hook(0x524A30, lambda m: (calls.append(("str", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0x70000000 | m.mu.reg_read(emu.UC_X86_REG_ECX))[1], 0)

    cases = 0
    # 1. Missing level row -> string 0x150d.
    calls.clear()
    row_ret[0] = 0
    got = engine.call(0x453E70, ecx=999, limit=CALL_LIMIT)
    assert (got, calls) == (0x7000150D, [("row", 999), ("str", 0x150D)])
    cases += 1

    # 2. Level 8 (Den of Evil) with quest == 0 -> string 0x13b7.
    calls.clear()
    row_ret[0] = 0x20001000
    quest_ret[0] = 0
    got = engine.call(0x453E70, ecx=8, limit=CALL_LIMIT)
    assert (got, calls) == (0x700013B7, [("row", 8), ("quest", 0, 1), ("str", 0x13B7)])
    cases += 1

    # 3. Level 8 with quest != 0 -> string 0x13b8.
    calls.clear()
    quest_ret[0] = 1
    got = engine.call(0x453E70, ecx=8, limit=CALL_LIMIT)
    assert (got, calls) == (0x700013B8, [("row", 8), ("quest", 0, 1), ("str", 0x13B8)])
    cases += 1

    # 4. Normal level -> row + 0x16e without quest/string lookup.
    for level_id in (1, 2, 7, 9, 40):
        calls.clear()
        got = engine.call(0x453E70, ecx=level_id, limit=CALL_LIMIT)
        assert (got, calls) == (0x20001000 + 0x16E, [("row", level_id)])
        cases += 1
    return cases


def check_reveal_room(engine):
    """FUN_00459150: switches to room's layer, calls FUN_00458f40(room, 1, layer), restores saved layer."""
    cur_layer_obj = engine.alloc(8)
    level_def = engine.alloc(0x20)
    engine.w32(level_def + 8, 42)
    calls = []

    engine.hook(0x61A1B0, lambda m: (calls.append(("lvl", m.arg(0))), 5)[1], 1)
    engine.hook(0x61E470, lambda m: (calls.append(("def", m.mu.reg_read(emu.UC_X86_REG_ECX))), level_def)[1], 0)
    engine.hook(0x458D40, lambda m: (calls.append(("switch", m.mu.reg_read(emu.UC_X86_REG_EDI))), 0x999)[1], 0)
    engine.hook(0x458F40, lambda m: (calls.append(("reveal", m.arg(0), m.arg(1), m.arg(2))), 0)[1], 3)

    cases = 0
    # 1. Null DAT_007a5164 -> no restore call.
    calls.clear()
    engine.w32(CUR_LAYER_PTR, 0)
    engine.call(0x459150, 0x30001000, limit=CALL_LIMIT)
    assert calls == [
        ("lvl", 0x30001000),
        ("def", 5),
        ("switch", 42),
        ("reveal", 0x30001000, 1, 0x999),
    ], calls
    cases += 1

    # 2. Saved layer == -1 -> no restore call.
    calls.clear()
    engine.w32(CUR_LAYER_PTR, cur_layer_obj)
    engine.w32(cur_layer_obj, 0xFFFFFFFF)
    engine.call(0x459150, 0x30002000, limit=CALL_LIMIT)
    assert calls == [
        ("lvl", 0x30002000),
        ("def", 5),
        ("switch", 42),
        ("reveal", 0x30002000, 1, 0x999),
    ], calls
    cases += 1

    # 3. Saved layer == 7 -> restores layer 7 after reveal.
    calls.clear()
    engine.w32(cur_layer_obj, 7)
    engine.call(0x459150, 0x30003000, limit=CALL_LIMIT)
    assert calls == [
        ("lvl", 0x30003000),
        ("def", 5),
        ("switch", 42),
        ("reveal", 0x30003000, 1, 0x999),
        ("switch", 7),
    ], calls
    cases += 1
    return cases


def check_hud_level_and_ip(engine):
    """FUN_0045a050 (level name) and FUN_0045a120 (IP line) draw right-aligned and advance Y by 0x10."""
    room_ret = [0]
    calls = []

    engine.hook(0x4646A0, lambda _m: (calls.append(("room",)), room_ret[0])[1], 0)
    engine.hook(0x61A1B0, lambda m: (calls.append(("lvl", m.arg(0))), 17)[1], 1)
    engine.hook(0x453E70, lambda m: (calls.append(("name", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0x20008888)[1], 0)
    engine.hook(0x40DF60, lambda _m: (calls.append(("ip",)), 0x20009999)[1], 0)
    engine.hook(0x526320, lambda m: (calls.append(("utf8", m.mu.reg_read(emu.UC_X86_REG_EDX), m.arg(0))), 0)[1], 1)
    engine.hook(0x501820, lambda m: (calls.append(("width", m.mu.reg_read(emu.UC_X86_REG_ECX))), 120)[1], 0)
    engine.hook(
        0x502320,
        lambda m: (
            calls.append((
                "draw",
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
                m.arg(1),
                m.arg(2),
            )),
            0,
        )[1],
        3,
    )

    cases = 0
    # 1. FUN_0045a050 with null room -> no draw, cursor unchanged.
    calls.clear()
    room_ret[0] = 0
    engine.w32(HUD_Y_CURSOR, 0x30)
    engine.w32(HUD_RIGHT_EDGE, 800)
    engine.call(0x45A050, limit=CALL_LIMIT)
    assert calls == [("room",)] and engine.r32(HUD_Y_CURSOR) == 0x30
    cases += 1

    # 2. FUN_0045a050 with valid room -> draws at x = 800 - 120 - 16 = 664, y = 0x30, advances y to 0x40.
    calls.clear()
    room_ret[0] = 0x30005555
    engine.call(0x45A050, limit=CALL_LIMIT)
    assert calls == [
        ("room",),
        ("lvl", 0x30005555),
        ("name", 17),
        ("width", 0x20008888),
        ("draw", 0x20008888, 664, 0x30, 4, 0),
    ], calls
    assert engine.r32(HUD_Y_CURSOR) == 0x40
    cases += 1

    # 3. FUN_0045a120 -> fetches IP, converts with max 300, draws at x = 664, y = 0x40, advances y to 0x50.
    calls.clear()
    engine.call(0x45A120, limit=CALL_LIMIT)
    assert len(calls) == 4
    assert calls[0] == ("ip",)
    assert calls[1] == ("utf8", 0x20009999, 300)
    buf_ptr = calls[2][1]
    assert calls[2] == ("width", buf_ptr)
    assert calls[3] == ("draw", buf_ptr, 664, 0x40, 4, 0)
    assert engine.r32(HUD_Y_CURSOR) == 0x50
    cases += 1
    return cases


CHECKS = (
    ("FUN_0044b7c0/0044b7f0", 0x44B7C0, check_game_info_strings),
    ("FUN_00453e70", 0x453E70, check_level_name),
    ("FUN_00459150", 0x459150, check_reveal_room),
    ("FUN_0045a050/0045a120", 0x45A050, check_hud_level_and_ip),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0044b7c0/0044b7f0": (
        (0x44B7CB, b"\x1f", b"\x1e"),
        (0x44B7FA, b"\x45\x02", b"\x46\x02"),
        (0x44B7C0, None, b"\xc3"),
        (0x44B7F0, None, b"\xc3"),
    ),
    "FUN_00453e70": (
        (0x453E7F, b"\x08", b"\x09"),
        (0x453EA5, b"\x6e\x01", b"\x6f\x01"),
        (0x453E70, None, b"\xc3"),
    ),
    "FUN_00459150": (
        (0x459180, b"\x01", b"\x00"),
        (0x45918B, b"\x74", b"\x75"),
        (0x459150, None, b"\xc2\x04\x00"),
    ),
    "FUN_0045a050/0045a120": (
        (0x45A092, b"\x10", b"\x20"),
        (0x45A181, b"\x10", b"\x20"),
        (0x45A050, None, b"\xc3"),
        (0x45A120, None, b"\xc3"),
    ),
}


def run_check(executable, check, patches=()):
    """Run one check in a fresh emulator after applying byte patches; return its case count."""
    engine = emu.Emu(exe=executable)
    for address, _, broken in patches:
        engine.mu.mem_write(address, broken)
        engine.mu.ctl_remove_cache(address, address + len(broken))
    return check(engine)


def main():
    """Run every check, or with --mutation-check require each patched target to fail."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", required=True, help="local game.exe 1.14d")
    parser.add_argument("--mutation-check", action="store_true", help="require every patched target to fail")
    options = parser.parse_args()
    if not options.mutation_check:
        total = 0
        for name, _, check in CHECKS:
            cases = run_check(options.exe, check)
            total += cases
            print(f"ok: {name}: {cases} cases")
        print(f"ok: {total} cases over {len(CHECKS)} checks")
        return
    caught = 0
    pristine = emu.Emu(exe=options.exe)
    for name, _, check in CHECKS:
        run_check(options.exe, check)
        for address, original, _ in MUTATIONS[name]:
            assert original is None or pristine.read(address, len(original)) == original, hex(address)
        for patch in MUTATIONS[name]:
            try:
                run_check(options.exe, check, (patch,))
            except AssertionError:
                caught += 1
                print(f"mutation {name} @{patch[0]:x}: caught")
            except RuntimeError as fault:
                raise SystemExit(f"mutation {name} @{patch[0]:x}: emulator fault, not a check failure: {fault}") from None
            except SystemExit as stop:
                if str(stop).startswith("emu:"):
                    raise SystemExit(f"mutation {name} @{patch[0]:x}: emulator fault, not a check failure: {stop}") from None
                caught += 1
                print(f"mutation {name} @{patch[0]:x}: caught")
            else:
                raise SystemExit(f"mutation {name} @{patch[0]:x}: NOT caught")
    print(f"ok: {caught} target mutations caught")


if __name__ == "__main__":
    main()
