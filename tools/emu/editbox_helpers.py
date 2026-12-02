# SPDX-License-Identifier: GPL-3.0-or-later
"""Run eight game.exe 1.14d UI/editbox.cpp EditBoxImplementation methods in Unicorn.

    uv run python editbox_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004bb4d0 (slot +0x3c, ECX = this, stack0 = int_val, ret 4): formats
  int_val with "%d"; when length > max_chars (+0x34), truncates at
  max_chars - 1 (bugs.md #129), widens into +0x28, and sets caret (+0x36)
  and length (+0x3a).
- FUN_004bb530 (slot +0x38, ECX = this, stack0 = narrow_str, ret 4): widens
  narrow_str into +0x28 (up to +0x34 chars) and sets caret (+0x36) and
  length (+0x3a).
- FUN_004bb560 (slot +0x2c, ECX = this, ret 0): returns 0 if +0x28 is empty,
  else narrows up to +0x34 chars via real FUN_005263e0, parses via _atol,
  and returns the value if (int)val <= *(int*)(this+0x30), else 0.
- FUN_004bb5b0 (slot +0x30, ECX = this, stack0 = out_buf, ret 4): narrows
  +0x28 into out_buf (up to +0x34 chars) via real FUN_005263e0.
- FUN_004bb5e0 (slot +0x0c, ECX = this, stack0 = event, ret 4): sets
  +0x3e = 1 and returns 0.
- FUN_004bb600 (slot +0x10, ECX = this, stack0 = event, ret 4): when
  +0x3e != 0, clears +0x46 = 0 and +0x3e = 0; returns 0.
- FUN_004bb9b0 (slot +0x24, ECX = this, stack0 = event, ret 4): increments
  caret +0x36 while < length +0x3a; returns 1.
- FUN_004bb9d0 (slot +0x28, ECX = this, stack0 = event, ret 4): decrements
  caret +0x36 while > 0; returns 1.

All eight methods run natively (with CRT __heap_init/__mtinit and OS-version
hooks 0x681b00/0x681baf so CRT _sprintf and _atol run natively; zero game
functions are hooked). d2d is not compared.
"""
import argparse
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EIP

if not __debug__:
    sys.exit("editbox_helpers.py requires assertions; do not use python -O")

CALL_LIMIT = 500000
EDITBOX_SIZE = 0x5A
BUF_CHARS = 32


def call_native(engine, addr, *args, **kwargs):
    """Run one native function and require it to reach emu.RET_MAGIC."""
    got = engine.call(addr, *args, limit=CALL_LIMIT, **kwargs)
    eip = engine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise RuntimeError(f"call {addr:#x} stopped at {eip:#x} before RET_MAGIC")
    return got


def make_editbox(engine, max_chars=8, max_val=999999):
    """Allocate a synthetic EditBoxImplementation with a wide buffer at +0x28."""
    box = engine.alloc(EDITBOX_SIZE)
    wide_buf = engine.alloc((BUF_CHARS + 1) * 2)
    engine.mu.mem_write(box, b"\x00" * EDITBOX_SIZE)
    engine.mu.mem_write(wide_buf, b"\x00" * ((BUF_CHARS + 1) * 2))
    engine.w32(box + 0x28, wide_buf)
    engine.w32(box + 0x30, max_val & 0xFFFFFFFF)
    engine.mu.mem_write(box + 0x34, struct.pack("<H", max_chars))
    return box, wide_buf


def read_wide(engine, ptr):
    """Read a NUL-terminated UTF-16LE string from emulator memory."""
    raw = engine.read(ptr, (BUF_CHARS + 1) * 2)
    chars = []
    for idx in range(0, len(raw), 2):
        code = struct.unpack_from("<H", raw, idx)[0]
        if code == 0:
            break
        chars.append(chr(code))
    return "".join(chars)


def write_wide(engine, ptr, text):
    """Write a NUL-terminated UTF-16LE string into emulator memory."""
    encoded = text.encode("utf-16le") + b"\x00\x00"
    engine.mu.mem_write(ptr, encoded)


def check_set_int(engine):
    """FUN_004bb4d0: formats %d, truncates to max_chars - 1 when len > max_chars (bugs.md #129)."""
    box, wide_buf = make_editbox(engine, max_chars=4)
    cases = 0

    for val, want in ((0, "0"), (42, "42"), (1234, "1234"), (-123, "-123")):
        call_native(engine, 0x4BB4D0, val & 0xFFFFFFFF, ecx=box)
        assert read_wide(engine, wide_buf) == want, (val, read_wide(engine, wide_buf))
        assert engine.r32(box + 0x36) == len(want)
        assert engine.r32(box + 0x3A) == len(want)
        cases += 1

    # bugs.md #129: "12345" has length 5 > max_chars (4), so index 4-1 = 3 is NULed -> "123".
    call_native(engine, 0x4BB4D0, 12345, ecx=box)
    assert read_wide(engine, wide_buf) == "123"
    assert engine.r32(box + 0x36) == 3 and engine.r32(box + 0x3A) == 3
    cases += 1
    return cases


def check_set_text(engine):
    """FUN_004bb530: widens narrow string into +0x28 up to +0x34 chars, updates caret and length."""
    box, wide_buf = make_editbox(engine, max_chars=5)
    src = engine.alloc(32)
    cases = 0

    for text, want in (("", ""), ("abc", "abc"), ("12345", "12345"), ("1234567", "1234")):
        engine.mu.mem_write(src, text.encode("ascii") + b"\x00")
        call_native(engine, 0x4BB530, src, ecx=box)
        assert read_wide(engine, wide_buf) == want, (text, read_wide(engine, wide_buf))
        assert engine.r32(box + 0x36) == len(want)
        assert engine.r32(box + 0x3A) == len(want)
        cases += 1
    return cases


def check_get_int(engine):
    """FUN_004bb560: 0 for empty or value > max_val (+0x30), else parsed _atol value."""
    box, wide_buf = make_editbox(engine, max_chars=6, max_val=500)
    cases = 0

    for text, want in (("", 0), ("0", 0), ("123", 123), ("500", 500), ("501", 0), ("-10", (-10) & 0xFFFFFFFF)):
        write_wide(engine, wide_buf, text)
        got = call_native(engine, 0x4BB560, ecx=box)
        assert got == want, (text, got, want)
        cases += 1
    return cases


def check_get_text(engine):
    """FUN_004bb5b0: narrows +0x28 into out_buf up to +0x34 chars."""
    box, wide_buf = make_editbox(engine, max_chars=4)
    out_buf = engine.alloc(32)
    cases = 0

    for text, want in (("", b""), ("99", b"99"), ("123", b"123"), ("123456", b"123")):
        write_wide(engine, wide_buf, text)
        engine.mu.mem_write(out_buf, b"\xcc" * 32)
        call_native(engine, 0x4BB5B0, out_buf, ecx=box)
        assert engine.cstr(out_buf) == want.decode("ascii"), (text, engine.cstr(out_buf))
        cases += 1
    return cases


def check_press(engine):
    """FUN_004bb5e0: sets +0x3e = 1 and returns 0."""
    box, _ = make_editbox(engine)
    assert engine.r32(box + 0x3E) == 0
    got = call_native(engine, 0x4BB5E0, 0, ecx=box)
    assert got == 0 and engine.r32(box + 0x3E) == 1
    return 1


def check_release(engine):
    """FUN_004bb600: clears +0x46 and +0x3e only when +0x3e != 0; returns 0."""
    box, _ = make_editbox(engine)
    cases = 0

    # 1. Not pressed (+0x3e == 0): +0x46 untouched.
    engine.w32(box + 0x3E, 0)
    engine.w32(box + 0x46, 17)
    assert call_native(engine, 0x4BB600, 0, ecx=box) == 0
    assert engine.r32(box + 0x46) == 17 and engine.r32(box + 0x3E) == 0
    cases += 1

    # 2. Pressed (+0x3e != 0): both +0x46 and +0x3e cleared.
    engine.w32(box + 0x3E, 1)
    engine.w32(box + 0x46, 17)
    assert call_native(engine, 0x4BB600, 0, ecx=box) == 0
    assert engine.r32(box + 0x46) == 0 and engine.r32(box + 0x3E) == 0
    cases += 1
    return cases


def check_caret_right(engine):
    """FUN_004bb9b0: increments +0x36 while < +0x3a; returns 1."""
    box, _ = make_editbox(engine)
    engine.w32(box + 0x3A, 3)
    engine.w32(box + 0x36, 2)
    cases = 0

    assert call_native(engine, 0x4BB9B0, 0, ecx=box) == 1 and engine.r32(box + 0x36) == 3
    assert call_native(engine, 0x4BB9B0, 0, ecx=box) == 1 and engine.r32(box + 0x36) == 3
    cases += 2
    return cases


def check_caret_left(engine):
    """FUN_004bb9d0: decrements +0x36 while > 0; returns 1."""
    box, _ = make_editbox(engine)
    engine.w32(box + 0x36, 1)
    cases = 0

    assert call_native(engine, 0x4BB9D0, 0, ecx=box) == 1 and engine.r32(box + 0x36) == 0
    assert call_native(engine, 0x4BB9D0, 0, ecx=box) == 1 and engine.r32(box + 0x36) == 0
    cases += 2
    return cases


CHECKS = (
    ("FUN_004bb4d0", 0x4BB4D0, check_set_int),
    ("FUN_004bb530", 0x4BB530, check_set_text),
    ("FUN_004bb560", 0x4BB560, check_get_int),
    ("FUN_004bb5b0", 0x4BB5B0, check_get_text),
    ("FUN_004bb5e0", 0x4BB5E0, check_press),
    ("FUN_004bb600", 0x4BB600, check_release),
    ("FUN_004bb9b0", 0x4BB9B0, check_caret_right),
    ("FUN_004bb9d0", 0x4BB9D0, check_caret_left),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004bb4d0": (
        (0x4BB522, b"\x36", b"\x32"),
        (0x4BB4D0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004bb530": (
        (0x4BB550, b"\x36", b"\x32"),
        (0x4BB530, None, b"\xc2\x04\x00"),
    ),
    "FUN_004bb560": (
        (0x4BB59D, b"\x9f", b"\x9d"),
        (0x4BB560, None, b"\x33\xc0\xc3"),
    ),
    "FUN_004bb5b0": (
        (0x4BB5B6, b"\x34", b"\x36"),
        (0x4BB5B0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004bb5e0": (
        (0x4BB5E3, b"\x01", b"\x00"),
        (0x4BB5E0, None, b"\xc2\x04\x00"),
    ),
    "FUN_004bb600": (
        (0x4BB605, b"\x74", b"\x75"),
        (0x4BB600, None, b"\xc2\x04\x00"),
    ),
    "FUN_004bb9b0": (
        (0x4BB9B6, b"\x7d", b"\x7f"),
        (0x4BB9B0, None, b"\x33\xc0\xc2\x04\x00"),
    ),
    "FUN_004bb9d0": (
        (0x4BB9D5, b"\x7e", b"\x7c"),
        (0x4BB9D0, None, b"\x33\xc0\xc2\x04\x00"),
    ),
}


def run_check(executable, check, patches=()):
    """Run one check in a fresh emulator after applying byte patches; return its case count."""
    engine = emu.Emu(exe=executable)
    engine.hook(0x681B00, lambda m: (m.w32(m.arg(0), 2), 0)[1], 0)
    engine.hook(0x681BAF, lambda m: (m.w32(m.arg(0), 6), 0)[1], 0)
    engine.call(0x68C7D1, 1)  # CRT __heap_init
    engine.call(0x688FBB)  # CRT __mtinit (TLS/locale for _sprintf and _atol)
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
