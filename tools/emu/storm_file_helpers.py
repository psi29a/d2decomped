# SPDX-License-Identifier: GPL-3.0-or-later
"""Run five game.exe 1.14d SOURCE/SFILE.CPP helpers in the emulator on synthetic state.

    uv run python storm_file_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_004151d0 (cdecl dst, &req_len, state, ret 0): PKWARE implode read
  callback; clamps count to min(*req_len, state.size - state.pos), copies via
  real FUN_0041d2a0, advances state.pos, and returns bytes copied.
- FUN_00415210 (cdecl src, &len, state, ret 0): PKWARE implode write callback;
  copies *len bytes to state.dst + state.dst_pos via real FUN_0041d2a0 and
  advances state.dst_pos.
- FUN_004152d0 (EAX = byte_count, ECX = key, EDX = buf, ret 0): MPQ dword
  decryptor using table [0x779048] + 0x1000; decrypts byte_count // 4 dwords
  in place and leaves trailing bytes (< 4) untouched.
- FUN_00415ee0 (stdcall val, ret 4): 0 reports error 0x57 via FUN_0041c340 and
  returns 0 without altering DAT_00778f20; nonzero stores val at DAT_00778f20
  and returns 1.
- FUN_00416710 (stdcall buf, ret 4): 0 reports error 0x57 via FUN_0041c340 and
  returns 0; nonzero calls FUN_00412650(buf, 0x6cf084, 0x1407, 0) and returns 1.

Hooked, not claimed: FUN_0041c340 (SErrSetLastError) and FUN_00412650
(SMemFree). FUN_0041d2a0 (SMemCopy) runs for real. d2d is not compared.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("storm_file_helpers.py requires assertions; do not use python -O")

CRYPT_TABLE_PTR = 0x779048
CALLBACK_GLOBAL = 0x778F20
SFILE_SRC_STR = 0x6CF084
CALL_LIMIT = 200000


def check_implode_read(engine):
    """FUN_004151d0: clamps read to remaining bytes, copies via FUN_0041d2a0, advances pos."""
    src_data = bytes(range(1, 21))
    src_buf = engine.alloc(32)
    dst_buf = engine.alloc(32)
    req_slot = engine.alloc(4)
    state = engine.alloc(20)
    engine.mu.mem_write(src_buf, src_data)
    engine.w32(state + 0x00, src_buf)
    engine.w32(state + 0x04, 0)
    engine.w32(state + 0x08, 0)
    engine.w32(state + 0x0C, 0)
    engine.w32(state + 0x10, len(src_data))

    cases = 0
    # 1. Request 6 bytes from pos 0 -> copies 6, pos becomes 6.
    engine.w32(req_slot, 6)
    engine.mu.mem_write(dst_buf, b"\xcc" * 16)
    got = engine.call(0x4151D0, dst_buf, req_slot, state, limit=CALL_LIMIT)
    assert got == 6 and engine.r32(state + 4) == 6
    assert engine.read(dst_buf, 6) == src_data[:6]
    cases += 1

    # 2. Request 100 bytes from pos 6 (14 remaining) -> clamps to 14, pos becomes 20.
    engine.w32(req_slot, 100)
    engine.mu.mem_write(dst_buf, b"\xdd" * 20)
    got = engine.call(0x4151D0, dst_buf, req_slot, state, limit=CALL_LIMIT)
    assert got == 14 and engine.r32(state + 4) == 20
    assert engine.read(dst_buf, 14) == src_data[6:20]
    cases += 1

    # 3. Request 4 bytes at EOF -> returns 0, pos stays 20.
    engine.w32(req_slot, 4)
    got = engine.call(0x4151D0, dst_buf, req_slot, state, limit=CALL_LIMIT)
    assert got == 0 and engine.r32(state + 4) == 20
    cases += 1
    return cases


def check_implode_write(engine):
    """FUN_00415210: appends *len bytes at state.dst + state.dst_pos via FUN_0041d2a0."""
    src_buf = engine.alloc(32)
    dst_buf = engine.alloc(32)
    len_slot = engine.alloc(4)
    state = engine.alloc(20)
    engine.mu.mem_write(dst_buf, b"\x00" * 32)
    engine.w32(state + 0x08, dst_buf)
    engine.w32(state + 0x0C, 0)

    chunks = (b"Hello", b", ", b"MPQ!")
    written = bytearray()
    for chunk in chunks:
        engine.mu.mem_write(src_buf, chunk)
        engine.w32(len_slot, len(chunk))
        engine.call(0x415210, src_buf, len_slot, state, limit=CALL_LIMIT)
        written.extend(chunk)
        assert engine.r32(state + 0x0C) == len(written)
    assert engine.read(dst_buf, len(written)) == bytes(written)
    return len(chunks)


def ref_mpq_decrypt(data, key, table):
    """Reference MPQ dword decryptor matching FUN_004152d0."""
    out = bytearray(data)
    seed = 0xEEEEEEEE
    count = len(data) // 4
    for idx in range(count):
        seed = (seed + table[key & 0xFF]) & 0xFFFFFFFF
        cipher = struct.unpack_from("<I", out, idx * 4)[0]
        plain = (cipher ^ ((seed + key) & 0xFFFFFFFF)) & 0xFFFFFFFF
        struct.pack_into("<I", out, idx * 4, plain)
        key = ((key >> 11) | (((((~key) & 0xFFFFFFFF) << 21) + 0x11111111) & 0xFFFFFFFF)) & 0xFFFFFFFF
        seed = (plain + seed + ((seed << 5) & 0xFFFFFFFF) + 3) & 0xFFFFFFFF
    return bytes(out)


def check_mpq_decrypt(engine):
    """FUN_004152d0: decrypts byte_count // 4 dwords in place, leaving trailing bytes intact."""
    table_base = engine.alloc(0x1400)
    table = [((i * 0x9E3779B1) ^ (i << 13) ^ 0xA5A55A5A) & 0xFFFFFFFF for i in range(256)]
    for idx, val in enumerate(table):
        engine.w32(table_base + 0x1000 + idx * 4, val)
    engine.w32(CRYPT_TABLE_PTR, table_base)

    buf = engine.alloc(64)
    cases = (
        (0, 0x12345678, b"\xaa\xbb\xcc"),
        (3, 0x12345678, b"\xaa\xbb\xcc"),
        (4, 0x00000000, b"\x11\x22\x33\x44"),
        (16, 0xC1B1E1F1, bytes((i * 19 + 7) & 0xFF for i in range(16))),
        (19, 0xDEADBEEF, bytes((i * 37 + 3) & 0xFF for i in range(19))),
    )
    for nbytes, key, payload in cases:
        engine.mu.mem_write(buf, payload + b"\xfe" * 8)
        engine.call(0x4152D0, ecx=key, edx=buf, regs={"eax": nbytes}, limit=CALL_LIMIT)
        want = ref_mpq_decrypt(payload[:nbytes], key, table) + payload[nbytes:]
        assert engine.read(buf, len(payload)) == want, (nbytes, hex(key))
    return len(cases)


def check_set_callback(engine):
    """FUN_00415ee0: 0 sets error 0x57 and returns 0; nonzero writes DAT_00778f20 and returns 1."""
    errors = []
    engine.hook(0x41C340, lambda m: (errors.append(m.arg(0)), 0)[1], 1)

    cases = 0
    engine.w32(CALLBACK_GLOBAL, 0x11112222)
    errors.clear()
    got = engine.call(0x415EE0, 0, limit=CALL_LIMIT)
    assert (got, engine.r32(CALLBACK_GLOBAL), errors) == (0, 0x11112222, [0x57])
    cases += 1

    for val in (1, 0x00401234, 0xFFFFFFFF):
        errors.clear()
        got = engine.call(0x415EE0, val, limit=CALL_LIMIT)
        assert (got, engine.r32(CALLBACK_GLOBAL), errors) == (1, val, [])
        cases += 1
    return cases


def check_free_buffer(engine):
    """FUN_00416710: null sets error 0x57 and returns 0; non-null frees with line 0x1407 and returns 1."""
    events = []
    engine.hook(0x41C340, lambda m: (events.append(("err", m.arg(0))), 0)[1], 1)
    engine.hook(
        0x412650,
        lambda m: (events.append(("free", m.arg(0), m.arg(1), m.arg(2), m.arg(3))), 1)[1],
        4,
    )

    cases = 0
    events.clear()
    got = engine.call(0x416710, 0, limit=CALL_LIMIT)
    assert (got, events) == (0, [("err", 0x57)])
    cases += 1

    for ptr in (0x20001000, 0x30004000):
        events.clear()
        got = engine.call(0x416710, ptr, limit=CALL_LIMIT)
        assert (got, events) == (1, [("free", ptr, SFILE_SRC_STR, 0x1407, 0)])
        cases += 1
    return cases


CHECKS = (
    ("FUN_004151d0", 0x4151D0, check_implode_read),
    ("FUN_00415210", 0x415210, check_implode_write),
    ("FUN_004152d0", 0x4152D0, check_mpq_decrypt),
    ("FUN_00415ee0", 0x415EE0, check_set_callback),
    ("FUN_00416710", 0x416710, check_free_buffer),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_004151d0": (
        (0x4151E7, b"\x72", b"\x73"),
        (0x4151D0, None, b"\xc3"),
    ),
    "FUN_00415210": (
        (0x415232, b"\x0c", b"\x04"),
        (0x415210, None, b"\xc3"),
    ),
    "FUN_004152d0": (
        (0x4152D7, b"\xee", b"\xef"),
        (0x415320, b"\x03", b"\x04"),
        (0x4152D0, None, b"\xc3"),
    ),
    "FUN_00415ee0": (
        (0x415EEF, b"\x57", b"\x58"),
        (0x415EE0, None, b"\xc2\x04\x00"),
    ),
    "FUN_00416710": (
        (0x41671F, b"\x57", b"\x58"),
        (0x41672E, b"\x07\x14", b"\x08\x14"),
        (0x416710, None, b"\xc2\x04\x00"),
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
