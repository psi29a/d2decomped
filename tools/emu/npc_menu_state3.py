# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d NPC shop state-3 reset helpers FUN_004b2900 and FUN_004b2940.

# gaps-runs: 004b2900 004b2940

    uv run python npc_menu_state3.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004b2900 (npc_menu_state3, ret 0 / tail-jump): closes confirm dialog
  DAT_007c0d67 via FUN_004b8020 when non-null and zeroes it, sets
  DAT_007c0c6b = 3, calls FUN_00487cc0 and FUN_00488f10, and tail-jumps to
  FUN_00466fe0.
- FUN_004b2940 (ret 0 / tail-jump): reads GetTickCount(); if
  now - DAT_007c0de9 <= 1000 ms sets DAT_007c0d57 = now + (min(DAT_007c0ded,
  10) + 30) * 500, else now + 100; zeroes pending shop globals (0x7c0d96,
  byte 0x7c0de0, 0x7c0de1, 0x7c0de5); and when FUN_0044db30() == 0 (single
  player) runs the same state-3 reset tail as FUN_004b2900.

Hooked, not claimed: FUN_004b8020, FUN_00487cc0, FUN_00488f10, FUN_00466fe0,
FUN_0044db30, GetTickCount. Their arguments and order are recorded and
asserted. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("npc_menu_state3.py requires assertions; do not use python -O")

DIALOG_STATE = 0x7C0C6B
NEXT_SHOP_TICK = 0x7C0D57
CONFIRM_DIALOG = 0x7C0D67
SHOP_BUSY_FLAG = 0x7C0D96
PENDING_FLAG_BYTE = 0x7C0DE0
PENDING_CLASS = 0x7C0DE1
PENDING_GUID = 0x7C0DE5
LAST_SHOP_TICK = 0x7C0DE9
RAPID_SHOP_COUNT = 0x7C0DED
IAT_GET_TICK_COUNT = 0x6CC260
CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def make_stub(engine, name, fn, nstack=0):
    """Allocate a synthetic code address inside the emulator stub page."""
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (name, lambda e: (fn(e), nstack))
    return addr


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches convention."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def hook_tail_callees(engine, events):
    """Hook the four tail callees shared by FUN_004b2900 and FUN_004b2940."""
    engine.hook(0x4B8020, lambda m: (events.append(("close_dlg", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)
    engine.hook(0x487CC0, lambda m: (events.append(("tab_last",)), 0)[1], 0)
    engine.hook(0x488F10, lambda m: (events.append(("tab_refresh",)), 0)[1], 0)
    engine.hook(0x466FE0, lambda m: (events.append(("tail_6fe0",)), 0x42)[1], 0)


def check_npc_menu_state3(engine):
    """FUN_004b2900: closes DAT_007c0d67 if non-null, sets DAT_007c0c6b = 3, calls 487cc0/488f10/466fe0."""
    events = []
    hook_tail_callees(engine, events)
    cases = 0

    # 1. Confirm dialog null -> skips FUN_004b8020, sets state 3, runs tail.
    events.clear()
    engine.w32(CONFIRM_DIALOG, 0)
    engine.w32(DIALOG_STATE, 5)
    assert call_checked(engine, 0x4B2900) == 0x42
    assert engine.r32(DIALOG_STATE) == 3 and engine.r32(CONFIRM_DIALOG) == 0
    assert events == [("tab_last",), ("tab_refresh",), ("tail_6fe0",)]
    cases += 1

    # 2. Confirm dialog non-null -> closes it, zeroes global, sets state 3, runs tail.
    events.clear()
    engine.w32(CONFIRM_DIALOG, 0x20004444)
    engine.w32(DIALOG_STATE, 4)
    assert call_checked(engine, 0x4B2900) == 0x42
    assert engine.r32(DIALOG_STATE) == 3 and engine.r32(CONFIRM_DIALOG) == 0
    assert events == [("close_dlg", 0x20004444), ("tab_last",), ("tab_refresh",), ("tail_6fe0",)]
    cases += 1
    return cases


def check_shop_watch_reset(engine):
    """FUN_004b2940: backoff cooldown formula, clears pending globals, runs state-3 tail in SP only."""
    events = []
    ticks = [0]
    game_type = [0]
    engine.w32(IAT_GET_TICK_COUNT, make_stub(engine, "GetTickCount", lambda m: ticks[0], 0))
    engine.hook(0x44DB30, lambda m: (events.append(("game_type",)), game_type[0])[1], 0)
    hook_tail_callees(engine, events)

    def seed_pending():
        engine.w32(SHOP_BUSY_FLAG, 1)
        engine.mu.mem_write(PENDING_FLAG_BYTE, b"\x01")
        engine.w32(PENDING_CLASS, 0x1111)
        engine.w32(PENDING_GUID, 0x2222)
        engine.w32(DIALOG_STATE, 5)
        engine.w32(CONFIRM_DIALOG, 0x30005555)

    def assert_pending_cleared():
        assert engine.r32(SHOP_BUSY_FLAG) == 0
        assert engine.read(PENDING_FLAG_BYTE, 1) == b"\x00"
        assert engine.r32(PENDING_CLASS) == 0
        assert engine.r32(PENDING_GUID) == 0

    cases = 0
    # 1. Multiplayer (game_type != 0), elapsed == 1001 ms (> 0x3e8) -> next_tick = now + 100, skips SP tail.
    events.clear()
    seed_pending()
    game_type[0] = 3
    engine.w32(LAST_SHOP_TICK, 5000)
    ticks[0] = 6001
    call_checked(engine, 0x4B2940)
    assert_pending_cleared()
    assert engine.r32(NEXT_SHOP_TICK) == 6101
    assert engine.r32(DIALOG_STATE) == 5 and engine.r32(CONFIRM_DIALOG) == 0x30005555
    assert events == [("game_type",)]
    cases += 1

    # 2. Multiplayer, elapsed == 1000 ms (<= 0x3e8), rapid_count == 3 -> now + (3 + 30) * 500 = now + 16500.
    events.clear()
    seed_pending()
    engine.w32(LAST_SHOP_TICK, 5000)
    engine.w32(RAPID_SHOP_COUNT, 3)
    ticks[0] = 6000
    call_checked(engine, 0x4B2940)
    assert_pending_cleared()
    assert engine.r32(NEXT_SHOP_TICK) == 6000 + 33 * 500
    cases += 1

    # 3. Single player (game_type == 0), elapsed == 500 ms, rapid_count == 15 (clamped to 10) -> now + 40 * 500 + SP tail.
    events.clear()
    seed_pending()
    game_type[0] = 0
    engine.w32(LAST_SHOP_TICK, 10000)
    engine.w32(RAPID_SHOP_COUNT, 15)
    ticks[0] = 10500
    assert call_checked(engine, 0x4B2940) == 0x42
    assert_pending_cleared()
    assert engine.r32(NEXT_SHOP_TICK) == 10500 + 40 * 500
    assert engine.r32(DIALOG_STATE) == 3 and engine.r32(CONFIRM_DIALOG) == 0
    assert events == [("game_type",), ("close_dlg", 0x30005555), ("tab_last",), ("tab_refresh",), ("tail_6fe0",)]
    cases += 1
    return cases


CHECKS = (
    ("FUN_004b2900", 0x4B2900, check_npc_menu_state3),
    ("FUN_004b2940", 0x4B2940, check_shop_watch_reset),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004b2900": (
        (0x4B2908, b"\x74", b"\x75"),
        (0x4B291F, b"\x03", b"\x04"),
        (0x4B2900, None, b"\xc3"),
    ),
    "FUN_004b2940": (
        (0x4B2950, b"\xe8\x03", b"\xe7\x03"),
        (0x4B2958, b"\x64", b"\x65"),
        (0x4B296C, b"\x0a", b"\x09"),
        (0x4B2940, None, b"\xc3"),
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
