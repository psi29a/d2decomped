# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d server-frame 5-act room walkers FUN_0053a820 and FUN_0053b000.

# gaps-runs: 0053a820 0053b000

    uv run python server_act_room_walkers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_0053a820 (ECX = game, ret 0): walks acts 0..4 at game+0xbc; for each
  non-null act with *(act + 0x58) != 0, iterates rooms from FUN_0061a180(act)
  via +0x7c calling FUN_0061a2c0(room), then clears *(act + 0x58) = 0.
- FUN_0053b000 (ECX = game, ret 0): walks acts 0..4 at game+0xbc; for each
  non-null act with *act != 0, iterates rooms from FUN_0061a180(act) via +0x7c,
  for each room iterates units at +0x1c via +0xe0 calling FUN_00553220(game,
  unit) and then FUN_0064c160(room), and clears *act = 0; ends with
  FUN_0053fae0(game).

Hooked, not claimed: FUN_0061a180, FUN_0061a2c0, FUN_00553220, FUN_0064c160,
FUN_0053fae0. Their arguments and order are recorded and asserted. d2d is not
compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("server_act_room_walkers.py requires assertions; do not use python -O")

CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches convention."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def check_act_rooms_cleanup(engine):
    """FUN_0053a820: walks all 5 acts at game+0xbc, processes dirty (+0x58) rooms via +0x7c, clears +0x58."""
    game = engine.alloc(0x100)
    act0 = engine.alloc(0x80)  # dirty (+0x58 = 1), 2 rooms
    act1 = engine.alloc(0x80)  # clean (+0x58 = 0) -> skipped
    act4 = engine.alloc(0x80)  # Act 5 dirty (+0x58 = 1), 1 room

    r0_a = engine.alloc(0x90)
    r0_b = engine.alloc(0x90)
    r4_a = engine.alloc(0x90)
    engine.w32(r0_a + 0x7C, r0_b)
    engine.w32(r0_b + 0x7C, 0)
    engine.w32(r0_a + 0x78, 0)
    engine.w32(r4_a + 0x7C, 0)

    engine.w32(game + 0xBC + 0 * 4, act0)
    engine.w32(game + 0xBC + 1 * 4, act1)
    engine.w32(game + 0xBC + 2 * 4, 0)
    engine.w32(game + 0xBC + 3 * 4, 0)
    engine.w32(game + 0xBC + 4 * 4, act4)

    room_head = {act0: r0_a, act1: r0_a, act4: r4_a}
    events = []
    engine.hook(0x61A180, lambda m: (events.append(("first_room", m.arg(0))), room_head[m.arg(0)])[1], 1)
    engine.hook(0x61A2C0, lambda m: (events.append(("clean_room", m.arg(0))), 0)[1], 1)

    cases = 0
    # 1. All acts clean -> no room calls.
    events.clear()
    engine.w32(act0 + 0x58, 0)
    engine.w32(act0 + 0x5C, 0)
    engine.w32(act1 + 0x58, 0)
    engine.w32(act4 + 0x58, 0)
    call_checked(engine, 0x53A820, ecx=game)
    assert events == []
    cases += 1

    # 2. Act 0 (2 rooms) and Act 4 (1 room) dirty, Act 1 clean -> cleans 3 rooms and clears +0x58 on Act 0 & 4.
    events.clear()
    engine.w32(act0 + 0x58, 1)
    engine.w32(act0 + 0x5C, 0)
    engine.w32(act1 + 0x58, 0)
    engine.w32(act4 + 0x58, 1)
    call_checked(engine, 0x53A820, ecx=game)
    assert (engine.r32(act0 + 0x58), engine.r32(act4 + 0x58)) == (0, 0)
    assert events == [
        ("first_room", act0),
        ("clean_room", r0_a),
        ("clean_room", r0_b),
        ("first_room", act4),
        ("clean_room", r4_a),
    ], events
    cases += 1
    return cases


def check_act_rooms_unit_flush(engine):
    """FUN_0053b000: walks all 5 acts (*act != 0), flushes room units (+0x1c/+0xe0) + FUN_0064c160, then FUN_0053fae0."""
    game = engine.alloc(0x100)
    act0 = engine.alloc(0x40)
    act1 = engine.alloc(0x40)
    act4 = engine.alloc(0x40)

    u1 = engine.alloc(0x100)
    u2 = engine.alloc(0x100)
    u3 = engine.alloc(0x100)
    engine.w32(u1 + 0xE0, u2)
    engine.w32(u1 + 0xE4, 0)
    engine.w32(u2 + 0xE0, 0)
    engine.w32(u3 + 0xE0, 0)

    r0 = engine.alloc(0x90)
    r4 = engine.alloc(0x90)
    engine.w32(r0 + 0x1C, u1)
    engine.w32(r0 + 0x20, 0)
    engine.w32(r0 + 0x7C, 0)
    engine.w32(r4 + 0x1C, u3)
    engine.w32(r4 + 0x20, 0)
    engine.w32(r4 + 0x7C, 0)

    engine.w32(game + 0xBC + 0 * 4, act0)
    engine.w32(game + 0xBC + 1 * 4, act1)
    engine.w32(game + 0xBC + 2 * 4, 0)
    engine.w32(game + 0xBC + 3 * 4, 0)
    engine.w32(game + 0xBC + 4 * 4, act4)

    room_head = {act0: r0, act1: r0, act4: r4}
    events = []
    engine.hook(0x61A180, lambda m: room_head[m.arg(0)], 1)
    engine.hook(
        0x553220,
        lambda m: (events.append(("unit", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        0,
    )
    engine.hook(0x64C160, lambda m: (events.append(("room_end", m.arg(0))), 0)[1], 1)
    engine.hook(0x53FAE0, lambda m: (events.append(("post", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)

    cases = 0
    # 1. All acts clean (*act == 0) -> calls only FUN_0053fae0(game).
    events.clear()
    engine.w32(act0, 0)
    engine.w32(act1, 0)
    engine.w32(act4, 0)
    call_checked(engine, 0x53B000, ecx=game)
    assert events == [("post", game)]
    cases += 1

    # 2. Act 0 (u1 -> u2) and Act 4 (u3) dirty -> flushes units, rooms, clears *act, ends with FUN_0053fae0.
    events.clear()
    engine.w32(act0, 1)
    engine.w32(act1, 0)
    engine.w32(act4, 1)
    call_checked(engine, 0x53B000, ecx=game)
    assert (engine.r32(act0), engine.r32(act4)) == (0, 0)
    assert events == [
        ("unit", game, u1),
        ("unit", game, u2),
        ("room_end", r0),
        ("unit", game, u3),
        ("room_end", r4),
        ("post", game),
    ], events
    cases += 1
    return cases


CHECKS = (
    ("FUN_0053a820", 0x53A820, check_act_rooms_cleanup),
    ("FUN_0053b000", 0x53B000, check_act_rooms_unit_flush),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0053a820": (
        (0x53A830, b"\x05", b"\x04"),
        (0x53A83C, b"\x58", b"\x5c"),
        (0x53A858, b"\x7c", b"\x78"),
        (0x53A820, None, b"\xc3"),
    ),
    "FUN_0053b000": (
        (0x53B017, b"\x05", b"\x04"),
        (0x53B039, b"\x1c", b"\x20"),
        (0x53B04B, b"\xe0", b"\xe4"),
        (0x53B000, None, b"\xc3"),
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
        print(f"ok: {total} cases over {len(CHECKS)} functions")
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
