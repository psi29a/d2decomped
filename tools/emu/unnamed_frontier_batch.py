# SPDX-License-Identifier: GPL-3.0-or-later
"""Run eight game.exe 1.14d unnamed-frontier helpers on synthetic state.

# gaps-runs: 00467410 00493430 004b9da0 0052b2a0 00537930 0053fa90 0063a180 0063a2d0

    uv run python unnamed_frontier_batch.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_00467410 (ECX = unit, EDX = pet, stack[0] = value, ret 4): if both
  pointers are non-null, writes value to *(FUN_00478e40(*(pet+0xc)) + 8).
- FUN_00493430 (stack[0] = msg, ret 4): when DAT_007beecc == 2 takes msg;
  if FUN_00478f20(player, 7, 0) == -1 and pet = FUN_00463990(-1, 1) != 0,
  calls real FUN_00467410(player, pet, 1) and takes msg; else clears msg+0x18.
- FUN_004b9da0 (ECX = a, EDX = b, stack[0] = cmp_dist, stack[1] = cmp_age,
  ret 8): pure leaf sound-slot comparator ordering by +0x3c priority desc,
  optional +0x18 float distance asc, optional +0x34 age desc, and pointer addr.
- FUN_0052b2a0 (ret 0): calls FUN_006c0170(DAT_00882d08, &0xb0, 1) and clears
  DAT_00882d08 = 0.
- FUN_00537930 (EAX = unit, stack[0] = client, ret 4): calls
  FUN_0053b3d0(ecx=client, dl=0x0b, type, id) using (6, -1) for null unit.
- FUN_0053fa90 (EDX = player_unit, ret 0): looks up player data via
  FUN_006221a0(player_unit) and clears *(*(pdata + 0x34) + 4) = 0.
- FUN_0063a180 (stack[0] = unit, stack[1] = mask_ptr, ret 8): transfers
  masked bits from FUN_00625bb0(unit) into FUN_00625be0(unit) across
  ceil(n_bits / 32) words from *(*0x744304 + 0xc4), then calls FUN_0064c040.
- FUN_0063a2d0 (stack[0] = unit, ret 4): calls real FUN_0063a180(unit,
  *(*0x744304 + 0xdc)).

Hooked, not claimed: FUN_00420290, FUN_00463990, FUN_00463dd0, FUN_00478e40,
FUN_00478f20, FUN_0053b3d0, FUN_006221a0, FUN_00625bb0, FUN_00625be0,
FUN_0064c040, FUN_006c0170. Their arguments and order are recorded and
asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("unnamed_frontier_batch.py requires assertions; do not use python -O")

PORTRAIT_STATE = 0x7BEECC
QSERVER_HANDLE = 0x882D08
DATA_TABLES_PTR = 0x744304
CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches stdcall/fastcall cleanup."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def check_pet_colour_set(engine):
    """FUN_00467410: null args no-op; non-null writes value to *(FUN_00478e40(*(pet+0xc)) + 8)."""
    record = engine.alloc(0x20)
    pet = engine.alloc(0x20)
    engine.w32(pet + 0x0C, 0x555)
    calls = []
    engine.hook(0x478E40, lambda m: (calls.append(m.mu.reg_read(emu.UC_X86_REG_ECX)), record)[1], 0)

    cases = 0
    # 1. Null unit -> no-op.
    calls.clear()
    engine.w32(record + 8, 0x99)
    call_checked(engine, 0x467410, 7, ecx=0, edx=pet)
    assert calls == [] and engine.r32(record + 8) == 0x99
    cases += 1

    # 2. Null pet -> no-op.
    calls.clear()
    call_checked(engine, 0x467410, 7, ecx=0x20001000, edx=0)
    assert calls == [] and engine.r32(record + 8) == 0x99
    cases += 1

    # 3. Both non-null -> looks up pet id and writes value at +8.
    calls.clear()
    call_checked(engine, 0x467410, 7, ecx=0x20001000, edx=pet)
    assert calls == [0x555] and engine.r32(record + 8) == 7
    cases += 1
    return cases


def check_pet_portrait_click(engine):
    """FUN_00493430: optional mode-2 take, then real FUN_00467410(player, pet, 1) + take when found."""
    events = []
    pet_slot_ret = [-1]
    pet_unit_ret = [0]
    record = engine.alloc(0x20)
    pet = engine.alloc(0x20)
    engine.w32(pet + 0x0C, 0x777)

    engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)
    engine.hook(0x463DD0, lambda m: 0x30001000, 0)
    engine.hook(
        0x478F20,
        lambda m: (
            events.append(("pet_slot", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX), m.arg(0))),
            pet_slot_ret[0],
        )[1],
        1,
    )
    engine.hook(
        0x463990,
        lambda m: (
            events.append(("find_pet", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))),
            pet_unit_ret[0],
        )[1],
        0,
    )
    engine.hook(0x478E40, lambda m: (events.append(("colour_rec", m.mu.reg_read(emu.UC_X86_REG_ECX))), record)[1], 0)

    cases = 0
    # 1. FUN_00478f20 != -1 -> clears msg+0x18 without calling pet_colour_set.
    events.clear()
    engine.w32(PORTRAIT_STATE, 0)
    pet_slot_ret[0] = 3
    msg = engine.alloc(0x40)
    engine.w32(msg + 0x18, 9)
    call_checked(engine, 0x493430, msg)
    assert engine.r32(msg + 0x18) == 0 and events == [("pet_slot", 0x30001000, 7, 0)]
    cases += 1

    # 2. Mode == 2, slot == -1, pet found -> takes msg, runs real FUN_00467410(1), takes msg again.
    events.clear()
    engine.w32(PORTRAIT_STATE, 2)
    engine.w32(record + 8, 0)
    pet_slot_ret[0] = 0xFFFFFFFF
    pet_unit_ret[0] = pet
    msg = engine.alloc(0x40)
    engine.w32(msg + 0x18, 0)
    engine.w32(msg + 0x1C, 0xBEEF)
    call_checked(engine, 0x493430, msg)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert engine.r32(record + 8) == 1
    assert events == [
        ("take", msg),
        ("pet_slot", 0x30001000, 7, 0),
        ("find_pet", 0xFFFFFFFF, 1),
        ("colour_rec", 0x777),
        ("take", msg),
    ]
    cases += 1
    return cases


def check_sound_rank_cmp(engine):
    """FUN_004b9da0: pure leaf comparator on priority (+0x3c), float dist (+0x18), age (+0x34), addr."""
    slot_a = engine.alloc(0x40)
    slot_b = engine.alloc(0x40)
    assert slot_a < slot_b

    def set_slot(slot, prio, dist, age):
        engine.mu.mem_write(slot + 0x3C, bytes((prio,)))
        engine.mu.mem_write(slot + 0x18, struct.pack("<f", dist))
        engine.w32(slot + 0x34, age)

    cases = 0
    # 1. Priority a > b -> 1; a < b -> 0.
    set_slot(slot_a, 5, 10.0, 1)
    set_slot(slot_b, 3, 1.0, 99)
    assert call_checked(engine, 0x4B9DA0, 1, 1, ecx=slot_a, edx=slot_b) == 1
    assert call_checked(engine, 0x4B9DA0, 1, 1, ecx=slot_b, edx=slot_a) == 0
    cases += 2

    # 2. Equal priority, cmp_dist=1: smaller distance wins (a < b -> 1).
    set_slot(slot_a, 4, 2.5, 1)
    set_slot(slot_b, 4, 8.0, 99)
    assert call_checked(engine, 0x4B9DA0, 1, 1, ecx=slot_a, edx=slot_b) == 1
    assert call_checked(engine, 0x4B9DA0, 1, 1, ecx=slot_b, edx=slot_a) == 0
    cases += 2

    # 3. Equal priority, cmp_dist=0, cmp_age=1: larger age wins (a > b -> 1).
    set_slot(slot_a, 4, 99.0, 50)
    set_slot(slot_b, 4, 1.0, 10)
    assert call_checked(engine, 0x4B9DA0, 0, 1, ecx=slot_a, edx=slot_b) == 1
    assert call_checked(engine, 0x4B9DA0, 0, 1, ecx=slot_b, edx=slot_a) == 0
    cases += 2

    # 4. Complete tie -> pointer tie-breaker (b < a -> 1, a < b -> 0).
    set_slot(slot_a, 4, 3.0, 20)
    set_slot(slot_b, 4, 3.0, 20)
    assert call_checked(engine, 0x4B9DA0, 1, 1, ecx=slot_a, edx=slot_b) == 0
    assert call_checked(engine, 0x4B9DA0, 1, 1, ecx=slot_b, edx=slot_a) == 1
    cases += 2
    return cases


def check_qs_shutdown_wrap(engine):
    """FUN_0052b2a0: calls FUN_006c0170(DAT_00882d08, &0xb0, 1) and zeroes DAT_00882d08."""
    calls = []
    engine.hook(
        0x6C0170,
        lambda m: (calls.append((m.arg(0), m.read(m.arg(1), m.arg(2)), m.arg(2))), 0)[1],
        3,
    )
    engine.w32(QSERVER_HANDLE, 0x12345678)
    call_checked(engine, 0x52B2A0)
    assert calls == [(0x12345678, b"\xb0", 1)]
    assert engine.r32(QSERVER_HANDLE) == 0
    return 1


def check_s2c_send_unit_ref(engine):
    """FUN_00537930: sends (type, id) via FUN_0053b3d0(client, 0xb, type, id), or (6, -1) for null."""
    sent = []
    engine.hook(
        0x53B3D0,
        lambda m: (
            sent.append((
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFF,
                m.arg(0),
                m.arg(1),
            )),
            0,
        )[1],
        2,
    )

    cases = 0
    # 1. Null unit -> (6, 0xffffffff).
    sent.clear()
    call_checked(engine, 0x537930, 0x40001000, regs={"eax": 0})
    assert sent == [(0x40001000, 0x0B, 6, 0xFFFFFFFF)]
    cases += 1

    # 2. Valid unit -> (unit+0, unit+0xc).
    unit = engine.alloc(0x20)
    engine.w32(unit + 0x00, 1)
    engine.w32(unit + 0x0C, 0x4242)
    sent.clear()
    call_checked(engine, 0x537930, 0x40001000, regs={"eax": unit})
    assert sent == [(0x40001000, 0x0B, 1, 0x4242)]
    cases += 1
    return cases


def check_player_arena_clear(engine):
    """FUN_0053fa90: looks up player data via FUN_006221a0 and zeroes *(*(pdata + 0x34) + 4)."""
    player = engine.alloc(0x20)
    engine.w32(player, 0)
    pdata = engine.alloc(0x40)
    arena = engine.alloc(0x20)
    engine.w32(pdata + 0x34, arena)
    engine.w32(arena + 0x00, 0x11111111)
    engine.w32(arena + 0x04, 0x22222222)
    engine.w32(arena + 0x08, 0x33333333)

    seen = []
    engine.hook(0x6221A0, lambda m: (seen.append(m.arg(0)), pdata)[1], 1)

    call_checked(engine, 0x53FA90, edx=player)
    assert seen == [player]
    assert (engine.r32(arena + 0x00), engine.r32(arena + 0x04), engine.r32(arena + 0x08)) == (
        0x11111111,
        0,
        0x33333333,
    )
    return 1


def check_state_mask_transfer(engine):
    """FUN_0063a180: transfers masked bits from src to dst across ceil(n_bits/32) words, calls FUN_0064c040."""
    dst = engine.alloc(0x20)
    src = engine.alloc(0x20)
    mask = engine.alloc(0x20)
    tables = engine.alloc(0x100)
    engine.w32(DATA_TABLES_PTR, tables)
    engine.w32(tables + 0xC4, 33)  # ceil(33 / 32) = 2 words

    dst_ret = [0]
    src_ret = [0]
    finalized = []
    engine.hook(0x625BE0, lambda m: dst_ret[0], 1)
    engine.hook(0x625BB0, lambda m: src_ret[0], 1)
    engine.hook(0x64C040, lambda m: (finalized.append(m.arg(0)), 0)[1], 1)

    cases = 0
    # 1. Null dst -> skips loop and FUN_0064c040.
    finalized.clear()
    dst_ret[0] = 0
    src_ret[0] = src
    call_checked(engine, 0x63A180, 0x50001000, mask)
    assert finalized == []
    cases += 1

    # 2. Both non-null, 2 words -> dst |= mask & src; src &= ~mask; calls FUN_0064c040(unit).
    finalized.clear()
    dst_ret[0] = dst
    src_ret[0] = src
    engine.w32(dst + 0, 0x00000001)
    engine.w32(dst + 4, 0x10000000)
    engine.w32(src + 0, 0xF0F000FF)
    engine.w32(src + 4, 0x0F0F00AA)
    engine.w32(mask + 0, 0x0FF0000F)
    engine.w32(mask + 4, 0x00FF00FF)
    call_checked(engine, 0x63A180, 0x50001000, mask)
    assert (engine.r32(dst + 0), engine.r32(dst + 4)) == (0x00F0000F, 0x100F00AA)
    assert (engine.r32(src + 0), engine.r32(src + 4)) == (0xF00000F0, 0x0F000000)
    assert finalized == [0x50001000]
    cases += 1
    return cases


def check_state_set_test_dc(engine):
    """FUN_0063a2d0: forwards unit and *(*0x744304 + 0xdc) to real FUN_0063a180."""
    dst = engine.alloc(0x10)
    src = engine.alloc(0x10)
    mask_dc = engine.alloc(0x10)
    mask_d8 = engine.alloc(0x10)
    tables = engine.alloc(0x100)
    engine.w32(DATA_TABLES_PTR, tables)
    engine.w32(tables + 0xC4, 32)
    engine.w32(tables + 0xDC, mask_dc)
    engine.w32(tables + 0xD8, mask_d8)

    engine.w32(dst, 0)
    engine.w32(src, 0x0000FFFF)
    engine.w32(mask_dc, 0x000000FF)
    engine.w32(mask_d8, 0x0000FF00)

    finalized = []
    engine.hook(0x625BE0, lambda m: dst, 1)
    engine.hook(0x625BB0, lambda m: src, 1)
    engine.hook(0x64C040, lambda m: (finalized.append(m.arg(0)), 0)[1], 1)

    call_checked(engine, 0x63A2D0, 0x50002000)
    assert engine.r32(dst) == 0x000000FF
    assert engine.r32(src) == 0x0000FF00
    assert finalized == [0x50002000]
    return 1


CHECKS = (
    ("FUN_00467410", 0x467410, check_pet_colour_set),
    ("FUN_00493430", 0x493430, check_pet_portrait_click),
    ("FUN_004b9da0", 0x4B9DA0, check_sound_rank_cmp),
    ("FUN_0052b2a0", 0x52B2A0, check_qs_shutdown_wrap),
    ("FUN_00537930", 0x537930, check_s2c_send_unit_ref),
    ("FUN_0053fa90", 0x53FA90, check_player_arena_clear),
    ("FUN_0063a180", 0x63A180, check_state_mask_transfer),
    ("FUN_0063a2d0", 0x63A2D0, check_state_set_test_dc),
)

# Two real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_00467410": (
        (0x467428, b"\x08", b"\x0c"),
        (0x467410, None, b"\xc2\x04\x00"),
    ),
    "FUN_00493430": (
        (0x49345D, b"\x07", b"\x08"),
        (0x493430, None, b"\xc2\x04\x00"),
    ),
    "FUN_004b9da0": (
        (0x4B9DB1, b"\x01", b"\x00"),
        (0x4B9DA0, None, b"\xc2\x08\x00"),
    ),
    "FUN_0052b2a0": (
        (0x52B2B4, b"\xb0", b"\xb1"),
        (0x52B2A0, None, b"\xc3"),
    ),
    "FUN_00537930": (
        (0x53793B, b"\x06", b"\x07"),
        (0x537930, None, b"\xc2\x04\x00"),
    ),
    "FUN_0053fa90": (
        (0x53FACE, b"\x04", b"\x08"),
        (0x53FA90, None, b"\xc3"),
    ),
    "FUN_0063a180": (
        (0x63A1E5, b"\x1f", b"\x00"),
        (0x63A180, None, b"\xc2\x08\x00"),
    ),
    "FUN_0063a2d0": (
        (0x63A2DA, b"\xdc", b"\xd8"),
        (0x63A2D0, None, b"\xc2\x04\x00"),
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
