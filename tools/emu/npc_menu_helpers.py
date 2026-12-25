# SPDX-License-Identifier: GPL-3.0-or-later
"""Run six game.exe 1.14d NPC menu/talk helpers in the emulator on synthetic state.

# gaps-runs: 004b2a80 004b3470 004b34a0 004b3610 004b3830 004b3de0

    uv run python npc_menu_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004b2a80 (ECX = item_id, ret 0): clears cursor and refreshes UI
  (FUN_00466fe0 then tail-jump FUN_00487990) iff FUN_00467a10() is non-null,
  DAT_007c0d29 != 0, FUN_00463990(DAT_007c0d25, 1) != 0, cursor->type == 4
  (+0) and cursor->id == item_id (+0xc).
- FUN_004b3470 (ret 0): returns 1 iff DAT_007c0d29 != 0,
  FUN_00463990(DAT_007c0d25, 1) != 0, and DAT_007c0c6b == 1; else 0.
- FUN_004b34a0 (ret 0): returns 1 if any of the 8 NPC window globals
  0x7c0d5f..0x7c0d7b (stride 4) is non-zero, else 0.
- FUN_004b3610 (ret 0): if DAT_007c0d77 != 0, calls FUN_004b8020(DAT_007c0d77),
  invokes vtable slot 0 deleting destructor(1) on DAT_007c0d83 if non-null,
  clears DAT_007c0d83 and DAT_007c0d77; always sets DAT_007c0d31 = 5 and
  tail-jumps to FUN_004b2f50().
- FUN_004b3830 (ECX = npc_id, ret 0): calls FUN_004b3790(unit) if
  FUN_00463990(npc_id, 1) != 0, calls FUN_004ba840(DAT_007c0db8) if
  DAT_007c0db4 != 0, and clears DAT_007c0db8 and DAT_007c0db4.
- FUN_004b3de0 (ret 0): clears DAT_007c0c6b = 0, calls FUN_00487990(),
  FUN_004b3c20(DAT_007c0d25), and FUN_00455f20(ecx=8, edx=1, 0).

Hooked, not claimed: FUN_00467a10, FUN_00463990, FUN_00466fe0, FUN_00487990,
FUN_004b8020, FUN_004b2f50, FUN_004b3790, FUN_004ba840, FUN_004b3c20,
FUN_00455f20, plus a synthetic deleting-destructor vtable slot. d2d is not
compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("npc_menu_helpers.py requires assertions; do not use python -O")

TALK_FLAG = 0x7C0C6B
NPC_GUID = 0x7C0D25
NPC_ACTIVE = 0x7C0D29
MENU_STATE = 0x7C0D31
NPC_WINDOWS = (0x7C0D5F, 0x7C0D63, 0x7C0D67, 0x7C0D6B, 0x7C0D6F, 0x7C0D73, 0x7C0D77, 0x7C0D7B)
WIN_77 = 0x7C0D77
WIN_77_OBJ = 0x7C0D83
TALK_BUF_FLAG = 0x7C0DB4
TALK_BUF_PTR = 0x7C0DB8
CALL_LIMIT = 100000


def make_slot_stub(engine, handler, nstack=0):
    """Allocate a stub address in the emulator's stub table and return its pointer."""
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (f"slot_{addr:x}", lambda m: (handler(m), nstack))
    return addr


def check_cursor_item_gone(engine):
    """FUN_004b2a80: clears cursor and refreshes UI only when all 5 guards pass."""
    cursor = engine.alloc(0x20)
    cursor_ret = [cursor]
    npc_ret = [0x30001000]
    calls = []

    engine.hook(0x467A10, lambda _m: cursor_ret[0], 0)
    engine.hook(
        0x463990,
        lambda m: (
            calls.append(("find", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))),
            npc_ret[0],
        )[1],
        0,
    )
    engine.hook(0x466FE0, lambda _m: (calls.append(("clear_cursor",)), 0)[1], 0)
    engine.hook(0x487990, lambda _m: (calls.append(("refresh",)), 0)[1], 0)

    engine.w32(NPC_GUID, 0x555)
    # 1. All guards pass -> clear_cursor + refresh.
    cases = 0
    for c_ptr, active, npc, ctype, cid, arg_id, expect_clear in (
        (cursor, 1, 0x30001000, 4, 0x99, 0x99, True),
        (0, 1, 0x30001000, 4, 0x99, 0x99, False),          # null cursor
        (cursor, 0, 0x30001000, 4, 0x99, 0x99, False),     # DAT_007c0d29 == 0
        (cursor, 1, 0, 4, 0x99, 0x99, False),              # NPC not found
        (cursor, 1, 0x30001000, 1, 0x99, 0x99, False),     # cursor type != 4
        (cursor, 1, 0x30001000, 4, 0x98, 0x99, False),     # cursor id mismatch
    ):
        calls.clear()
        cursor_ret[0] = c_ptr
        npc_ret[0] = npc
        engine.w32(NPC_ACTIVE, active)
        engine.w32(cursor + 0x00, ctype)
        engine.w32(cursor + 0x0C, cid)
        engine.call(0x4B2A80, ecx=arg_id, limit=CALL_LIMIT)
        want = []
        if c_ptr != 0 and active != 0:
            want.append(("find", 0x555, 1))
        if expect_clear:
            want.extend([("clear_cursor",), ("refresh",)])
        assert calls == want, (c_ptr, active, npc, ctype, cid, calls, want)
        cases += 1
    return cases


def check_npc_talk_active(engine):
    """FUN_004b3470: returns 1 iff DAT_007c0d29 != 0, NPC found, and DAT_007c0c6b == 1."""
    npc_ret = [0]
    calls = []
    engine.hook(
        0x463990,
        lambda m: (
            calls.append(("find", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))),
            npc_ret[0],
        )[1],
        0,
    )
    engine.w32(NPC_GUID, 0x777)
    cases = (
        (0, 0x30001000, 1, 0),
        (1, 0, 1, 0),
        (1, 0x30001000, 0, 0),
        (1, 0x30001000, 2, 0),
        (1, 0x30001000, 1, 1),
    )
    for active, npc, talk_flag, want in cases:
        calls.clear()
        npc_ret[0] = npc
        engine.w32(NPC_ACTIVE, active)
        engine.w32(TALK_FLAG, talk_flag)
        got = engine.call(0x4B3470, limit=CALL_LIMIT)
        assert got == want, (active, npc, talk_flag, got)
        assert calls == ([("find", 0x777, 1)] if active else []), calls
    return len(cases)


def check_npc_menu_any_open(engine):
    """FUN_004b34a0: returns 0 iff all 8 NPC window globals 0x7c0d5f..0x7c0d7b are 0."""
    for addr in NPC_WINDOWS:
        engine.w32(addr, 0)
    assert engine.call(0x4B34A0, limit=CALL_LIMIT) == 0

    for target in NPC_WINDOWS:
        for addr in NPC_WINDOWS:
            engine.w32(addr, 1 if addr == target else 0)
        assert engine.call(0x4B34A0, limit=CALL_LIMIT) == 1, hex(target)
    return 1 + len(NPC_WINDOWS)


def check_close_window_77(engine):
    """FUN_004b3610: closes DAT_007c0d77 + deletes DAT_007c0d83 if set, sets state = 5, tail-jumps."""
    calls = []
    engine.hook(0x4B8020, lambda m: (calls.append(("close77", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)
    engine.hook(0x4B2F50, lambda _m: (calls.append(("post",)), 0)[1], 0)

    obj = engine.alloc(8)
    vtable = engine.alloc(8)
    dtor_stub = make_slot_stub(
        engine,
        lambda m: (calls.append(("dtor", m.mu.reg_read(emu.UC_X86_REG_ECX), m.arg(0))), 0)[1],
        1,
    )
    engine.w32(vtable, dtor_stub)
    engine.w32(obj, vtable)

    cases = 0
    # 1. DAT_007c0d77 == 0 -> skips close/dtor, sets MENU_STATE = 5, calls FUN_004b2f50.
    calls.clear()
    engine.w32(WIN_77, 0)
    engine.w32(WIN_77_OBJ, obj)
    engine.w32(MENU_STATE, 0)
    engine.call(0x4B3610, limit=CALL_LIMIT)
    assert (calls, engine.r32(MENU_STATE), engine.r32(WIN_77_OBJ)) == ([("post",)], 5, obj)
    cases += 1

    # 2. DAT_007c0d77 != 0, DAT_007c0d83 == 0 -> calls close77, clears WIN_77, sets state = 5.
    calls.clear()
    engine.w32(WIN_77, 0x20001111)
    engine.w32(WIN_77_OBJ, 0)
    engine.w32(MENU_STATE, 0)
    engine.call(0x4B3610, limit=CALL_LIMIT)
    assert (calls, engine.r32(WIN_77), engine.r32(MENU_STATE)) == (
        [("close77", 0x20001111), ("post",)],
        0,
        5,
    )
    cases += 1

    # 3. Both set -> calls close77, invokes vtable[0](1), clears both, sets state = 5.
    calls.clear()
    engine.w32(WIN_77, 0x20002222)
    engine.w32(WIN_77_OBJ, obj)
    engine.w32(MENU_STATE, 0)
    engine.call(0x4B3610, limit=CALL_LIMIT)
    assert (calls, engine.r32(WIN_77), engine.r32(WIN_77_OBJ), engine.r32(MENU_STATE)) == (
        [("close77", 0x20002222), ("dtor", obj, 1), ("post",)],
        0,
        0,
        5,
    )
    cases += 1
    return cases


def check_npc_cleanup(engine):
    """FUN_004b3830: cleans found NPC via FUN_004b3790, frees talk buffer if flag set, zeroes both."""
    npc_ret = [0]
    calls = []
    engine.hook(
        0x463990,
        lambda m: (
            calls.append(("find", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))),
            npc_ret[0],
        )[1],
        0,
    )
    engine.hook(0x4B3790, lambda m: (calls.append(("npc_clean", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)
    engine.hook(0x4BA840, lambda m: (calls.append(("free_buf", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)

    cases = (
        (0, 0),
        (0x30001000, 0),
        (0, 1),
        (0x30002000, 1),
    )
    for npc, has_buf in cases:
        calls.clear()
        npc_ret[0] = npc
        engine.w32(TALK_BUF_FLAG, has_buf)
        engine.w32(TALK_BUF_PTR, 0x40005555)
        engine.call(0x4B3830, ecx=0x88, limit=CALL_LIMIT)
        want = [("find", 0x88, 1)]
        if npc:
            want.append(("npc_clean", npc))
        if has_buf:
            want.append(("free_buf", 0x40005555))
        assert (calls, engine.r32(TALK_BUF_FLAG), engine.r32(TALK_BUF_PTR)) == (want, 0, 0), (npc, has_buf, calls)
    return len(cases)


def check_npc_talk_end(engine):
    """FUN_004b3de0: clears DAT_007c0c6b, calls FUN_00487990, FUN_004b3c20(guid), FUN_00455f20(8, 1, 0)."""
    calls = []
    engine.hook(0x487990, lambda _m: (calls.append(("refresh",)), 0)[1], 0)
    engine.hook(0x4B3C20, lambda m: (calls.append(("close_talk", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)
    engine.hook(
        0x455F20,
        lambda m: (
            calls.append((
                "panel",
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
            )),
            0,
        )[1],
        1,
    )

    engine.w32(TALK_FLAG, 1)
    engine.w32(NPC_GUID, 0x1234)
    engine.call(0x4B3DE0, limit=CALL_LIMIT)
    assert engine.r32(TALK_FLAG) == 0
    assert calls == [("refresh",), ("close_talk", 0x1234), ("panel", 8, 1, 0)], calls
    return 1


CHECKS = (
    ("FUN_004b2a80", 0x4B2A80, check_cursor_item_gone),
    ("FUN_004b3470", 0x4B3470, check_npc_talk_active),
    ("FUN_004b34a0", 0x4B34A0, check_npc_menu_any_open),
    ("FUN_004b3610", 0x4B3610, check_close_window_77),
    ("FUN_004b3830", 0x4B3830, check_npc_cleanup),
    ("FUN_004b3de0", 0x4B3DE0, check_npc_talk_end),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004b2a80": (
        (0x4B2AAE, b"\x04", b"\x03"),
        (0x4B2A80, None, b"\xc3"),
    ),
    "FUN_004b3470": (
        (0x4B3493, b"\x01", b"\x02"),
        (0x4B3470, None, b"\x31\xc0\xc3"),
    ),
    "FUN_004b34a0": (
        (0x4B34E6, b"\x75", b"\x74"),
        (0x4B34A0, None, b"\x31\xc0\xc3"),
    ),
    "FUN_004b3610": (
        (0x4B364B, b"\x05", b"\x06"),
        (0x4B3610, None, b"\xc3"),
    ),
    "FUN_004b3830": (
        (0x4B3832, b"\x01", b"\x02"),
        (0x4B3830, None, b"\xc3"),
    ),
    "FUN_004b3de0": (
        (0x4B3E03, b"\x07", b"\x06"),
        (0x4B3DE0, None, b"\xc3"),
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
