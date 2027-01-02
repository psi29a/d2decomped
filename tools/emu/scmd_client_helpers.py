# SPDX-License-Identifier: GPL-3.0-or-later
"""Run two game.exe 1.14d S->C client packet handlers (FUN_004b3240 and FUN_004c51b0).

# gaps-runs: 004b3240 004c51b0

    uv run python scmd_client_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004b3240 (S->C 0x4e handler, ECX = packet, ret 0, pure leaf): null packet
  is a no-op; otherwise finds the first of 10 sixteen-byte slots at 0x7c0c85
  whose occupied dword (+8, starting at 0x7c0c8d) is 0, writes u16(packet+1)
  at +0, u32(packet+3) at +4, and 1 at +8; drops the packet when all 10 slots
  are full.
- FUN_004c51b0 (S->C 0x7c handler, ECX = packet, ret 0 / tail-jump): looks up
  unit via FUN_00463990(ecx=u32(packet+2), edx=u8(packet+1)); if found,
  tail-jumps to FUN_004c2180(ecx=unit).

Hooked, not claimed: FUN_00463990, FUN_004c2180. Their arguments and order are
recorded and asserted. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("scmd_client_helpers.py requires assertions; do not use python -O")

MERC_SLOT_BASE = 0x7C0C85
MERC_SLOT_STRIDE = 0x10
MERC_SLOT_COUNT = 10
CALL_LIMIT = 100000
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def call_checked(engine, addr, *args, **kwargs):
    """Run engine.call with require_return and assert final ESP matches convention."""
    result = engine.call(addr, *args, limit=CALL_LIMIT, require_return=True, **kwargs)
    esp = engine.mu.reg_read(emu.UC_X86_REG_ESP)
    assert esp == BASE_SP, f"ESP mismatch after {addr:08x}: got {esp:08x}, expected {BASE_SP:08x}"
    return result


def check_s2c_4e_slot_append(engine):
    """FUN_004b3240: pure leaf 10-slot recorder at 0x7c0c85 (stride 0x10)."""
    pkt = engine.alloc(0x10)
    engine.mu.mem_write(MERC_SLOT_BASE, b"\x00" * (MERC_SLOT_STRIDE * MERC_SLOT_COUNT))

    cases = 0
    # 1. Null packet -> no-op.
    call_checked(engine, 0x4B3240, ecx=0)
    assert engine.read(MERC_SLOT_BASE, MERC_SLOT_STRIDE * MERC_SLOT_COUNT) == b"\x00" * (
        MERC_SLOT_STRIDE * MERC_SLOT_COUNT
    )
    cases += 1

    # 2. Fill all 10 slots sequentially (0..9) and verify each slot's +0, +4, +8 fields.
    for index in range(MERC_SLOT_COUNT):
        word_val = 0x1000 + index
        dword_val = 0x20000000 + index * 0x101
        engine.mu.mem_write(pkt, struct.pack("<BHI", 0x4E, word_val, dword_val))
        call_checked(engine, 0x4B3240, ecx=pkt)
        slot = MERC_SLOT_BASE + index * MERC_SLOT_STRIDE
        assert engine.r16(slot) == word_val
        assert engine.r32(slot + 4) == dword_val
        assert engine.r32(slot + 8) == 1
    cases += 1

    # 3. 11th packet when all 10 slots are occupied -> table unchanged.
    snapshot = engine.read(MERC_SLOT_BASE, MERC_SLOT_STRIDE * MERC_SLOT_COUNT)
    engine.mu.mem_write(pkt, struct.pack("<BHI", 0x4E, 0x9999, 0xDEADBEEF))
    call_checked(engine, 0x4B3240, ecx=pkt)
    assert engine.read(MERC_SLOT_BASE, MERC_SLOT_STRIDE * MERC_SLOT_COUNT) == snapshot
    cases += 1
    return cases


def check_s2c_7c_unit_dispatch(engine):
    """FUN_004c51b0: looks up (u32(pkt+2), u8(pkt+1)) via FUN_00463990 and tail-jumps FUN_004c2180."""
    pkt = engine.alloc(0x10)
    engine.mu.mem_write(pkt, struct.pack("<BBI", 0x7C, 0x04, 0x12345678))
    unit_ret = [0]
    events = []

    engine.hook(
        0x463990,
        lambda m: (
            events.append(("find", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))),
            unit_ret[0],
        )[1],
        0,
    )
    engine.hook(0x4C2180, lambda m: (events.append(("dispatch", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0x55)[1], 0)

    cases = 0
    # 1. Unit not found -> does not call FUN_004c2180.
    events.clear()
    unit_ret[0] = 0
    call_checked(engine, 0x4C51B0, ecx=pkt)
    assert events == [("find", 0x12345678, 4)]
    cases += 1

    # 2. Unit found -> tail-jumps to FUN_004c2180(unit) and returns its result.
    events.clear()
    unit_ret[0] = 0x30009999
    assert call_checked(engine, 0x4C51B0, ecx=pkt) == 0x55
    assert events == [("find", 0x12345678, 4), ("dispatch", 0x30009999)]
    cases += 1
    return cases


CHECKS = (
    ("FUN_004b3240", 0x4B3240, check_s2c_4e_slot_append),
    ("FUN_004c51b0", 0x4C51B0, check_s2c_7c_unit_dispatch),
)

# Real defects per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004b3240": (
        (0x4B3257, b"\x10", b"\x20"),
        (0x4B325D, b"\x2d\x0d", b"\x1d\x0d"),
        (0x4B3275, b"\x03", b"\x04"),
        (0x4B3240, None, b"\xc3"),
    ),
    "FUN_004c51b0": (
        (0x4C51B3, b"\x01", b"\x02"),
        (0x4C51B6, b"\x02", b"\x03"),
        (0x4C51B0, None, b"\xc3"),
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
