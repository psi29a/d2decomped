# SPDX-License-Identifier: GPL-3.0-or-later
"""Run sixteen game.exe 1.14d video-driver thunks on synthetic driver tables.

# gaps-runs: 004f51e0 004f5200 004f5290 004f59b0 004f5e00 004f5e40 004f5e80 004f6080 004f60f0 004f6250 004f6280 004f63b0 004f63d0 004f6410 004f65f0 004f6890

    uv run python renderer_thunks.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for sixteen thunks in 0x4f51e0..0x4f6890:
- FUN_004f51e0 (ret 4): stores arg0 into DAT_0072da48 (perspective flag).
- FUN_004f5200 (ret 4): stores arg0 into DAT_0072da5c (blended shadows flag).
- FUN_004f5290 (tail): tail-jumps to [DAT_007c8cc0 + 0x4c].
- FUN_004f59b0 (ret 8): checks DAT_007c8cc0, calls [+0x50](ecx=arg0, edx=arg1).
- FUN_004f5e00 (ret 0xc): checks DAT_007c8cc0, calls [+0x40](ecx=arg0, edx=arg1, stack[0]=arg2).
- FUN_004f5e40 (ret 4): checks DAT_007c8cc0, calls [+0x44](ecx=arg0).
- FUN_004f5e80 (ret 4): checks DAT_007c8cc0, calls [+0x48](ecx=arg0).
- FUN_004f6080 (ret 4): checks DAT_007c8cc0, calls FUN_004f5fa0(); if
  DAT_007c9340 != 0 stores DAT_007c8cb8 = arg0 and calls real FUN_004f63d0(0);
  else calls FUN_004f5aa0(arg0, 1) and calls real FUN_004f63d0(0) on non-zero
  or FUN_00410610(0x6dc630) + FUN_00681e09(-1) on zero.
- FUN_004f60f0 (ret 0x10): calls [+0x18](ecx=arg0, dl=arg1&0xff, stack[0]=arg2, stack[1]=arg3).
- FUN_004f6250 (ret 4): calls [+0x28](ecx=arg0).
- FUN_004f6280 (ret 8): calls [+0xa8](ecx=arg0, dl=arg1&0xff).
- FUN_004f63b0 (ret 4): calls [+0xc4](ecx=arg0).
- FUN_004f63d0 (ret 4): if arg0 != 0 copies 256 dwords to 0x7c9378 and calls
  [+0x70](ecx=arg0); if arg0 == 0 calls [+0x70](ecx=0x7c9378).
- FUN_004f6410 (ret 4): calls [+0x74](ecx=arg0) then FUN_004f8e40(ecx=arg0).
- FUN_004f65f0 (tail): sets DAT_0072db44 = 0x100 and tail-jumps to [+0x54](ecx=0x100).
- FUN_004f6890 (cdecl): calls [+0xc8](ecx=arg0, edx=arg1, stack[0]=arg2, stack[1]=&arg3).

Hooked, not claimed: driver vtable entries, FUN_004f5fa0, FUN_004f5aa0,
FUN_004f8e40, FUN_00410610, FUN_00681e09. Their arguments and order are
recorded and asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("renderer_thunks.py requires assertions; do not use python -O")

PERSPECTIVE_FLAG = 0x72DA48
SHADOWS_FLAG = 0x72DA5C
WORLD_SCALE_GLOBAL = 0x72DB44
RES_INDEX_GLOBAL = 0x7C8CB8
DRIVER_TABLE_PTR = 0x7C8CC0
WINDOWED_RES_GUARD = 0x7C9340
ACTIVE_PALETTE_BUF = 0x7C9378
MODE_ERR_STR = 0x6DC630
CALL_LIMIT = 100000


def make_stub(engine, name, fn, nstack=0):
    """Allocate a synthetic code address inside the emulator stub page."""
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (name, lambda e: (fn(e), nstack))
    return addr


def install_driver_table(engine, calls, slots, nstack=0, ret_val=0x13572468):
    """Allocate a synthetic driver table at DAT_007c8cc0 with stubs for each named slot."""
    table = engine.alloc(0x100)
    for slot in slots:
        stub = make_stub(
            engine,
            f"drv_{slot:02x}",
            lambda m, s=slot, n=nstack, rv=ret_val: (
                calls.append((
                    s,
                    m.mu.reg_read(emu.UC_X86_REG_ECX),
                    m.mu.reg_read(emu.UC_X86_REG_EDX),
                    tuple(m.arg(i) for i in range(n)),
                )),
                rv if s == slots[0] else rv ^ 1,
            )[1],
            nstack,
        )
        engine.w32(table + slot, stub)
    engine.w32(DRIVER_TABLE_PTR, table)
    return table


def check_set_perspective(engine):
    """FUN_004f51e0: writes arg0 into DAT_0072da48."""
    engine.w32(PERSPECTIVE_FLAG, 0xAAAAAAAA)
    engine.call(0x4F51E0, 1, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(PERSPECTIVE_FLAG) == 1
    engine.call(0x4F51E0, 0, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(PERSPECTIVE_FLAG) == 0
    return 2


def check_set_shadows(engine):
    """FUN_004f5200: writes arg0 into DAT_0072da5c."""
    engine.w32(SHADOWS_FLAG, 0xBBBBBBBB)
    engine.call(0x4F5200, 1, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(SHADOWS_FLAG) == 1
    engine.call(0x4F5200, 0, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(SHADOWS_FLAG) == 0
    return 2


def check_stats_slot(engine):
    """FUN_004f5290: tail-jumps to [DAT_007c8cc0 + 0x4c] and returns its result."""
    calls = []
    install_driver_table(engine, calls, (0x4C, 0x50), nstack=0, ret_val=0x7C90C8)
    result = engine.call(0x4F5290, limit=CALL_LIMIT, require_return=True)
    assert result == 0x7C90C8
    assert len(calls) == 1 and calls[0][0] == 0x4C
    return 1


def check_buffer_size(engine):
    """FUN_004f59b0: forwards (arg0, arg1) in (ECX, EDX) to [+0x50]."""
    calls = []
    install_driver_table(engine, calls, (0x50, 0x54), nstack=0, ret_val=0x42)
    result = engine.call(0x4F59B0, 0x20001000, 0x20002000, limit=CALL_LIMIT, require_return=True)
    assert result == 0x42
    assert calls == [(0x50, 0x20001000, 0x20002000, ())]
    return 1


def check_video_open(engine):
    """FUN_004f5e00: forwards (arg0, arg1, arg2) as (ECX, EDX, stack[0]) to [+0x40]."""
    calls = []
    install_driver_table(engine, calls, (0x40, 0x44), nstack=1, ret_val=0x55)
    result = engine.call(0x4F5E00, 0x1111, 0x2222, 0x3333, limit=CALL_LIMIT, require_return=True)
    assert result == 0x55
    assert calls == [(0x40, 0x1111, 0x2222, (0x3333,))]
    return 1


def check_video_frame(engine):
    """FUN_004f5e40: forwards arg0 in ECX to [+0x44]."""
    calls = []
    install_driver_table(engine, calls, (0x44, 0x48), nstack=0, ret_val=0x66)
    result = engine.call(0x4F5E40, 0x4444, limit=CALL_LIMIT, require_return=True)
    assert result == 0x66
    assert calls == [(0x44, 0x4444, 0, ())]
    return 1


def check_video_close(engine):
    """FUN_004f5e80: forwards arg0 in ECX to [+0x48]."""
    calls = []
    install_driver_table(engine, calls, (0x48, 0x44), nstack=0, ret_val=0x77)
    result = engine.call(0x4F5E80, 0x5555, limit=CALL_LIMIT, require_return=True)
    assert result == 0x77
    assert calls == [(0x48, 0x5555, 0, ())]
    return 1


def check_mode_apply(engine):
    """FUN_004f6080: calls FUN_004f5fa0, updates mode or calls FUN_004f5aa0(mode, 1), reloads palette via real FUN_004f63d0(0)."""
    events = []
    change_ret = [1]
    table = engine.alloc(0x100)
    pal_stub = make_stub(
        engine,
        "drv_70",
        lambda m: (events.append(("set_pal", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1],
        0,
    )
    engine.w32(table + 0x70, pal_stub)
    engine.w32(DRIVER_TABLE_PTR, table)

    engine.hook(0x4F5FA0, lambda m: (events.append(("activate",)), 0)[1], 0)
    engine.hook(0x4F5AA0, lambda m: (events.append(("resize", m.arg(0), m.arg(1))), change_ret[0])[1], 2)
    engine.hook(0x410610, lambda m: (events.append(("err", m.arg(0))), 0)[1], 0)
    engine.hook(0x681E09, lambda m: (events.append(("exit", m.arg(0))), m.mu.emu_stop(), 0)[2], 0)

    cases = 0
    # 1. DAT_007c9340 != 0 -> stores DAT_007c8cb8 = mode and calls real FUN_004f63d0(0).
    events.clear()
    engine.w32(WINDOWED_RES_GUARD, 1)
    engine.w32(RES_INDEX_GLOBAL, 0)
    engine.call(0x4F6080, 2, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(RES_INDEX_GLOBAL) == 2
    assert events == [("activate",), ("set_pal", ACTIVE_PALETTE_BUF)]
    cases += 1

    # 2. DAT_007c9340 == 0, FUN_004f5aa0(mode, 1) == 1 -> calls real FUN_004f63d0(0).
    events.clear()
    change_ret[0] = 1
    engine.w32(WINDOWED_RES_GUARD, 0)
    engine.w32(RES_INDEX_GLOBAL, 9)
    engine.call(0x4F6080, 1, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(RES_INDEX_GLOBAL) == 9
    assert events == [("activate",), ("resize", 1, 1), ("set_pal", ACTIVE_PALETTE_BUF)]
    cases += 1

    # 3. DAT_007c9340 == 0, FUN_004f5aa0(mode, 1) == 0 -> reports MODE_ERR_STR and exits -1.
    events.clear()
    change_ret[0] = 0
    engine.call(0x4F6080, 3, limit=CALL_LIMIT, require_return=False)
    assert events == [("activate",), ("resize", 3, 1), ("err", MODE_ERR_STR), ("exit", 0xFFFFFFFF)]
    cases += 1
    return cases


def check_begin_frame(engine):
    """FUN_004f60f0: forwards (arg0, arg1&0xff, arg2, arg3) as (ECX, DL, stack[0], stack[1]) to [+0x18]."""
    calls = []
    install_driver_table(engine, calls, (0x18, 0x1C), nstack=2, ret_val=0x11)
    result = engine.call(0x4F60F0, 0x1010, 0x123456AB, 0x3030, 0x4040, limit=CALL_LIMIT, require_return=True)
    assert result == 0x11
    assert len(calls) == 1
    slot, ecx, edx, stack_args = calls[0]
    assert slot == 0x18 and ecx == 0x1010 and (edx & 0xFF) == 0xAB and stack_args == (0x3030, 0x4040)
    return 1


def check_copy_rgb(engine):
    """FUN_004f6250: forwards arg0 in ECX to [+0x28]."""
    calls = []
    install_driver_table(engine, calls, (0x28, 0x2C), nstack=0, ret_val=0x22)
    result = engine.call(0x4F6250, 0x20008000, limit=CALL_LIMIT, require_return=True)
    assert result == 0x22
    assert len(calls) == 1 and calls[0][0] == 0x28 and calls[0][1] == 0x20008000 and calls[0][3] == ()
    return 1


def check_rect_outline(engine):
    """FUN_004f6280: forwards (arg0, arg1&0xff) in (ECX, DL) to [+0xa8]."""
    calls = []
    install_driver_table(engine, calls, (0xA8, 0xAC), nstack=0, ret_val=0x33)
    result = engine.call(0x4F6280, 0x20009000, 0x55AA00CD, limit=CALL_LIMIT, require_return=True)
    assert result == 0x33
    assert len(calls) == 1
    slot, ecx, edx, stack_args = calls[0]
    assert slot == 0xA8 and ecx == 0x20009000 and (edx & 0xFF) == 0xCD and stack_args == ()
    return 1


def check_clear_buffer(engine):
    """FUN_004f63b0: forwards arg0 in ECX to [+0xc4]."""
    calls = []
    install_driver_table(engine, calls, (0xC4, 0xC0), nstack=0, ret_val=0x44)
    result = engine.call(0x4F63B0, 1, limit=CALL_LIMIT, require_return=True)
    assert result == 0x44
    assert len(calls) == 1 and calls[0][0] == 0xC4 and calls[0][1] == 1 and calls[0][3] == ()
    return 1


def check_set_palette(engine):
    """FUN_004f63d0: copies 256 dwords to 0x7c9378 when non-null, or reloads from 0x7c9378 when null."""
    calls = []
    install_driver_table(engine, calls, (0x70, 0x74), nstack=0, ret_val=0x88)
    src = engine.alloc(0x400)
    expected = b"".join(struct.pack("<I", 0x05000000 | (i * 0x010203 & 0xFFFFFF)) for i in range(256))
    engine.mu.mem_write(src, expected)
    engine.mu.mem_write(ACTIVE_PALETTE_BUF, b"\x00" * 0x400)

    # 1. Non-null palette -> copies all 256 dwords to 0x7c9378 and passes src in ECX to [+0x70].
    calls.clear()
    engine.call(0x4F63D0, src, limit=CALL_LIMIT, require_return=True)
    assert engine.read(ACTIVE_PALETTE_BUF, 0x400) == expected
    assert len(calls) == 1 and calls[0][0] == 0x70 and calls[0][1] == src and calls[0][3] == ()

    # 2. Null palette -> leaves 0x7c9378 intact and passes 0x7c9378 in ECX to [+0x70].
    calls.clear()
    engine.call(0x4F63D0, 0, limit=CALL_LIMIT, require_return=True)
    assert engine.read(ACTIVE_PALETTE_BUF, 0x400) == expected
    assert len(calls) == 1 and calls[0][0] == 0x70 and calls[0][1] == ACTIVE_PALETTE_BUF and calls[0][3] == ()
    return 2


def check_set_pl2(engine):
    """FUN_004f6410: calls [+0x74](ecx=arg0) then FUN_004f8e40(ecx=arg0)."""
    events = []
    table = engine.alloc(0x100)
    for slot in (0x74, 0x70):
        stub = make_stub(
            engine,
            f"drv_{slot:02x}",
            lambda m, s=slot: (events.append(("slot", s, m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1],
            0,
        )
        engine.w32(table + slot, stub)
    engine.w32(DRIVER_TABLE_PTR, table)
    engine.hook(0x4F8E40, lambda m: (events.append(("post", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)

    engine.call(0x4F6410, 0x2000C000, limit=CALL_LIMIT, require_return=True)
    assert events == [("slot", 0x74, 0x2000C000), ("post", 0x2000C000)]
    return 1


def check_world_draw_end(engine):
    """FUN_004f65f0: writes 0x100 to DAT_0072db44 and tail-jumps to [+0x54](ecx=0x100)."""
    calls = []
    install_driver_table(engine, calls, (0x54, 0x58), nstack=0, ret_val=0x99)
    engine.w32(WORLD_SCALE_GLOBAL, 0x55)
    result = engine.call(0x4F65F0, limit=CALL_LIMIT, require_return=True)
    assert result == 0x99
    assert engine.r32(WORLD_SCALE_GLOBAL) == 0x100
    assert len(calls) == 1 and calls[0][0] == 0x54 and calls[0][1] == 0x100 and calls[0][3] == ()
    return 1


def check_debug_text(engine):
    """FUN_004f6890: cdecl variadic thunk forwarding (arg0, arg1, arg2, &arg3) to [+0xc8]."""
    seen = []
    table = engine.alloc(0x100)
    for slot in (0xC8, 0xCC):
        stub = make_stub(
            engine,
            f"drv_{slot:02x}",
            lambda m, s=slot: (
                seen.append((
                    s,
                    m.mu.reg_read(emu.UC_X86_REG_ECX),
                    m.mu.reg_read(emu.UC_X86_REG_EDX),
                    m.arg(0),
                    m.r32(m.arg(1)),
                    m.r32(m.arg(1) + 4),
                )),
                0xAA,
            )[1],
            2,
        )
        engine.w32(table + slot, stub)
    engine.w32(DRIVER_TABLE_PTR, table)

    result = engine.call(0x4F6890, 10, 20, 0x2000D000, 123, 456, cdecl=True, limit=CALL_LIMIT, require_return=True)
    assert result == 0xAA
    assert seen == [(0xC8, 10, 20, 0x2000D000, 123, 456)]
    return 1


CHECKS = (
    ("FUN_004f51e0", 0x4F51E0, check_set_perspective),
    ("FUN_004f5200", 0x4F5200, check_set_shadows),
    ("FUN_004f5290", 0x4F5290, check_stats_slot),
    ("FUN_004f59b0", 0x4F59B0, check_buffer_size),
    ("FUN_004f5e00", 0x4F5E00, check_video_open),
    ("FUN_004f5e40", 0x4F5E40, check_video_frame),
    ("FUN_004f5e80", 0x4F5E80, check_video_close),
    ("FUN_004f6080", 0x4F6080, check_mode_apply),
    ("FUN_004f60f0", 0x4F60F0, check_begin_frame),
    ("FUN_004f6250", 0x4F6250, check_copy_rgb),
    ("FUN_004f6280", 0x4F6280, check_rect_outline),
    ("FUN_004f63b0", 0x4F63B0, check_clear_buffer),
    ("FUN_004f63d0", 0x4F63D0, check_set_palette),
    ("FUN_004f6410", 0x4F6410, check_set_pl2),
    ("FUN_004f65f0", 0x4F65F0, check_world_draw_end),
    ("FUN_004f6890", 0x4F6890, check_debug_text),
)

# Two real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004f51e0": (
        (0x4F51E7, b"\x48", b"\x4c"),
        (0x4F51E0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f5200": (
        (0x4F5207, b"\x5c", b"\x60"),
        (0x4F5200, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f5290": (
        (0x4F5297, b"\x4c", b"\x50"),
        (0x4F5290, None, b"\xc3"),
    ),
    "FUN_004f59b0": (
        (0x4F59E3, b"\x50", b"\x54"),
        (0x4F59B0, None, b"\xc2\x08\x00"),
    ),
    "FUN_004f5e00": (
        (0x4F5E33, b"\x40", b"\x44"),
        (0x4F5E00, None, b"\xc2\x0c\x00"),
    ),
    "FUN_004f5e40": (
        (0x4F5E70, b"\x44", b"\x48"),
        (0x4F5E40, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f5e80": (
        (0x4F5EB0, b"\x48", b"\x44"),
        (0x4F5E80, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f6080": (
        (0x4F60D0, b"\x01", b"\x00"),
        (0x4F6080, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f60f0": (
        (0x4F6104, b"\x18", b"\x1c"),
        (0x4F60F0, None, b"\xc2\x10\x00"),
    ),
    "FUN_004f6250": (
        (0x4F625D, b"\x28", b"\x2c"),
        (0x4F6250, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f6280": (
        (0x4F6290, b"\xa8", b"\xac"),
        (0x4F6280, None, b"\xc2\x08\x00"),
    ),
    "FUN_004f63b0": (
        (0x4F63BD, b"\xc4", b"\xc0"),
        (0x4F63B0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f63d0": (
        (0x4F63DF, b"\x00\x01", b"\xff\x00"),
        (0x4F63D0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f6410": (
        (0x4F641A, b"\x74", b"\x70"),
        (0x4F6410, None, b"\xc2\x04\x00"),
    ),
    "FUN_004f65f0": (
        (0x4F65F9, b"\x00\x01", b"\x01\x01"),
        (0x4F65F0, None, b"\xc3"),
    ),
    "FUN_004f6890": (
        (0x4F68A4, b"\xc8", b"\xcc"),
        (0x4F6890, None, b"\xc3"),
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
