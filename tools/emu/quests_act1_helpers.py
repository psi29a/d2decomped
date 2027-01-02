# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d Act 1 helpers FUN_004b2020 (Identify All wait box) and FUN_005945f0 (Cain portal flag).

# gaps-runs: 004b2020 005945f0

    uv run python quests_act1_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004b2020 (ret 0): closes existing menu DAT_007c0d6b via FUN_004b8020 if
  non-null, computes box position via FUN_004b1c80, opens wait box
  DAT_007c0d67 via FUN_004b7eb0(x, y, 0x4b1dc0, 0, 0, 0, 1, 0, 0, 0, 1), sets
  timeout DAT_007c0d53 = GetTickCount() + 60000 and DAT_007c0d57 = 0, formats
  string 0xd19 via FUN_00524a30 + FUN_004b85f0, sets DAT_007c0c6b = 10,
  DAT_007c0d31 = 4, DAT_007c0d96 = 0, sends C->S 0x34 with DAT_007c0d25 via
  FUN_00478680, and returns 1.
- FUN_005945f0 (ECX = game, ret 0): looks up quest 4 via FUN_00543640(game, 4)
  and, if non-null, writes byte 1 at *(*(quest + 0x18)) + 0x92.

Hooked, not claimed: FUN_004b8020, FUN_004b1c80, FUN_004b7eb0, FUN_004b8370,
FUN_00524a30, FUN_004b85f0, FUN_00478680, FUN_00543640, GetTickCount. Their
arguments and order are recorded and asserted. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("quests_act1_helpers.py requires assertions; do not use python -O")

DIALOG_STATE = 0x7C0C6B
NPC_GUID = 0x7C0D25
WAIT_KIND = 0x7C0D31
WAIT_TIMEOUT = 0x7C0D53
NEXT_SHOP_TICK = 0x7C0D57
WAIT_DIALOG = 0x7C0D67
OPEN_MENU = 0x7C0D6B
SHOP_BUSY = 0x7C0D96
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


def check_identify_all_request(engine):
    """FUN_004b2020: opens 60 s wait box, formats string 0xd19, sets state 10, sends C->S 0x34."""
    events = []
    ticks = [25000]
    engine.w32(IAT_GET_TICK_COUNT, make_stub(engine, "GetTickCount", lambda m: ticks[0], 0))
    engine.hook(0x4B8020, lambda m: (events.append(("close", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)

    def on_pos(m):
        pos_ptr = m.mu.reg_read(emu.UC_X86_REG_ESI)
        m.w32(pos_ptr, 320)
        m.w32(pos_ptr + 4, 240)
        events.append(("pos",))
        return 0

    engine.hook(0x4B1C80, on_pos, 0)
    engine.hook(
        0x4B7EB0,
        lambda m: (
            events.append((
                "open_box",
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                tuple(m.arg(i) for i in range(9)),
            )),
            0x40008888,
        )[1],
        9,
    )
    engine.hook(
        0x4B8370,
        lambda m: (events.append(("dlg_init", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        0,
    )
    engine.hook(0x524A30, lambda m: (events.append(("str", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0x5000D190)[1], 0)
    engine.hook(
        0x4B85F0,
        lambda m: (
            events.append((
                "add_line",
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                tuple(m.arg(i) for i in range(6)),
            )),
            0,
        )[1],
        6,
    )
    engine.hook(
        0x478680,
        lambda m: (
            events.append(("send", m.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFF, m.mu.reg_read(emu.UC_X86_REG_EDX))),
            0,
        )[1],
        0,
    )

    cases = 0
    # 1. Existing open menu DAT_007c0d6b != 0 -> closed first, wait box opened, C->S 0x34 sent.
    events.clear()
    engine.w32(OPEN_MENU, 0x30001111)
    engine.w32(WAIT_DIALOG, 0)
    engine.w32(NPC_GUID, 0x778899AA)
    engine.w32(NEXT_SHOP_TICK, 999)
    engine.w32(SHOP_BUSY, 1)
    assert call_checked(engine, 0x4B2020) == 1
    assert engine.r32(OPEN_MENU) == 0
    assert engine.r32(WAIT_DIALOG) == 0x40008888
    assert engine.r32(WAIT_TIMEOUT) == 25000 + 60000
    assert engine.r32(NEXT_SHOP_TICK) == 0
    assert engine.r32(DIALOG_STATE) == 10
    assert engine.r32(WAIT_KIND) == 4
    assert engine.r32(SHOP_BUSY) == 0
    assert events == [
        ("close", 0x30001111),
        ("pos",),
        ("open_box", 320, 240, (0x4B1DC0, 0, 0, 0, 1, 0, 0, 0, 1)),
        ("dlg_init", 0x40008888, 0),
        ("str", 0xD19),
        ("add_line", 0x40008888, 0x5000D190, (0xF, 0, 0, 1, 0, 0)),
        ("send", 0x34, 0x778899AA),
    ], events
    cases += 1

    # 2. No prior open menu (DAT_007c0d6b == 0) -> skips close, opens box and sends C->S 0x34.
    events.clear()
    engine.w32(OPEN_MENU, 0)
    engine.w32(WAIT_DIALOG, 0)
    assert call_checked(engine, 0x4B2020) == 1
    assert events[0] == ("pos",) and events[-1] == ("send", 0x34, 0x778899AA)
    cases += 1
    return cases


def check_cain_portal_flag(engine):
    """FUN_005945f0: looks up quest 4 via FUN_00543640(game, 4) and sets *(*(quest+0x18)+0x92) = 1."""
    qstate = engine.alloc(0x20)
    qdata = engine.alloc(0xA0)
    engine.w32(qstate + 0x18, qdata)
    quest_ret = [0]
    seen = []

    engine.hook(
        0x543640,
        lambda m: (seen.append((m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), quest_ret[0])[1],
        0,
    )

    cases = 0
    # 1. Null quest -> no write.
    seen.clear()
    quest_ret[0] = 0
    engine.mu.mem_write(qdata + 0x92, b"\x00\x00")
    call_checked(engine, 0x5945F0, ecx=0x20001000)
    assert seen == [(0x20001000, 4)] and engine.read(qdata + 0x92, 2) == b"\x00\x00"
    cases += 1

    # 2. Valid quest -> sets byte +0x92 = 1 and leaves +0x93 untouched.
    seen.clear()
    quest_ret[0] = qstate
    call_checked(engine, 0x5945F0, ecx=0x20001000)
    assert seen == [(0x20001000, 4)] and engine.read(qdata + 0x92, 2) == b"\x01\x00"
    cases += 1
    return cases


CHECKS = (
    ("FUN_004b2020", 0x4B2020, check_identify_all_request),
    ("FUN_005945f0", 0x5945F0, check_cain_portal_flag),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004b2020": (
        (0x4B20A0, b"\x60\xea", b"\x61\xea"),
        (0x4B20BF, b"\x19\x0d", b"\x1a\x0d"),
        (0x4B20DC, b"\x34", b"\x35"),
        (0x4B2020, None, b"\x33\xc0\xc3"),
    ),
    "FUN_005945f0": (
        (0x5945F1, b"\x04", b"\x05"),
        (0x594603, b"\x92", b"\x93"),
        (0x5945F0, None, b"\xc3"),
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
