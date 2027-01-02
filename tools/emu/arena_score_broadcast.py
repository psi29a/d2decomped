# SPDX-License-Identifier: GPL-3.0-or-later
"""Run two game.exe 1.14d arena score broadcast helpers (FUN_0053fb30 and FUN_0053fb90).

# gaps-runs: 0053fb30 0053fb90

    uv run python arena_score_broadcast.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_0053fb30 (ESI = player_unit, stack[0] = target_client, ret 4): looks up
  player data via FUN_006221a0(player_unit), loads arena record at +0x34, and
  calls FUN_0053d9c0(ecx=target_client, edx=unit+0xc or -1, stack[0]=u16(arena+0))
  (S->C 0x65).
- FUN_0053fb90 (EBX = target_client, stack[0] = game, stack[1] = include_all,
  ret 8): walks clients at game+0x88 via +0x4a8; for each client with state
  +4 == 4 and non-null FUN_00537860(client, 0), calls real FUN_0053fb30 on
  target_client either unconditionally (include_all != 0) or for non-self
  units whose arena+4 is non-zero (include_all == 0).

Hooked, not claimed: FUN_006221a0, FUN_0053d9c0, FUN_00537860. Their arguments
and order are recorded and asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("arena_score_broadcast.py requires assertions; do not use python -O")

CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches convention."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def check_send_arena_score(engine):
    """FUN_0053fb30: reads u16 score at *(pdata+0x34)+0 and calls FUN_0053d9c0(client, guid/-1, score)."""
    unit = engine.alloc(0x20)
    engine.w32(unit + 0x08, 0x9999)
    engine.w32(unit + 0x0C, 0x12345678)
    pdata = engine.alloc(0x50)
    arena = engine.alloc(0x20)
    wrong_arena = engine.alloc(0x20)
    engine.w32(pdata + 0x34, arena)
    engine.w32(pdata + 0x38, wrong_arena)
    engine.mu.mem_write(arena, struct.pack("<HI", 0xABCD, 1))
    engine.mu.mem_write(wrong_arena, struct.pack("<HI", 0x1111, 1))

    sent = []
    engine.hook(0x6221A0, lambda m: pdata, 1)
    engine.hook(
        0x53D9C0,
        lambda m: (
            sent.append((
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
            )),
            0,
        )[1],
        1,
    )

    cases = 0
    # 1. Non-null unit -> sends (target_client, unit+0xc, u16 score).
    sent.clear()
    call_checked(engine, 0x53FB30, 0x30001000, regs={"esi": unit})
    assert sent == [(0x30001000, 0x12345678, 0xABCD)]
    cases += 1

    # 2. Null unit -> sends (target_client, 0xffffffff, u16 score).
    sent.clear()
    call_checked(engine, 0x53FB30, 0x30001000, regs={"esi": 0})
    assert sent == [(0x30001000, 0xFFFFFFFF, 0xABCD)]
    cases += 1
    return cases


def check_broadcast_arena_scores(engine):
    """FUN_0053fb90: walks game+0x88 clients (+0x4a8), filters by state==4, self, arena+4, calls real FUN_0053fb30."""
    game = engine.alloc(0x100)
    unit_map = {}
    pdata_map = {}
    sent = []

    def make_client_unit(state, guid, score, flag4):
        client = engine.alloc(0x4C0)
        engine.w32(client + 0x04, state)
        engine.w32(client + 0x4A8, 0)
        if guid is None:
            unit_map[client] = 0
            return client
        unit = engine.alloc(0x20)
        engine.w32(unit + 0x0C, guid)
        pdata = engine.alloc(0x50)
        arena = engine.alloc(0x20)
        engine.w32(pdata + 0x34, arena)
        engine.mu.mem_write(arena, struct.pack("<H", score))
        engine.w32(arena + 0x04, flag4)
        unit_map[client] = unit
        pdata_map[unit] = pdata
        return client

    c_self = make_client_unit(4, 0x111, 10, 1)
    c_active = make_client_unit(4, 0x222, 20, 1)
    c_inactive = make_client_unit(4, 0x333, 30, 0)
    c_not_ingame = make_client_unit(3, 0x444, 40, 1)
    c_no_unit = make_client_unit(4, None, 0, 0)

    engine.w32(c_self + 0x4A8, c_active)
    engine.w32(c_active + 0x4A8, c_inactive)
    engine.w32(c_inactive + 0x4A8, c_not_ingame)
    engine.w32(c_not_ingame + 0x4A8, c_no_unit)

    engine.hook(0x537860, lambda m: unit_map[m.arg(0)], 2)
    engine.hook(0x6221A0, lambda m: pdata_map[m.arg(0)], 1)
    engine.hook(
        0x53D9C0,
        lambda m: (
            sent.append((
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
            )),
            0,
        )[1],
        1,
    )

    cases = 0
    # 1. Empty client list -> no packets sent.
    sent.clear()
    engine.w32(game + 0x88, 0)
    call_checked(engine, 0x53FB90, game, 0, regs={"ebx": c_self})
    assert sent == []
    cases += 1

    # 2. include_all == 0 -> sends only c_active (skips self, arena+4==0, state!=4, null unit).
    sent.clear()
    engine.w32(game + 0x88, c_self)
    call_checked(engine, 0x53FB90, game, 0, regs={"ebx": c_self})
    assert sent == [(c_self, 0x222, 20)], sent
    cases += 1

    # 3. include_all == 1 -> sends c_self, c_active, and c_inactive (skips state!=4 and null unit).
    sent.clear()
    call_checked(engine, 0x53FB90, game, 1, regs={"ebx": c_self})
    assert sent == [(c_self, 0x111, 10), (c_self, 0x222, 20), (c_self, 0x333, 30)], sent
    cases += 1
    return cases


CHECKS = (
    ("FUN_0053fb30", 0x53FB30, check_send_arena_score),
    ("FUN_0053fb90", 0x53FB90, check_broadcast_arena_scores),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0053fb30": (
        (0x53FB3B, b"\x34", b"\x38"),
        (0x53FB7B, b"\x0c", b"\x08"),
        (0x53FB30, None, b"\xc2\x04\x00"),
    ),
    "FUN_0053fb90": (
        (0x53FBBB, b"\x04", b"\x05"),
        (0x53FBCD, b"\x74", b"\x75"),
        (0x53FBDF, b"\x00", b"\x01"),
        (0x53FB90, None, b"\xc2\x08\x00"),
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
