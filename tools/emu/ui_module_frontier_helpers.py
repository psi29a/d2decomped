# SPDX-License-Identifier: GPL-3.0-or-later
"""Run six game.exe 1.14d UI-module frontier helpers on synthetic state.

# gaps-runs: 0046a840 0046a940 00498a20 004b9890 004ba950 004ba9d0

    uv run python ui_module_frontier_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_0046a840 (stack[0] = msg, ret 4): WM_KEYDOWN / WM_SYSKEYDOWN action
  dispatcher. Skips key-repeats (msg+0xc & 0x40000000), scans 114 ten-byte
  bindings at 0x7a6f90..0x7a7403, skips VK_F4 (0x73) when Alt is down
  (GetKeyState(0x12) < 0), enforces DAT_007a7418 == 2 against the action
  table's +8 flag (0x7126a0 + id*12), checks IsBadCodePtr, invokes the +0
  handler (0x712698 + id*12), and marks msg handled via FUN_00420290.
- FUN_0046a940 (stack[0] = msg, ret 4): WM_KEYUP / WM_SYSKEYUP action
  dispatcher. Same binding scan and mode-2 gate, invoking the +4 handler
  (0x71269c + id*12) and marking msg handled via FUN_00420290.
- FUN_00498a20 (EDX = item_row, stack[0] = unit, stack[1] = item_unit, ret 8):
  if row+0x129 == 1 or row+0x12a == 1 calls FUN_0049ff90(ecx=item_unit) and
  returns 0; else if row+0x11d != 1 calls FUN_004cb9c0(ecx=unit, edx=0x14)
  and returns 0; else returns 1.
- FUN_004b9890 (ECX = sound_id, stack[0] = unit, ret 4, float in ST0): looks
  up sound row via FUN_00481860; row+0x47 == 4 returns 0.0; row+0x60 == 0xca
  checks FUN_00481920(FUN_004817a0())+0x18 != 0 for 0.5 else 0.0; otherwise
  returns 0.5 if FUN_00622aa0(FUN_00463dd0(), unit, 2) != 0 else 0.0.
- FUN_004ba950 (ECX = skip_group1, EDX = skip_group2, ret 0): walks playing
  sounds at DAT_007c5458; for each sound with id in 0x34..0x47 whose
  FUN_00481890(id) is neither skip_group1 nor skip_group2, sets slot+0x3d = 1
  and, when row+0x40 != 0 and slot+0x30 == 1, calls
  FUN_004b9ef0(ecx=slot+8, edx=0, 0, row+0x40).
- FUN_004ba9d0 (ECX = skip_group1, EDX = skip_group2, ret 0): same as
  FUN_004ba950 for sound ids 0x48..0xc9.

Hooked, not claimed: FUN_00420290, FUN_0049ff90, FUN_004cb9c0, FUN_00481860,
FUN_00481890, FUN_004817a0, FUN_00481920, FUN_00463dd0, FUN_00622aa0,
FUN_004b9ef0, GetKeyState, IsBadCodePtr, and synthetic key-action handlers.
Their arguments and order are recorded and asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("ui_module_frontier_helpers.py requires assertions; do not use python -O")

KEY_ACTION_TABLE = 0x712698
KEY_BINDINGS_BASE = 0x7A6F90
KEY_BINDINGS_COUNT = 114
KEY_MODE_FLAG = 0x7A7418
PLAYING_SOUNDS_HEAD = 0x7C5458
IAT_IS_BAD_CODE_PTR = 0x6CC34C
IAT_GET_KEY_STATE = 0x6CC45C
CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches stdcall/fastcall cleanup."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def make_stub(engine, name, fn, nstack=0):
    """Allocate a synthetic code address inside the emulator stub page."""
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (name, lambda e: (fn(e), nstack))
    return addr


def make_msg(engine, vk_code, lparam=0):
    """Allocate a Win32 key message record with unhandled markers."""
    msg = engine.alloc(0x40)
    engine.w32(msg + 0x08, vk_code)
    engine.w32(msg + 0x0C, lparam)
    engine.w32(msg + 0x18, 0)
    engine.w32(msg + 0x1C, 0xBEEF)
    return msg


def clear_bindings(engine):
    """Reset the 114-entry key-binding table at 0x7a6f90 so tests control matches."""
    for index in range(KEY_BINDINGS_COUNT):
        entry = KEY_BINDINGS_BASE + index * 10
        engine.w32(entry, 0xFFFF)
        engine.mu.mem_write(entry + 4, b"\x00" * 6)


def write_binding(engine, index, func_id, vk_code):
    """Write one 10-byte binding entry {u32 func_id, u16 vk_code, ...}."""
    entry = KEY_BINDINGS_BASE + index * 10
    engine.w32(entry, func_id)
    engine.mu.mem_write(entry + 4, struct.pack("<H", vk_code))


def check_key_down(engine):
    """FUN_0046a840: key-repeat skip, Alt+F4 skip, mode-2 gate, action dispatch + take."""
    events = []
    alt_state = [0]
    engine.w32(IAT_IS_BAD_CODE_PTR, make_stub(engine, "IsBadCodePtr", lambda m: 0, 1))
    engine.w32(
        IAT_GET_KEY_STATE,
        make_stub(engine, "GetKeyState", lambda m: (events.append(("keystate", m.arg(0))), alt_state[0])[1], 1),
    )
    engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)

    act0 = make_stub(engine, "act0_down", lambda m: (events.append(("act0_down",)), 0)[1], 0)
    act1 = make_stub(engine, "act1_down", lambda m: (events.append(("act1_down",)), 0)[1], 0)
    engine.w32(KEY_ACTION_TABLE + 0 * 12 + 0, act0)
    engine.w32(KEY_ACTION_TABLE + 0 * 12 + 8, 0)
    engine.w32(KEY_ACTION_TABLE + 1 * 12 + 0, act1)
    engine.w32(KEY_ACTION_TABLE + 1 * 12 + 8, 1)

    clear_bindings(engine)
    write_binding(engine, 0, 0, 0x73)  # F4 -> func 0 (mode-2 flag 0)
    write_binding(engine, 1, 1, 0x41)  # 'A' -> func 1 (mode-2 flag 1)
    cases = 0

    # 1. Key-repeat bit (0x40000000) set -> returns immediately.
    events.clear()
    engine.w32(KEY_MODE_FLAG, 1)
    msg = make_msg(engine, 0x41, lparam=0x40000001)
    call_checked(engine, 0x46A840, msg)
    assert events == [] and engine.r32(msg + 0x18) == 0
    cases += 1

    # 2. VK_F4 (0x73) with Alt down (GetKeyState(0x12) = 0x8000) -> skipped.
    events.clear()
    alt_state[0] = 0x8000
    msg = make_msg(engine, 0x73, lparam=0)
    call_checked(engine, 0x46A840, msg)
    assert events == [("keystate", 0x12)] and engine.r32(msg + 0x18) == 0
    cases += 1

    # 3. VK_F4 with Alt up, mode == 2, func 0 has +8 flag == 0 -> gated off.
    events.clear()
    alt_state[0] = 0
    engine.w32(KEY_MODE_FLAG, 2)
    msg = make_msg(engine, 0x73, lparam=0)
    call_checked(engine, 0x46A840, msg)
    assert events == [("keystate", 0x12)] and engine.r32(msg + 0x18) == 0
    cases += 1

    # 4. 'A' in mode == 2 (func 1 has +8 flag == 1) -> fires act1_down and takes msg.
    events.clear()
    msg = make_msg(engine, 0x41, lparam=0)
    call_checked(engine, 0x46A840, msg)
    assert events == [("act1_down",), ("take", msg)]
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    cases += 1

    # 5. Unbound key -> returns without taking msg.
    events.clear()
    msg = make_msg(engine, 0x5A, lparam=0)
    call_checked(engine, 0x46A840, msg)
    assert events == [] and engine.r32(msg + 0x18) == 0
    cases += 1
    return cases


def check_key_up(engine):
    """FUN_0046a940: scans bindings for key-up handler (+4), applies mode-2 gate, dispatches + takes msg."""
    events = []
    engine.w32(IAT_IS_BAD_CODE_PTR, make_stub(engine, "IsBadCodePtr", lambda m: 0, 1))
    engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)

    act0_up = make_stub(engine, "act0_up", lambda m: (events.append(("act0_up",)), 0)[1], 0)
    act1_up = make_stub(engine, "act1_up", lambda m: (events.append(("act1_up",)), 0)[1], 0)
    engine.w32(KEY_ACTION_TABLE + 0 * 12 + 4, act0_up)
    engine.w32(KEY_ACTION_TABLE + 0 * 12 + 8, 0)
    engine.w32(KEY_ACTION_TABLE + 1 * 12 + 4, act1_up)
    engine.w32(KEY_ACTION_TABLE + 1 * 12 + 8, 1)

    clear_bindings(engine)
    write_binding(engine, 0, 0, 0x42)  # 'B' -> func 0 (mode-2 flag 0)
    write_binding(engine, 1, 1, 0x43)  # 'C' -> func 1 (mode-2 flag 1)
    cases = 0

    # 1. Mode == 2, func 0 (+8 == 0) -> gated off.
    events.clear()
    engine.w32(KEY_MODE_FLAG, 2)
    msg = make_msg(engine, 0x42)
    call_checked(engine, 0x46A940, msg)
    assert events == [] and engine.r32(msg + 0x18) == 0
    cases += 1

    # 2. Mode == 1, func 0 -> fires act0_up and takes msg.
    events.clear()
    engine.w32(KEY_MODE_FLAG, 1)
    msg = make_msg(engine, 0x42)
    call_checked(engine, 0x46A940, msg)
    assert events == [("act0_up",), ("take", msg)]
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    cases += 1

    # 3. Mode == 2, func 1 (+8 == 1) -> fires act1_up and takes msg.
    events.clear()
    engine.w32(KEY_MODE_FLAG, 2)
    msg = make_msg(engine, 0x43)
    call_checked(engine, 0x46A940, msg)
    assert events == [("act1_up",), ("take", msg)]
    cases += 1
    return cases


def check_item_use_check(engine):
    """FUN_00498a20: +0x129/+0x12a -> item_text_select (0); !+0x11d -> voice 0x14 (0); else 1."""
    calls = []
    engine.hook(0x49FF90, lambda m: (calls.append(("select", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)
    engine.hook(
        0x4CB9C0,
        lambda m: (calls.append(("voice", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        0,
    )

    row = engine.alloc(0x140)
    cases = 0

    # 1. +0x129 == 1 -> FUN_0049ff90(item_unit), returns 0.
    calls.clear()
    engine.mu.mem_write(row, b"\x00" * 0x140)
    engine.mu.mem_write(row + 0x129, b"\x01")
    result = call_checked(engine, 0x498A20, 0x30001000, 0x30002000, edx=row)
    assert result == 0 and calls == [("select", 0x30002000)]
    cases += 1

    # 2. +0x12a == 1 -> FUN_0049ff90(item_unit), returns 0.
    calls.clear()
    engine.mu.mem_write(row, b"\x00" * 0x140)
    engine.mu.mem_write(row + 0x12A, b"\x01")
    result = call_checked(engine, 0x498A20, 0x30001000, 0x30002000, edx=row)
    assert result == 0 and calls == [("select", 0x30002000)]
    cases += 1

    # 3. Neither +0x129/+0x12a, and +0x11d != 1 -> FUN_004cb9c0(unit, 0x14), returns 0.
    calls.clear()
    engine.mu.mem_write(row, b"\x00" * 0x140)
    result = call_checked(engine, 0x498A20, 0x30001000, 0x30002000, edx=row)
    assert result == 0 and calls == [("voice", 0x30001000, 0x14)]
    cases += 1

    # 4. +0x11d == 1 -> no calls, returns 1.
    calls.clear()
    engine.mu.mem_write(row + 0x11D, b"\x01")
    result = call_checked(engine, 0x498A20, 0x30001000, 0x30002000, edx=row)
    assert result == 1 and calls == []
    cases += 1
    return cases


def pop_st0_f32(engine, snippet, out_cell):
    """Pop x87 ST(0) as an IEEE-754 float32 via `fstp dword [ecx]; ret`."""
    engine.call(snippet, ecx=out_cell, limit=16, require_return=True)
    return struct.unpack("<f", engine.read(out_cell, 4))[0]


def check_sound_start_volume(engine):
    """FUN_004b9890: returns 0.5 or 0.0 in ST(0) based on sound row channel/group and LOS."""
    row_ret = [0]
    env_ret = [0]
    los_ret = [0]
    calls = []

    engine.hook(0x481860, lambda m: (calls.append(("row", m.mu.reg_read(emu.UC_X86_REG_ECX))), row_ret[0])[1], 0)
    engine.hook(0x4817A0, lambda m: (calls.append(("env_id",)), 0x12)[1], 0)
    engine.hook(0x481920, lambda m: (calls.append(("env_row", m.mu.reg_read(emu.UC_X86_REG_ECX))), env_ret[0])[1], 0)
    engine.hook(0x463DD0, lambda m: (calls.append(("player",)), 0x40001000)[1], 0)
    engine.hook(0x622AA0, lambda m: (calls.append(("los", m.arg(0), m.arg(1), m.arg(2))), los_ret[0])[1], 3)

    snippet = engine.alloc(16)
    engine.mu.mem_write(snippet, b"\xd9\x19\xc3")  # fstp dword ptr [ecx]; ret
    out_cell = engine.alloc(8)
    row = engine.alloc(0x80)
    env = engine.alloc(0x40)
    cases = 0

    # 1. Row with +0x47 == 4 -> returns 0.0 immediately without LOS.
    calls.clear()
    engine.mu.mem_write(row, b"\x00" * 0x80)
    engine.w32(row + 0x47, 4)
    row_ret[0] = row
    call_checked(engine, 0x4B9890, 0x50002000, ecx=9)
    assert pop_st0_f32(engine, snippet, out_cell) == 0.0 and calls == [("row", 9)]
    cases += 1

    # 2. Row with +0x60 == 0xca and env+0x18 == 1 -> returns 0.5.
    calls.clear()
    engine.mu.mem_write(row, b"\x00" * 0x80)
    engine.w32(row + 0x60, 0xCA)
    engine.mu.mem_write(env, b"\x00" * 0x40)
    engine.mu.mem_write(env + 0x18, b"\x01")
    row_ret[0] = row
    env_ret[0] = env
    call_checked(engine, 0x4B9890, 0x50002000, ecx=10)
    assert pop_st0_f32(engine, snippet, out_cell) == 0.5
    assert calls == [("row", 10), ("env_id",), ("env_row", 0x12)]
    cases += 1

    # 3. Row with +0x60 == 0xca and env+0x18 == 0 -> returns 0.0.
    calls.clear()
    engine.mu.mem_write(env + 0x18, b"\x00")
    call_checked(engine, 0x4B9890, 0x50002000, ecx=10)
    assert pop_st0_f32(engine, snippet, out_cell) == 0.0
    cases += 1

    # 4. Null row, LOS(player, target, 2) == 1 -> returns 0.5.
    calls.clear()
    row_ret[0] = 0
    los_ret[0] = 1
    call_checked(engine, 0x4B9890, 0x50002000, ecx=11)
    assert pop_st0_f32(engine, snippet, out_cell) == 0.5
    assert calls == [("row", 11), ("player",), ("los", 0x40001000, 0x50002000, 2)]
    cases += 1

    # 5. Null row, LOS == 0 -> returns 0.0.
    calls.clear()
    los_ret[0] = 0
    call_checked(engine, 0x4B9890, 0x50002000, ecx=11)
    assert pop_st0_f32(engine, snippet, out_cell) == 0.0
    cases += 1
    return cases


def make_sounds_stop_checker(addr, lo_id, hi_id):
    """Build a checker for FUN_004ba950 (0x34..0x47) or FUN_004ba9d0 (0x48..0xc9)."""
    def check(engine):
        fades = []
        group_map = {}
        row_map = {}

        engine.hook(0x481890, lambda m: group_map[m.mu.reg_read(emu.UC_X86_REG_ECX)], 0)
        engine.hook(0x481860, lambda m: row_map[m.mu.reg_read(emu.UC_X86_REG_ECX)], 0)
        engine.hook(
            0x4B9EF0,
            lambda m: (
                fades.append((
                    m.mu.reg_read(emu.UC_X86_REG_ECX),
                    m.mu.reg_read(emu.UC_X86_REG_EDX),
                    m.arg(0),
                    m.arg(1),
                )),
                0,
            )[1],
            2,
        )

        # Build 5 playing slots:
        # 0: id == lo_id, group 3, state 1, fade 7 -> flagged + faded
        # 1: id == hi_id, group 3, state 0, fade 7 -> flagged only (state != 1)
        # 2: id == lo_id, group 1 (skip1) -> untouched
        # 3: id == lo_id - 1 (below range), group 3 -> untouched
        # 4: id == hi_id + 1 (above range), group 3 -> untouched
        specs = [
            (lo_id, 0x1001, 3, 1, 7),
            (hi_id, 0x1002, 3, 0, 7),
            (lo_id + 1, 0x1003, 1, 1, 7),
            (lo_id - 1, 0x1004, 3, 1, 7),
            (hi_id + 1, 0x1005, 3, 1, 7),
        ]
        slots = []
        head = 0
        for sound_id, serial, group, state, fade_byte in reversed(specs):
            slot = engine.alloc(0x60)
            engine.w32(slot + 0x04, sound_id)
            engine.w32(slot + 0x08, serial)
            engine.w32(slot + 0x30, state)
            engine.w32(slot + 0x3D, 0)
            row = engine.alloc(0x60)
            engine.mu.mem_write(row + 0x40, bytes((fade_byte,)))
            group_map[sound_id] = group
            row_map[sound_id] = row
            node = engine.alloc(8)
            engine.w32(node, slot)
            engine.w32(node + 4, head)
            head = node
            slots.append(slot)
        slots.reverse()

        cases = 0
        # 1. Empty list -> no fades.
        fades.clear()
        engine.w32(PLAYING_SOUNDS_HEAD, 0)
        call_checked(engine, addr, ecx=1, edx=2)
        assert fades == []
        cases += 1

        # 2. 5-slot list -> flags lo_id & hi_id, fades only lo_id (state == 1).
        fades.clear()
        engine.w32(PLAYING_SOUNDS_HEAD, head)
        call_checked(engine, addr, ecx=1, edx=2)
        flags = [engine.r32(slot + 0x3D) for slot in slots]
        assert flags == [1, 1, 0, 0, 0], flags
        assert fades == [(0x1001, 0, 0, 7)], fades
        cases += 1
        return cases

    return check


CHECKS = (
    ("FUN_0046a840", 0x46A840, check_key_down),
    ("FUN_0046a940", 0x46A940, check_key_up),
    ("FUN_00498a20", 0x498A20, check_item_use_check),
    ("FUN_004b9890", 0x4B9890, check_sound_start_volume),
    ("FUN_004ba950", 0x4BA950, make_sounds_stop_checker(0x4BA950, 0x34, 0x47)),
    ("FUN_004ba9d0", 0x4BA9D0, make_sounds_stop_checker(0x4BA9D0, 0x48, 0xC9)),
)

# Two real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0046a840": (
        (0x46A84D, b"\x40", b"\x80"),
        (0x46A840, None, b"\xc2\x04\x00"),
    ),
    "FUN_0046a940": (
        (0x46A996, b"\x02", b"\x03"),
        (0x46A940, None, b"\xc2\x04\x00"),
    ),
    "FUN_00498a20": (
        (0x498A68, b"\x13", b"\x14"),
        (0x498A20, None, b"\xc2\x08\x00"),
    ),
    "FUN_004b9890": (
        (0x4B989F, b"\x04", b"\x05"),
        (0x4B9890, None, b"\xd9\xee\xc2\x04\x00"),
    ),
    "FUN_004ba950": (
        (0x4BA991, b"\x34", b"\x35"),
        (0x4BA950, None, b"\xc3"),
    ),
    "FUN_004ba9d0": (
        (0x4BAA11, b"\x48", b"\x49"),
        (0x4BA9D0, None, b"\xc3"),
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
