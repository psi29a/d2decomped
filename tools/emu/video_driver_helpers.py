# SPDX-License-Identifier: GPL-3.0-or-later
"""Run six game.exe 1.14d video-driver helpers and thunks on synthetic state.

    uv run python video_driver_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004f5570 (stdcall mode, out_w, out_h, ret 0xc): maps resolution index
  0 -> (640, 480), 1 or 2 -> (800, 600), 3 -> (1344, 700); any other index
  zeroes both outputs and aborts (line 0x6d).
- FUN_004f5190 (stdcall val, ret 4): writes 0 to DAT_0072da4c when video mode
  DAT_007c8cb0 < 4, else writes val to DAT_0072da4c.
- FUN_004f5230 (stdcall gamma, ret 4): updates DAT_0072da54 only when gamma != 0,
  then calls driver slot +0x58 with ECX = DAT_0072da54.
- FUN_004f5d60 (ret 0): aborts (line 0x2ad) on null DAT_007c8cc0, else
  tail-jumps to driver slot +0x34.
- FUN_004f5d90 (stdcall a0, a1, a2, ret 0xc): aborts (line 0x2dc) on null
  DAT_007c8cc0, else calls driver slot +0x38 with ECX = a0, EDX = a1, stack a2.
- FUN_004f5dd0 (ret 0): aborts (line 0x2f6) on null DAT_007c8cc0, else
  tail-jumps to driver slot +0x3c.

Hooked, not claimed: FUN_00408090, FUN_00408a60, FUN_00681e09 (fatal-abort path),
plus synthetic driver-table slot targets. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("video_driver_helpers.py requires assertions; do not use python -O")

VIDEO_MODE = 0x7C8CB0
DRIVER_TABLE = 0x7C8CC0
OPTION_3D = 0x72DA4C
GAMMA_GLOBAL = 0x72DA54
ASSERT_EMPTY_STR = 0x6CC837
CALL_LIMIT = 100000


class Fatal(Exception):
    """Raised by the hooked fatal-error exit so a guard failure ends the call."""


def hook_fatal(engine, events):
    """Hook the assert/fatal triad and record each call into `events`."""
    def assert_caller(machine):
        events.append(("caller", machine.arg(0)))
        return 0xCAFE0001

    def assert_msg(machine):
        events.append(("msg", machine.arg(0), machine.arg(1)))
        return 0

    def fatal_exit(machine):
        events.append(("exit", machine.arg(0)))
        raise Fatal()

    engine.hook(0x408090, assert_caller, 0)
    engine.hook(0x408A60, assert_msg, 0)
    engine.hook(0x681E09, fatal_exit, 0)


def make_slot_stub(engine, handler, nstack=0):
    """Allocate a stub address in the emulator's stub table and return its pointer."""
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (f"slot_{addr:x}", lambda m: (handler(m), nstack))
    return addr


def check_resolution_size(engine):
    """FUN_004f5570: 0 -> 640x480, 1/2 -> 800x600, 3 -> 1344x700, else zeroes and aborts 0x6d."""
    events = []
    hook_fatal(engine, events)
    out_w = engine.alloc(4)
    out_h = engine.alloc(4)
    cases = 0

    for idx, want in ((0, (640, 480)), (1, (800, 600)), (2, (800, 600)), (3, (1344, 700))):
        events.clear()
        engine.w32(out_w, 0xDEADBEEF)
        engine.w32(out_h, 0xDEADBEEF)
        engine.call(0x4F5570, idx, out_w, out_h, limit=CALL_LIMIT)
        assert (engine.r32(out_w), engine.r32(out_h)) == want, (idx, engine.r32(out_w), engine.r32(out_h))
        assert events == [], events
        cases += 1

    for bad_idx in (4, 5, 0xFFFFFFFF):
        events.clear()
        engine.w32(out_w, 0x11111111)
        engine.w32(out_h, 0x22222222)
        try:
            engine.call(0x4F5570, bad_idx, out_w, out_h, limit=CALL_LIMIT)
        except Fatal:
            pass
        else:
            raise AssertionError(f"bad resolution {bad_idx} did not abort")
        assert (engine.r32(out_w), engine.r32(out_h)) == (0, 0)
        assert events == [("caller", 0x6D), ("msg", ASSERT_EMPTY_STR, 0xCAFE0001), ("exit", 0xFFFFFFFF)], events
        cases += 1
    return cases


def check_3d_option(engine):
    """FUN_004f5190: clears DAT_0072da4c when mode < 4, stores arg when mode >= 4."""
    cases = (
        (-1, 1, 0),
        (0, 1, 0),
        (1, 1, 0),
        (3, 7, 0),
        (4, 0, 0),
        (4, 1, 1),
        (6, 0x1234, 0x1234),
    )
    for mode, arg, want in cases:
        engine.w32(VIDEO_MODE, mode & 0xFFFFFFFF)
        engine.w32(OPTION_3D, 0xDEADBEEF)
        engine.call(0x4F5190, arg, limit=CALL_LIMIT)
        assert engine.r32(OPTION_3D) == want, (mode, arg, engine.r32(OPTION_3D))
    return len(cases)


def check_set_gamma(engine):
    """FUN_004f5230: updates DAT_0072da54 only when arg != 0, calls slot +0x58 with ECX = gamma."""
    table = engine.alloc(0x80)
    calls = []

    def slot_gamma(machine):
        calls.append(machine.mu.reg_read(emu.UC_X86_REG_ECX))
        return 0x42

    engine.w32(DRIVER_TABLE, table)
    engine.w32(table + 0x58, make_slot_stub(engine, slot_gamma, 0))

    cases = 0
    # Non-zero updates DAT_0072da54 and passes it in ECX.
    engine.w32(GAMMA_GLOBAL, 100)
    calls.clear()
    got = engine.call(0x4F5230, 155, limit=CALL_LIMIT)
    assert (got, engine.r32(GAMMA_GLOBAL), calls) == (0x42, 155, [155])
    cases += 1

    # Zero preserves DAT_0072da54 (155) and passes 155 in ECX.
    calls.clear()
    got = engine.call(0x4F5230, 0, limit=CALL_LIMIT)
    assert (got, engine.r32(GAMMA_GLOBAL), calls) == (0x42, 155, [155])
    cases += 1
    return cases


def check_cutscene_thunks(engine):
    """FUN_004f5d60 (+0x34), FUN_004f5d90 (+0x38) and FUN_004f5dd0 (+0x3c) null-check and dispatch."""
    events = []
    hook_fatal(engine, events)
    table = engine.alloc(0x80)
    calls = []

    engine.w32(table + 0x34, make_slot_stub(engine, lambda _m: (calls.append(("slot34",)), 0x11)[1], 0))
    engine.w32(
        table + 0x38,
        make_slot_stub(
            engine,
            lambda m: (
                calls.append((
                    "slot38",
                    m.mu.reg_read(emu.UC_X86_REG_ECX),
                    m.mu.reg_read(emu.UC_X86_REG_EDX),
                    m.arg(0),
                )),
                0x22,
            )[1],
            1,
        ),
    )
    engine.w32(table + 0x3C, make_slot_stub(engine, lambda _m: (calls.append(("slot3c",)), 0x33)[1], 0))

    cases = 0
    # Non-null table dispatches each thunk cleanly.
    engine.w32(DRIVER_TABLE, table)
    calls.clear()
    events.clear()
    assert engine.call(0x4F5D60, limit=CALL_LIMIT) == 0x11
    assert engine.call(0x4F5D90, 0xAA, 0xBB, 0xCC, limit=CALL_LIMIT) == 0x22
    assert engine.call(0x4F5DD0, limit=CALL_LIMIT) == 0x33
    assert calls == [("slot34",), ("slot38", 0xAA, 0xBB, 0xCC), ("slot3c",)], calls
    assert events == []
    cases += 3

    # Null table aborts with each thunk's own line number.
    engine.w32(DRIVER_TABLE, 0)
    for addr, args, line in (
        (0x4F5D60, (), 0x2AD),
        (0x4F5D90, (1, 2, 3), 0x2DC),
        (0x4F5DD0, (), 0x2F6),
    ):
        events.clear()
        try:
            engine.call(addr, *args, limit=CALL_LIMIT)
        except Fatal:
            pass
        else:
            raise AssertionError(f"{addr:#x} with null table did not abort")
        assert events == [("caller", line), ("msg", ASSERT_EMPTY_STR, 0xCAFE0001), ("exit", 0xFFFFFFFF)], events
        cases += 1
    return cases


CHECKS = (
    ("FUN_004f5570", 0x4F5570, check_resolution_size),
    ("FUN_004f5190", 0x4F5190, check_3d_option),
    ("FUN_004f5230", 0x4F5230, check_set_gamma),
    ("FUN_004f5d60/5d90/5dd0", 0x4F5D60, check_cutscene_thunks),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004f5570": (
        (0x4F558A, b"\x80\x02", b"\x81\x02"),
        (0x4F55D1, b"\x6d", b"\x6e"),
        (0x4F5570, None, b"\xc2\x0c\x00"),
    ),
    "FUN_004f5190": (
        (0x4F5199, b"\x04", b"\x05"),
        (0x4F5190, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f5230": (
        (0x4F5238, b"\x74", b"\x75"),
        (0x4F5230, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f5d60/5d90/5dd0": (
        (0x4F5D6A, b"\xad\x02", b"\xae\x02"),
        (0x4F5D9D, b"\xdc\x02", b"\xdd\x02"),
        (0x4F5DDA, b"\xf6\x02", b"\xf7\x02"),
        (0x4F5D60, None, b"\xc3"),
        (0x4F5D90, None, b"\xc2\x0c\x00"),
        (0x4F5DD0, None, b"\xc3"),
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
            except (AssertionError, Fatal):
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
