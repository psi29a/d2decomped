# SPDX-License-Identifier: GPL-3.0-or-later
"""Run five client S->C unit-action handlers (0x0c..0x10) on synthetic packets.

    uv run python s2c_unit_actions.py --exe /path/to/Game.exe [--mutation-check]

Each handler is called as `handler(ecx=unit, edx=packet)` (`ret 0`) and unpacks
the packet fields onto a stack argument block before calling FUN_00480c10(
ecx=cmd, edx=unit, &args, 1):
- FUN_0045cc70 (0x0c hit, 9 B): zeroes all 7 dwords of args, sets args[0] = +7
  u8, args[1] = +8 u8, calls FUN_00480c10(cmd=+6 u8, unit, &args, 1).
- FUN_0045ccc0 (0x0d stop, 13 B): sets args[0..2] = {+7 u16, +9 u16, +0xb u8},
  calls FUN_00480c10(cmd=+6 u8, unit, &args, 1); if +1 u8 == 0 (player), also
  calls FUN_0047a690(ecx=+2 u32, dl=+0xc u8).
- FUN_0045cd10 (0x0e object state, 12 B): sets args[0..1] = {+7 u8, +8 u32},
  calls FUN_00480c10(cmd=+6 u8, unit, &args, 1).
- FUN_0045cd40 (0x0f move to x, y, 16 B): calls FUN_004804e0(ecx=unit,
  dx=+0xc u16, +0xe u16, 0, 0, 0), then FUN_00480c10(cmd=+6 u8, unit, &args, 1)
  with args[0..2] = {+7 u16, +9 u16, +0xb u8}.
- FUN_0045cd90 (0x10 move to unit, 16 B): calls FUN_004804e0(ecx=unit,
  dx=+0xc u16, +0xe u16, 0, 0, 0), then FUN_00480c10(cmd=+6 u8, unit, &args, 1)
  with args[0..1] = {+7 u8, +8 u32}.

Hooked, not claimed: FUN_00480c10, FUN_0047a690, FUN_004804e0. Their arguments
and call order are recorded and asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("s2c_unit_actions.py requires assertions; do not use python -O")

CALL_LIMIT = 100000


def write_packet(engine, buf, payload):
    """Write raw packet bytes into the emulator buffer."""
    engine.mu.mem_write(buf, payload + bytes(0x40 - len(payload)))


def check_0x0c(engine):
    """FUN_0045cc70 (S->C 0x0c hit): zeroes args[0..6], fills +7/+8 u8, calls FUN_00480c10."""
    unit = 0x20001000
    pkt = engine.alloc(0x40)
    calls = []

    def dispatch(machine):
        args_ptr = machine.arg(0)
        args = tuple(machine.r32(args_ptr + 4 * idx) for idx in range(7))
        calls.append((
            "cmd",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            args,
            machine.arg(1),
        ))
        return 0

    engine.hook(0x480C10, dispatch, 2)
    cases = (
        (0, 0x11223344, 0x13, 0, 0),
        (1, 0x55667788, 0x13, 0x42, 0x80),
        (2, 0xABCDEF01, 0x05, 0xFF, 0x7F),
    )
    for unit_type, unit_id, cmd, hit_class, life in cases:
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBIBBB", 0x0C, unit_type, unit_id, cmd, hit_class, life))
        engine.call(0x45CC70, ecx=unit, edx=pkt, limit=CALL_LIMIT)
        assert calls == [("cmd", cmd, unit, (hit_class, life, 0, 0, 0, 0, 0), 1)], calls
    return len(cases)


def check_0x0d(engine):
    """FUN_0045ccc0 (S->C 0x0d stop): calls FUN_00480c10, then FUN_0047a690 iff type == 0."""
    unit = 0x20002000
    pkt = engine.alloc(0x40)
    calls = []

    def dispatch(machine):
        args_ptr = machine.arg(0)
        args = tuple(machine.r32(args_ptr + 4 * idx) for idx in range(3))
        calls.append((
            "cmd",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            args,
            machine.arg(1),
        ))
        return 0

    def set_life(machine):
        calls.append((
            "life",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFF,
        ))
        return 0

    engine.hook(0x480C10, dispatch, 2)
    engine.hook(0x47A690, set_life, 0)

    cases = (
        (0, 0x12345678, 0x08, 100, 200, 3, 0x40),
        (0, 0x00000001, 0x09, 0xFFFF, 0x1234, 0xFF, 0x00),
        (1, 0x12345678, 0x13, 50, 60, 1, 0x80),
        (2, 0x99887766, 0x07, 10, 20, 0, 0x7F),
    )
    for unit_type, unit_id, cmd, pos_x, pos_y, extra, life in cases:
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBIBHHBB", 0x0D, unit_type, unit_id, cmd, pos_x, pos_y, extra, life))
        engine.call(0x45CCC0, ecx=unit, edx=pkt, limit=CALL_LIMIT)
        want = [("cmd", cmd, unit, (pos_x, pos_y, extra), 1)]
        if unit_type == 0:
            want.append(("life", unit_id, life))
        assert calls == want, (unit_type, calls, want)
    return len(cases)


def check_0x0e(engine):
    """FUN_0045cd10 (S->C 0x0e object state): unpacks +7 u8 and +8 u32, calls FUN_00480c10."""
    unit = 0x20003000
    pkt = engine.alloc(0x40)
    calls = []

    def dispatch(machine):
        args_ptr = machine.arg(0)
        args = (machine.r32(args_ptr), machine.r32(args_ptr + 4))
        calls.append((
            "cmd",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            args,
            machine.arg(1),
        ))
        return 0

    engine.hook(0x480C10, dispatch, 2)
    cases = (
        (2, 0x100, 0x03, 0, 1),
        (2, 0x200, 0x15, 1, 2),
        (2, 0x300, 0x03, 0xFF, 0xDEADBEEF),
    )
    for unit_type, unit_id, cmd, flag, mode in cases:
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBIBBI", 0x0E, unit_type, unit_id, cmd, flag, mode))
        engine.call(0x45CD10, ecx=unit, edx=pkt, limit=CALL_LIMIT)
        assert calls == [("cmd", cmd, unit, (flag, mode), 1)], calls
    return len(cases)


def check_0x0f(engine):
    """FUN_0045cd40 (S->C 0x0f move to x, y): correction FUN_004804e0 first, then FUN_00480c10."""
    unit = 0x20004000
    pkt = engine.alloc(0x40)
    calls = []

    def correct(machine):
        calls.append((
            "correct",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFFFF,
            machine.arg(0),
            machine.arg(1),
            machine.arg(2),
            machine.arg(3),
        ))
        return 0

    def dispatch(machine):
        args_ptr = machine.arg(0)
        args = tuple(machine.r32(args_ptr + 4 * idx) for idx in range(3))
        calls.append((
            "cmd",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            args,
            machine.arg(1),
        ))
        return 0

    engine.hook(0x4804E0, correct, 4)
    engine.hook(0x480C10, dispatch, 2)

    cases = (
        (0, 0x11, 0x01, 500, 600, 2, 495, 595),
        (0, 0x22, 0x17, 0xABCD, 0x1234, 0xFF, 0x4321, 0xDCBA),
    )
    for unit_type, unit_id, cmd, tx, ty, extra, cur_x, cur_y in cases:
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBIBHHBHH", 0x0F, unit_type, unit_id, cmd, tx, ty, extra, cur_x, cur_y))
        engine.call(0x45CD40, ecx=unit, edx=pkt, limit=CALL_LIMIT)
        assert calls == [
            ("correct", unit, cur_x, cur_y, 0, 0, 0),
            ("cmd", cmd, unit, (tx, ty, extra), 1),
        ], calls
    return len(cases)


def check_0x10(engine):
    """FUN_0045cd90 (S->C 0x10 move to unit): correction FUN_004804e0 first, then FUN_00480c10."""
    unit = 0x20005000
    pkt = engine.alloc(0x40)
    calls = []

    def correct(machine):
        calls.append((
            "correct",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFFFF,
            machine.arg(0),
            machine.arg(1),
            machine.arg(2),
            machine.arg(3),
        ))
        return 0

    def dispatch(machine):
        args_ptr = machine.arg(0)
        args = (machine.r32(args_ptr), machine.r32(args_ptr + 4))
        calls.append((
            "cmd",
            machine.mu.reg_read(emu.UC_X86_REG_ECX),
            machine.mu.reg_read(emu.UC_X86_REG_EDX),
            args,
            machine.arg(1),
        ))
        return 0

    engine.hook(0x4804E0, correct, 4)
    engine.hook(0x480C10, dispatch, 2)

    cases = (
        (0, 0x11, 0x00, 1, 0x12345678, 100, 200),
        (0, 0x22, 0x18, 4, 0xCAFEBABE, 0x1111, 0x2222),
    )
    for unit_type, unit_id, cmd, target_type, target_id, cur_x, cur_y in cases:
        calls.clear()
        write_packet(engine, pkt, struct.pack("<BBIBBIHH", 0x10, unit_type, unit_id, cmd, target_type, target_id, cur_x, cur_y))
        engine.call(0x45CD90, ecx=unit, edx=pkt, limit=CALL_LIMIT)
        assert calls == [
            ("correct", unit, cur_x, cur_y, 0, 0, 0),
            ("cmd", cmd, unit, (target_type, target_id), 1),
        ], calls
    return len(cases)


CHECKS = (
    ("FUN_0045cc70", 0x45CC70, check_0x0c),
    ("FUN_0045ccc0", 0x45CCC0, check_0x0d),
    ("FUN_0045cd10", 0x45CD10, check_0x0e),
    ("FUN_0045cd40", 0x45CD40, check_0x0f),
    ("FUN_0045cd90", 0x45CD90, check_0x10),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0045cc70": (
        (0x45CC7E, b"\x08", b"\x07"),
        (0x45CCA3, b"\x01", b"\x00"),
        (0x45CC70, None, b"\xc3"),
    ),
    "FUN_0045ccc0": (
        (0x45CCF6, b"\x00", b"\x01"),
        (0x45CCDB, b"\x01", b"\x00"),
        (0x45CCC0, None, b"\xc3"),
    ),
    "FUN_0045cd10": (
        (0x45CD1D, b"\x07", b"\x06"),
        (0x45CD28, b"\x01", b"\x00"),
        (0x45CD10, None, b"\xc3"),
    ),
    "FUN_0045cd40": (
        (0x45CD6E, b"\x0c", b"\x0e"),
        (0x45CD78, b"\x01", b"\x00"),
        (0x45CD40, None, b"\xc3"),
    ),
    "FUN_0045cd90": (
        (0x45CDB4, b"\x0c", b"\x0e"),
        (0x45CDC4, b"\x01", b"\x00"),
        (0x45CD90, None, b"\xc3"),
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
