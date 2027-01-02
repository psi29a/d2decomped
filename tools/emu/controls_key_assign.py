# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d controls key-assign WM_KEYDOWN (FUN_004a60b0) and WM_KEYUP (FUN_004a61a0).

# gaps-runs: 004a60b0 004a61a0

    uv run python controls_key_assign.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for the two keybind-capture message handlers in the
controls screen's handler table (0x72472c..0x72478c):
- FUN_004a60b0 (WM_KEYDOWN / WM_SYSKEYDOWN, stack[0] = msg, ret 4):
  returns with msg+0x18 = 0 when FUN_0044da30() != 0; skips key-repeats
  (msg+0xc & 0x40000000) straight to take; on VK_ESCAPE (0x1b) calls
  FUN_004a5d70(1), FUN_004b9a00(1, 0, 0, 0, 0), and clears DAT_00724728 = 0;
  otherwise calls FUN_00469c20(func_id, slot, vk, &conflict), and on success
  closes via FUN_004a5d70(1) + sound 2, clearing DAT_00724728 = 0 only for
  Enter (0x0d), Delete (0x2e), Backspace (0x08), or Space (0x20), else setting
  DAT_00724728 = 1. When conflict != 0, stores it at word DAT_007c02c4 and
  GetTickCount() at DAT_007c02c8; finishes by taking msg via FUN_00420290.
- FUN_004a61a0 (WM_KEYUP / WM_SYSKEYUP, stack[0] = msg, ret 4):
  returns with msg+0x18 = 0 when FUN_0044da30() != 0; when DAT_00724728 == 0
  sets DAT_00724728 = 1 and takes msg without assigning; otherwise calls
  FUN_00469c20(func_id, slot, vk, &conflict), closing + sound 2 on success,
  recording any non-zero conflict + GetTickCount(), and taking msg.

Hooked, not claimed: FUN_0044da30, FUN_004a5d70, FUN_004b9a00, FUN_00469c20,
FUN_00420290, GetTickCount. Their arguments and order are recorded and
asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("controls_key_assign.py requires assertions; do not use python -O")

ROWS_TABLE_PTR = 0x724264
SELECTED_SLOT = 0x7246D4
KEYUP_ARMED_FLAG = 0x724728
SELECTED_ROW = 0x7C02B0
CONFLICT_WORD = 0x7C02C4
CONFLICT_TICK = 0x7C02C8
IAT_GET_TICK_COUNT = 0x6CC260
CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def make_stub(engine, name, fn, nstack=0):
    """Allocate a synthetic code address inside the emulator stub page."""
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (name, lambda e: (fn(e), nstack))
    return addr


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches stdcall cleanup."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def make_msg(engine, vk_code, lparam=0):
    """Allocate a message record with unhandled markers."""
    msg = engine.alloc(0x40)
    engine.w32(msg + 0x08, vk_code)
    engine.w32(msg + 0x0C, lparam)
    engine.w32(msg + 0x18, 9)
    engine.w32(msg + 0x1C, 0xBEEF)
    return msg


def setup_hooks(engine):
    """Hook the controls-screen callees and install a synthetic 3-row binding table."""
    events = []
    leave_flag = [0]
    assign_ret = [0]
    conflict_out = [0]
    tick_now = [0x12345678]

    table = engine.alloc(0x40)
    # 10-byte rows: row 2 has func_id = 0x19 at offset 20.
    engine.w32(table + 2 * 10, 0x19)
    engine.w32(ROWS_TABLE_PTR, table)
    engine.w32(SELECTED_ROW, 2)
    engine.w32(SELECTED_SLOT, 1)

    engine.w32(IAT_GET_TICK_COUNT, make_stub(engine, "GetTickCount", lambda m: tick_now[0], 0))
    engine.hook(0x44DA30, lambda m: (events.append(("leave",)), leave_flag[0])[1], 0)
    engine.hook(0x4A5D70, lambda m: (events.append(("close", m.arg(0))), 0)[1], 1)
    engine.hook(
        0x4B9A00,
        lambda m: (
            events.append((
                "sound",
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

    def on_assign(m):
        events.append((
            "assign",
            m.mu.reg_read(emu.UC_X86_REG_ECX),
            m.mu.reg_read(emu.UC_X86_REG_EDX),
            m.arg(0),
        ))
        if conflict_out[0] != 0:
            m.mu.mem_write(m.arg(1), struct.pack("<H", conflict_out[0]))
        return assign_ret[0]

    engine.hook(0x469C20, on_assign, 2)
    engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)
    return events, leave_flag, assign_ret, conflict_out, tick_now


def check_key_down_assign(engine):
    """FUN_004a60b0: leave gate, repeat skip, Escape cancel, assign + special clear keys + conflict toast."""
    events, leave_flag, assign_ret, conflict_out, tick_now = setup_hooks(engine)
    cases = 0

    # 1. Leave flag set -> clears msg+0x18 = 0 and returns immediately.
    events.clear()
    leave_flag[0] = 1
    msg = make_msg(engine, 0x41)
    call_checked(engine, 0x4A60B0, msg)
    assert engine.r32(msg + 0x18) == 0 and events == [("leave",)]
    cases += 1

    # 2. Key-repeat bit (0x40000000) set -> takes msg only without assigning or closing.
    events.clear()
    leave_flag[0] = 0
    msg = make_msg(engine, 0x41, lparam=0x40000001)
    call_checked(engine, 0x4A60B0, msg)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert events == [("leave",), ("take", msg)]
    cases += 1

    # 3. VK_ESCAPE (0x1b) -> closes(1), sound 1, clears DAT_00724728 = 0, takes msg.
    events.clear()
    engine.w32(KEYUP_ARMED_FLAG, 1)
    msg = make_msg(engine, 0x1B)
    call_checked(engine, 0x4A60B0, msg)
    assert engine.r32(KEYUP_ARMED_FLAG) == 0
    assert events == [("leave",), ("close", 1), ("sound", 1, 0, 0, 0, 0), ("take", msg)]
    cases += 1

    # 4. Normal key ('F' = 0x46) accepted -> closes(1), sound 2, arms DAT_00724728 = 1.
    events.clear()
    assign_ret[0] = 1
    conflict_out[0] = 0
    engine.w32(KEYUP_ARMED_FLAG, 0)
    msg = make_msg(engine, 0x46)
    call_checked(engine, 0x4A60B0, msg)
    assert engine.r32(KEYUP_ARMED_FLAG) == 1
    assert events == [("leave",), ("assign", 0x19, 1, 0x46), ("close", 1), ("sound", 2, 0, 0, 0, 0), ("take", msg)]
    cases += 1

    # 5. Each special key (Enter 0x0d, Delete 0x2e, Backspace 0x08, Space 0x20) accepted -> clears DAT_00724728 = 0.
    for vk in (0x0D, 0x2E, 0x08, 0x20):
        events.clear()
        engine.w32(KEYUP_ARMED_FLAG, 1)
        msg = make_msg(engine, vk)
        call_checked(engine, 0x4A60B0, msg)
        assert engine.r32(KEYUP_ARMED_FLAG) == 0, hex(vk)
        cases += 1

    # 6. Rejected key with conflict word 0x1234 -> sets DAT_00724728 = 1, stores word + tick, no close.
    events.clear()
    assign_ret[0] = 0
    conflict_out[0] = 0x1234
    tick_now[0] = 0x55AA1122
    engine.w32(KEYUP_ARMED_FLAG, 0)
    engine.mu.mem_write(CONFLICT_WORD, b"\x00\x00")
    engine.w32(CONFLICT_TICK, 0)
    msg = make_msg(engine, 0x47)
    call_checked(engine, 0x4A60B0, msg)
    assert engine.r32(KEYUP_ARMED_FLAG) == 1
    assert engine.r16(CONFLICT_WORD) == 0x1234 and engine.r32(CONFLICT_TICK) == 0x55AA1122
    assert events == [("leave",), ("assign", 0x19, 1, 0x47), ("take", msg)]
    cases += 1
    return cases


def check_key_up_assign(engine):
    """FUN_004a61a0: leave gate, DAT_00724728 == 0 debounce, else assign + close/sound 2 + conflict toast."""
    events, leave_flag, assign_ret, conflict_out, tick_now = setup_hooks(engine)
    cases = 0

    # 1. Leave flag set -> clears msg+0x18 = 0 and returns immediately.
    events.clear()
    leave_flag[0] = 1
    msg = make_msg(engine, 0x41)
    call_checked(engine, 0x4A61A0, msg)
    assert engine.r32(msg + 0x18) == 0 and events == [("leave",)]
    cases += 1

    # 2. DAT_00724728 == 0 -> sets DAT_00724728 = 1 and takes msg without assigning.
    events.clear()
    leave_flag[0] = 0
    engine.w32(KEYUP_ARMED_FLAG, 0)
    msg = make_msg(engine, 0x41)
    call_checked(engine, 0x4A61A0, msg)
    assert engine.r32(KEYUP_ARMED_FLAG) == 1
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert events == [("leave",), ("take", msg)]
    cases += 1

    # 3. DAT_00724728 == 1, assign accepted -> closes(1), sound 2, takes msg.
    events.clear()
    assign_ret[0] = 1
    conflict_out[0] = 0
    msg = make_msg(engine, 0x48)
    call_checked(engine, 0x4A61A0, msg)
    assert events == [("leave",), ("assign", 0x19, 1, 0x48), ("close", 1), ("sound", 2, 0, 0, 0, 0), ("take", msg)]
    cases += 1

    # 4. DAT_00724728 == 1, assign rejected with conflict 0x5678 -> records word + tick, no close.
    events.clear()
    assign_ret[0] = 0
    conflict_out[0] = 0x5678
    tick_now[0] = 0x99887766
    engine.mu.mem_write(CONFLICT_WORD, b"\x00\x00")
    engine.w32(CONFLICT_TICK, 0)
    msg = make_msg(engine, 0x49)
    call_checked(engine, 0x4A61A0, msg)
    assert engine.r16(CONFLICT_WORD) == 0x5678 and engine.r32(CONFLICT_TICK) == 0x99887766
    assert events == [("leave",), ("assign", 0x19, 1, 0x49), ("take", msg)]
    cases += 1
    return cases


CHECKS = (
    ("FUN_004a60b0", 0x4A60B0, check_key_down_assign),
    ("FUN_004a61a0", 0x4A61A0, check_key_up_assign),
)

# Four real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004a60b0": (
        (0x4A60DA, b"\x40", b"\x80"),
        (0x4A60E7, b"\x1b", b"\x1c"),
        (0x4A6157, b"\x20", b"\x21"),
        (0x4A60B0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004a61a0": (
        (0x4A61C3, b"\x00", b"\x01"),
        (0x4A620B, b"\x02", b"\x03"),
        (0x4A621B, b"\xc4", b"\xc6"),
        (0x4A61A0, None, b"\xc2\x04\x00"),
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
