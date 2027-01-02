# SPDX-License-Identifier: GPL-3.0-or-later
"""Run nine game.exe 1.14d NPC menu keyboard/wheel input handlers on synthetic state.

# gaps-runs: 004b7100 004b7570 004b75d0 004b7610 004b76d0 004b7770 004b77f0 004b7870 004b78f0

    uv run python npc_menu_input.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004b7100 (EDI = menu, ECX = delta, ret 0): steps menu+0x44 across
  [0, menu+0x50) skipping disabled lines (+0x174 + i * 0x110 == 0) when
  menu+0x4c > 1, playing Sounds.txt row 1 via FUN_004b9a00(1, 0, 0, 0, 0).
- FUN_004b7570 (EAX = msg, stack[0] = close_flag, ret 4): takes msg (+0x18 = 1,
  +0x1c = 0, FUN_00420290); when close_flag != 0, menu+0x54 >= 5 and
  menu+0x60 != 0, invokes menu+0x60() then FUN_00453ae0().
- FUN_004b75d0 (stack[0] = msg, ret 4): when menu+0x20 == 0 and
  FUN_004538d0(5) != 0 returns immediately; else calls real FUN_004b7570 with
  close_flag = (menu+0x1c == 0).
- FUN_004b7610 (stack[0] = msg, ret 4): WM_MOUSEWHEEL (0x20a); divides signed
  s16 msg+0xa by 120; 0 notches takes msg only; else walks menu+0xb08 widget
  vtable +0x08 (returning without taking msg on 1), falling back to real
  FUN_004b7100(-1 if notches > 0 else 1) and taking msg.
- FUN_004b76d0 (stack[0] = msg, ret 4): Escape (0x1b); within 80 ms of
  menu+0x00 takes msg only; else takes msg and, if menu+0x54 >= 5 and
  menu+0x60 != 0, invokes menu+0x60() then FUN_00453ae0().
- FUN_004b7770 (stack[0] = msg, ret 4): Right (0x27); takes msg, walks
  menu+0xb08 vtable +0x24, falls back to real FUN_004b7100(-1).
- FUN_004b77f0 (stack[0] = msg, ret 4): Left (0x25); takes msg, walks
  menu+0xb08 vtable +0x28, falls back to real FUN_004b7100(+1).
- FUN_004b7870 (stack[0] = msg, ret 4): Up (0x26); takes msg, walks
  menu+0xb08 vtable +0x1c, falls back to real FUN_004b7100(-1).
- FUN_004b78f0 (stack[0] = msg, ret 4): Down (0x28); takes msg, walks
  menu+0xb08 vtable +0x20, falls back to real FUN_004b7100(+1).

Hooked, not claimed: FUN_00420290, FUN_004538d0, FUN_00453ae0, FUN_004b9a00,
GetTickCount, and synthetic widget/close callbacks. Their arguments and order
are recorded and asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("npc_menu_input.py requires assertions; do not use python -O")

ACTIVE_MENU_PTR = 0x7C0E54
CALL_LIMIT = 100000
LINE_STRIDE = 0x110
LINE_ENABLED_BASE = 0x174
WIDGET_SLOTS = (0x08, 0x0C, 0x1C, 0x20, 0x24, 0x28)


def make_stub(engine, name, fn, nstack=0):
    """Allocate a synthetic code address inside the emulator stub page."""
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (name, lambda e: (fn(e), nstack))
    return addr


def setup_menu(engine, line_count=3, selectable=2, selected=0, enabled=(1, 0, 1)):
    """Allocate an NPC menu struct with a line table and point DAT_007c0e54 at it."""
    menu = engine.alloc(0xC00)
    engine.w32(menu + 0x44, selected)
    engine.w32(menu + 0x4C, selectable)
    engine.w32(menu + 0x50, line_count)
    for index, flag in enumerate(enabled):
        engine.w32(menu + LINE_ENABLED_BASE + index * LINE_STRIDE, flag)
    engine.w32(ACTIVE_MENU_PTR, menu)
    return menu


def make_msg(engine, wheel_delta=0):
    """Allocate a message struct with unhandled markers and an optional wheel delta."""
    msg = engine.alloc(0x40)
    engine.w32(msg + 0x18, 0)
    engine.w32(msg + 0x1C, 0xBEEF)
    engine.mu.mem_write(msg + 0x0A, struct.pack("<h", wheel_delta))
    return msg


def check_step_line(engine):
    """FUN_004b7100: steps menu+0x44 with wrap and disabled-line skip, playing sound 1."""
    sounds = []
    engine.hook(
        0x4B9A00,
        lambda m: (
            sounds.append((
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

    cases = 0
    # 1. selectable_count <= 1 -> no-op.
    menu = setup_menu(engine, line_count=3, selectable=1, selected=0, enabled=(1, 1, 1))
    sounds.clear()
    engine.call(0x4B7100, ecx=1, regs={"edi": menu}, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(menu + 0x44) == 0 and sounds == []
    cases += 1

    # 2. delta = +1 from 0 with slot 1 disabled -> skips to 2 and plays sound 1.
    menu = setup_menu(engine, line_count=3, selectable=2, selected=0, enabled=(1, 0, 1))
    sounds.clear()
    engine.call(0x4B7100, ecx=1, regs={"edi": menu}, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(menu + 0x44) == 2 and sounds == [(1, 0, 0, 0, 0)]
    cases += 1

    # 3. delta = +1 from 2 -> wraps to 0.
    sounds.clear()
    engine.call(0x4B7100, ecx=1, regs={"edi": menu}, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(menu + 0x44) == 0 and sounds == [(1, 0, 0, 0, 0)]
    cases += 1

    # 4. delta = -1 from 0 -> wraps to 2.
    sounds.clear()
    engine.call(0x4B7100, ecx=0xFFFFFFFF, regs={"edi": menu}, limit=CALL_LIMIT, require_return=True)
    assert engine.r32(menu + 0x44) == 2 and sounds == [(1, 0, 0, 0, 0)]
    cases += 1
    return cases


def check_cancel_common(engine):
    """FUN_004b7570: takes msg; when close_flag != 0 and draw_count >= 5, invokes close_cb and FUN_00453ae0."""
    events = []
    engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)
    engine.hook(0x453AE0, lambda m: (events.append(("after_close",)), 0)[1], 0)
    close_cb = make_stub(engine, "close_cb", lambda m: (events.append(("close_cb",)), 0)[1], 0)

    menu = setup_menu(engine)
    cases = 0

    # 1. close_flag == 0 -> takes msg only even when draw_count >= 5.
    events.clear()
    engine.w32(menu + 0x54, 5)
    engine.w32(menu + 0x60, close_cb)
    msg = make_msg(engine)
    engine.call(0x4B7570, 0, regs={"eax": msg}, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert events == [("take", msg)]
    cases += 1

    # 2. close_flag == 1, draw_count == 4 -> below threshold 5, no close.
    events.clear()
    engine.w32(menu + 0x54, 4)
    msg = make_msg(engine)
    engine.call(0x4B7570, 1, regs={"eax": msg}, limit=CALL_LIMIT, require_return=True)
    assert events == [("take", msg)]
    cases += 1

    # 3. close_flag == 1, draw_count == 5, close_cb set -> closes then FUN_00453ae0.
    events.clear()
    engine.w32(menu + 0x54, 5)
    msg = make_msg(engine)
    engine.call(0x4B7570, 1, regs={"eax": msg}, limit=CALL_LIMIT, require_return=True)
    assert events == [("take", msg), ("close_cb",), ("after_close",)]
    cases += 1

    # 4. close_flag == 1, draw_count == 5, close_cb null -> no close.
    events.clear()
    engine.w32(menu + 0x60, 0)
    msg = make_msg(engine)
    engine.call(0x4B7570, 1, regs={"eax": msg}, limit=CALL_LIMIT, require_return=True)
    assert events == [("take", msg)]
    cases += 1
    return cases


def check_clear_screen_key(engine):
    """FUN_004b75d0: yields to chat (UI 5) when +0x20 == 0, else calls real FUN_004b7570(+0x1c == 0)."""
    events = []
    ui5_open = [0]
    engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)
    engine.hook(0x453AE0, lambda m: (events.append(("after_close",)), 0)[1], 0)
    engine.hook(
        0x4538D0,
        lambda m: (events.append(("ui_check", m.mu.reg_read(emu.UC_X86_REG_ECX))), ui5_open[0])[1],
        0,
    )
    close_cb = make_stub(engine, "close_cb", lambda m: (events.append(("close_cb",)), 0)[1], 0)

    menu = setup_menu(engine)
    engine.w32(menu + 0x54, 5)
    engine.w32(menu + 0x60, close_cb)
    cases = 0

    # 1. +0x20 == 0 and chat UI 5 open -> returns without taking message.
    events.clear()
    ui5_open[0] = 1
    engine.w32(menu + 0x20, 0)
    engine.w32(menu + 0x1C, 0)
    msg = make_msg(engine)
    engine.call(0x4B75D0, msg, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (0, 0xBEEF)
    assert events == [("ui_check", 5)]
    cases += 1

    # 2. +0x20 == 0, UI 5 closed, +0x1c == 0 -> runs real FUN_004b7570(1), closes.
    events.clear()
    ui5_open[0] = 0
    msg = make_msg(engine)
    engine.call(0x4B75D0, msg, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert events == [("ui_check", 5), ("take", msg), ("close_cb",), ("after_close",)]
    cases += 1

    # 3. +0x20 != 0 (skips UI 5 check), +0x1c != 0 -> runs real FUN_004b7570(0), takes msg only.
    events.clear()
    ui5_open[0] = 1
    engine.w32(menu + 0x20, 1)
    engine.w32(menu + 0x1C, 1)
    msg = make_msg(engine)
    engine.call(0x4B75D0, msg, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert events == [("take", msg)]
    cases += 1
    return cases


def build_widget_list(engine, events, handle_slot, handle_ret):
    """Build a 2-node widget list (second node null widget) with distinct stubs per vtable slot."""
    vtable = engine.alloc(0x40)
    for slot in WIDGET_SLOTS:
        ret_val = handle_ret if slot == handle_slot else 0
        stub = make_stub(
            engine,
            f"widget_v{slot:02x}",
            lambda m, s=slot, r=ret_val: (
                events.append(("widget", s, m.mu.reg_read(emu.UC_X86_REG_ECX), m.arg(0))),
                r[0] if isinstance(r, list) else r,
            )[1],
            1,
        )
        engine.w32(vtable + slot, stub)
    widget = engine.alloc(0x10)
    engine.w32(widget, vtable)
    node2 = engine.alloc(0x10)
    engine.w32(node2, 0)
    engine.w32(node2 + 4, 0)
    node1 = engine.alloc(0x10)
    engine.w32(node1, widget)
    engine.w32(node1 + 4, node2)
    return node1, widget


def check_wheel(engine):
    """FUN_004b7610: wheel notches -> widget vtable +0x08 (early return without take) or FUN_004b7100 + take."""
    events = []
    engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)
    engine.hook(0x4B9A00, lambda m: (events.append(("sound", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 3)

    widget_ret = [0]
    node1, widget = build_widget_list(engine, events, 0x08, widget_ret)
    menu = setup_menu(engine, line_count=3, selectable=2, selected=0, enabled=(1, 0, 1))
    engine.w32(menu + 0xB08, node1)
    cases = 0

    # 1. Sub-notch delta (+60 -> 0 notches) -> takes message only.
    events.clear()
    msg = make_msg(engine, wheel_delta=60)
    engine.call(0x4B7610, msg, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert engine.r32(menu + 0x44) == 0 and events == [("take", msg)]
    cases += 1

    # 2. +120 delta, widget returns 1 -> returns early without taking msg or stepping.
    events.clear()
    widget_ret[0] = 1
    msg = make_msg(engine, wheel_delta=120)
    engine.call(0x4B7610, msg, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (0, 0xBEEF)
    assert engine.r32(menu + 0x44) == 0 and events == [("widget", 0x08, widget, msg)]
    cases += 1

    # 3. +120 delta, widget returns 0 -> steps up (-1: 0 -> 2) and takes msg.
    events.clear()
    widget_ret[0] = 0
    msg = make_msg(engine, wheel_delta=120)
    engine.call(0x4B7610, msg, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert engine.r32(menu + 0x44) == 2 and events == [("widget", 0x08, widget, msg), ("sound", 1), ("take", msg)]
    cases += 1

    # 4. -120 delta, no widgets -> steps down (+1: 2 -> 0) and takes msg.
    events.clear()
    engine.w32(menu + 0xB08, 0)
    msg = make_msg(engine, wheel_delta=-120)
    engine.call(0x4B7610, msg, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert engine.r32(menu + 0x44) == 0 and events == [("sound", 1), ("take", msg)]
    cases += 1
    return cases


def check_escape_key(engine):
    """FUN_004b76d0: Escape ignores close within 80 ms of menu+0x00, else requires +0x54 >= 5."""
    events = []
    ticks = [0]
    engine.w32(0x6CC260, make_stub(engine, "GetTickCount", lambda m: ticks[0], 0))
    engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)
    engine.hook(0x453AE0, lambda m: (events.append(("after_close",)), 0)[1], 0)
    close_cb = make_stub(engine, "close_cb", lambda m: (events.append(("close_cb",)), 0)[1], 0)

    menu = setup_menu(engine)
    engine.w32(menu + 0x00, 1000)
    engine.w32(menu + 0x60, close_cb)
    cases = 0

    # 1. now == open + 79 (< 80 ms) -> takes msg only, no close.
    events.clear()
    ticks[0] = 1079
    engine.w32(menu + 0x54, 5)
    msg = make_msg(engine)
    engine.call(0x4B76D0, msg, limit=CALL_LIMIT, require_return=True)
    assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
    assert events == [("take", msg)]
    cases += 1

    # 2. now == open + 80, draw_count == 4 -> takes msg only, no close.
    events.clear()
    ticks[0] = 1080
    engine.w32(menu + 0x54, 4)
    msg = make_msg(engine)
    engine.call(0x4B76D0, msg, limit=CALL_LIMIT, require_return=True)
    assert events == [("take", msg)]
    cases += 1

    # 3. now == open + 80, draw_count == 5 -> takes msg, invokes close_cb and FUN_00453ae0.
    events.clear()
    ticks[0] = 1080
    engine.w32(menu + 0x54, 5)
    msg = make_msg(engine)
    engine.call(0x4B76D0, msg, limit=CALL_LIMIT, require_return=True)
    assert events == [("take", msg), ("close_cb",), ("after_close",)]
    cases += 1
    return cases


def make_arrow_checker(addr, vtable_slot, expected_step):
    """Build a checker for one arrow-key handler (Right/Left/Up/Down)."""
    def check(engine):
        events = []
        engine.hook(0x420290, lambda m: (events.append(("take", m.arg(0))), 0)[1], 1)
        engine.hook(0x4B9A00, lambda m: (events.append(("sound", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 3)

        widget_ret = [0]
        node1, widget = build_widget_list(engine, events, vtable_slot, widget_ret)
        menu = setup_menu(engine, line_count=3, selectable=3, selected=1, enabled=(1, 1, 1))
        engine.w32(menu + 0xB08, node1)
        cases = 0

        # 1. Widget returns 1 -> takes msg, calls widget slot, does not step.
        events.clear()
        widget_ret[0] = 1
        msg = make_msg(engine)
        engine.call(addr, msg, limit=CALL_LIMIT, require_return=True)
        assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
        assert engine.r32(menu + 0x44) == 1
        assert events == [("take", msg), ("widget", vtable_slot, widget, msg)]
        cases += 1

        # 2. Widget returns 0 -> takes msg, walks list, falls back to FUN_004b7100(expected_step).
        events.clear()
        widget_ret[0] = 0
        msg = make_msg(engine)
        engine.call(addr, msg, limit=CALL_LIMIT, require_return=True)
        assert (engine.r32(msg + 0x18), engine.r32(msg + 0x1C)) == (1, 0)
        assert engine.r32(menu + 0x44) == 1 + expected_step
        assert events == [("take", msg), ("widget", vtable_slot, widget, msg), ("sound", 1)]
        cases += 1
        return cases

    return check


CHECKS = (
    ("FUN_004b7100", 0x4B7100, check_step_line),
    ("FUN_004b7570", 0x4B7570, check_cancel_common),
    ("FUN_004b75d0", 0x4B75D0, check_clear_screen_key),
    ("FUN_004b7610", 0x4B7610, check_wheel),
    ("FUN_004b76d0", 0x4B76D0, check_escape_key),
    ("FUN_004b7770", 0x4B7770, make_arrow_checker(0x4B7770, 0x24, -1)),
    ("FUN_004b77f0", 0x4B77F0, make_arrow_checker(0x4B77F0, 0x28, 1)),
    ("FUN_004b7870", 0x4B7870, make_arrow_checker(0x4B7870, 0x1C, -1)),
    ("FUN_004b78f0", 0x4B78F0, make_arrow_checker(0x4B78F0, 0x20, 1)),
)

# Two real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004b7100": (
        (0x4B7103, b"\x01", b"\x05"),
        (0x4B7100, None, b"\xc3"),
    ),
    "FUN_004b7570": (
        (0x4B75B8, b"\x05", b"\x06"),
        (0x4B7570, None, b"\xc2\x04\x00"),
    ),
    "FUN_004b75d0": (
        (0x4B75E2, b"\x05", b"\x06"),
        (0x4B75D0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004b7610": (
        (0x4B767F, b"\x08", b"\x0c"),
        (0x4B7610, None, b"\xc2\x04\x00"),
    ),
    "FUN_004b76d0": (
        (0x4B76E9, b"\x50", b"\x51"),
        (0x4B76D0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004b7770": (
        (0x4B77CB, b"\x24", b"\x28"),
        (0x4B7770, None, b"\xc2\x04\x00"),
    ),
    "FUN_004b77f0": (
        (0x4B784B, b"\x28", b"\x24"),
        (0x4B77F0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004b7870": (
        (0x4B78CB, b"\x1c", b"\x20"),
        (0x4B7870, None, b"\xc2\x04\x00"),
    ),
    "FUN_004b78f0": (
        (0x4B794B, b"\x20", b"\x1c"),
        (0x4B78F0, None, b"\xc2\x04\x00"),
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
