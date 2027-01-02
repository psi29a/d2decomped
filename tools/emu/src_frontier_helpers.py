# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d composite COF resolver (FUN_00504040) and UI sound player (FUN_00514ec0).

# gaps-runs: 00504040 00514ec0

    uv run python src_frontier_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_00504040 (ESI = composite, ret 0): bounds-checks composite (+0x1c token,
  +0x20 mode, +0x24 wclass) against (0x72e04c, 0x72e0b4, 0x72e198), clamping
  out-of-range triples to (7, 5, 1); resolves COF via FUN_00503640 with
  EAX = *(0x72e15c + wclass*4); on null, resets triple to (7, 5, 1) and
  retries with *(0x72e160), returning 1 on success.
- FUN_00514ec0 (ui_sound_play, ECX = name_cstr, ret 0): no-op when
  DAT_008817fc == 0; otherwise locks critical section 0x8817c4, scans
  DAT_00881800 (+0x5c next) by exact strcmp, picks first of 8 samples at
  0x8817dc matching channel count (+0x34 == node+0x58) with FUN_00515710 == 0,
  runs reset (0x516140), load (0x5155d0), volume 0xff (0x5157b0), play
  (0x5156a0), and unlocks 0x8817c4.

Hooked, not claimed: FUN_00503640, FUN_00515710, FUN_00516140, FUN_005155d0,
FUN_005157b0, FUN_005156a0, EnterCriticalSection, LeaveCriticalSection. Their
arguments and order are recorded and asserted. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("src_frontier_helpers.py requires assertions; do not use python -O")

TOKEN_LIMIT = 0x72E04C
MODE_LIMIT = 0x72E0B4
WCLASS_LIMIT = 0x72E198
WCLASS_TABLE = 0x72E15C

UI_SOUND_CRITSEC = 0x8817C4
UI_SOUND_SAMPLES = 0x8817DC
UI_SOUND_READY = 0x8817FC
UI_SOUND_LIST_HEAD = 0x881800
IAT_LEAVE_CRITSEC = 0x6CC214
IAT_ENTER_CRITSEC = 0x6CC218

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


def check_composite_cof_resolve(engine):
    """FUN_00504040: bounds clamp to (7, 5, 1) and COF lookup with (7, 5, 1) fallback."""
    comp = engine.alloc(0xC0)
    engine.w32(comp + 0xB8, 0x30001000)

    engine.w32(TOKEN_LIMIT, 10)
    engine.w32(MODE_LIMIT, 8)
    engine.w32(WCLASS_LIMIT, 4)
    engine.w32(WCLASS_TABLE + 0 * 4, 0x48544820)  # wclass 0
    engine.w32(WCLASS_TABLE + 1 * 4, 0x31485320)  # wclass 1 (fallback at 0x72e160)
    engine.w32(WCLASS_TABLE + 2 * 4, 0x32485320)  # wclass 2

    cof_answers = []
    calls = []
    engine.hook(
        0x503640,
        lambda m: (
            calls.append((m.mu.reg_read(emu.UC_X86_REG_EAX), m.arg(0), m.arg(1), m.arg(2))),
            cof_answers.pop(0),
        )[1],
        3,
    )

    cases = 0
    # 1. Valid triple (3, 2, 2) hits COF on first try -> keeps triple, returns 1.
    calls.clear()
    cof_answers[:] = [0x40001111]
    engine.w32(comp + 0x1C, 3)
    engine.w32(comp + 0x20, 2)
    engine.w32(comp + 0x24, 2)
    assert call_checked(engine, 0x504040, regs={"esi": comp}) == 1
    assert (engine.r32(comp + 0x1C), engine.r32(comp + 0x20), engine.r32(comp + 0x24)) == (3, 2, 2)
    assert calls == [(0x32485320, 0x30001000, 3, 2)]
    cases += 1

    # 2. Out-of-bounds token (10 >= 10) -> clamped to (7, 5, 1) before first COF lookup.
    calls.clear()
    cof_answers[:] = [0x40002222]
    engine.w32(comp + 0x1C, 10)
    engine.w32(comp + 0x20, 2)
    engine.w32(comp + 0x24, 2)
    assert call_checked(engine, 0x504040, regs={"esi": comp}) == 1
    assert (engine.r32(comp + 0x1C), engine.r32(comp + 0x20), engine.r32(comp + 0x24)) == (7, 5, 1)
    assert calls == [(0x31485320, 0x30001000, 7, 5)]
    cases += 1

    # 3. Valid triple (2, 1, 0) misses COF (returns 0) -> resets to (7, 5, 1) and retries with wclass 1.
    calls.clear()
    cof_answers[:] = [0, 0x40003333]
    engine.w32(comp + 0x1C, 2)
    engine.w32(comp + 0x20, 1)
    engine.w32(comp + 0x24, 0)
    assert call_checked(engine, 0x504040, regs={"esi": comp}) == 1
    assert (engine.r32(comp + 0x1C), engine.r32(comp + 0x20), engine.r32(comp + 0x24)) == (7, 5, 1)
    assert calls == [
        (0x48544820, 0x30001000, 2, 1),
        (0x31485320, 0x30001000, 7, 5),
    ]
    cases += 1
    return cases


def check_ui_sound_play(engine):
    """FUN_00514ec0: ready gate, critical section, exact strcmp lookup, 8-sample channel/free scan, play chain."""
    events = []
    busy_set = set()

    engine.w32(
        IAT_ENTER_CRITSEC,
        make_stub(engine, "EnterCriticalSection", lambda m: (events.append(("lock", m.arg(0))), 0)[1], 1),
    )
    engine.w32(
        IAT_LEAVE_CRITSEC,
        make_stub(engine, "LeaveCriticalSection", lambda m: (events.append(("unlock", m.arg(0))), 0)[1], 1),
    )
    engine.hook(0x515710, lambda m: 1 if m.mu.reg_read(emu.UC_X86_REG_ECX) in busy_set else 0, 0)
    engine.hook(0x516140, lambda m: (events.append(("reset", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)
    engine.hook(
        0x5155D0,
        lambda m: (
            events.append(("load", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX), m.arg(0))),
            0,
        )[1],
        1,
    )
    engine.hook(
        0x5157B0,
        lambda m: (events.append(("vol", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))), 0)[1],
        0,
    )
    engine.hook(0x5156A0, lambda m: (events.append(("play", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)

    # Build 8 sample slots: slots 0..6 busy or wrong channel count; slot 7 free with channel count 2.
    samples = []
    for index in range(8):
        sample = engine.alloc(0x40)
        engine.w32(sample + 0x34, 1 if index < 6 else 2)
        engine.w32(UI_SOUND_SAMPLES + index * 4, sample)
        samples.append(sample)
    busy_set.add(samples[6])

    # Two sound records in DAT_00881800: "Click" -> "Open".
    node2 = engine.alloc(0x60)
    engine.mu.mem_write(node2, b"Open\x00")
    engine.w32(node2 + 0x50, 0x60001000)  # wav data ptr
    engine.w32(node2 + 0x54, 0x1234)      # wav size
    engine.w32(node2 + 0x58, 2)           # channels
    engine.w32(node2 + 0x5C, 0)

    node1 = engine.alloc(0x60)
    engine.mu.mem_write(node1, b"Click\x00")
    engine.w32(node1 + 0x58, 1)
    engine.w32(node1 + 0x5C, node2)
    engine.w32(UI_SOUND_LIST_HEAD, node1)

    query_open = engine.alloc(16)
    engine.mu.mem_write(query_open, b"Open\x00")
    query_case = engine.alloc(16)
    engine.mu.mem_write(query_case, b"open\x00")

    cases = 0
    # 1. DAT_008817fc == 0 -> returns without locking.
    events.clear()
    engine.w32(UI_SOUND_READY, 0)
    call_checked(engine, 0x514EC0, ecx=query_open)
    assert events == []
    cases += 1

    # 2. Case mismatch ("open" vs "Open") -> locks, misses, unlocks without playing.
    events.clear()
    engine.w32(UI_SOUND_READY, 1)
    call_checked(engine, 0x514EC0, ecx=query_case)
    assert events == [("lock", UI_SOUND_CRITSEC), ("unlock", UI_SOUND_CRITSEC)]
    cases += 1

    # 3. Exact match ("Open") -> skips slots 0..5 (ch=1) and slot 6 (busy), plays on slot 7.
    events.clear()
    call_checked(engine, 0x514EC0, ecx=query_open)
    assert events == [
        ("lock", UI_SOUND_CRITSEC),
        ("reset", samples[7]),
        ("load", samples[7], 0x60001000, 0x1234),
        ("vol", samples[7], 0xFF),
        ("play", samples[7]),
        ("unlock", UI_SOUND_CRITSEC),
    ], events
    cases += 1

    # 4. Slot 7 also busy -> locks, finds no free sample, unlocks without playing.
    events.clear()
    busy_set.add(samples[7])
    call_checked(engine, 0x514EC0, ecx=query_open)
    assert events == [("lock", UI_SOUND_CRITSEC), ("unlock", UI_SOUND_CRITSEC)]
    cases += 1
    return cases


CHECKS = (
    ("FUN_00504040", 0x504040, check_composite_cof_resolve),
    ("FUN_00514ec0", 0x514EC0, check_ui_sound_play),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_00504040": (
        (0x504087, b"\x07", b"\x08"),
        (0x5040C8, b"\x05", b"\x06"),
        (0x5040E1, b"\x60\xe1", b"\x5c\xe1"),
        (0x504040, None, b"\x33\xc0\xc3"),
    ),
    "FUN_00514ec0": (
        (0x514F5D, b"\x08", b"\x07"),
        (0x514F4C, b"\x58", b"\x54"),
        (0x514F90, b"\xff", b"\xfe"),
        (0x514EC0, None, b"\xc3"),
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
