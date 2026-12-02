# SPDX-License-Identifier: GPL-3.0-or-later
"""Run seven game.exe 1.14d SHA.cpp and SRP.cpp helpers in Unicorn.

    uv run python sha1_pool_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_00527dc0 (ECX = pool_state, ret 0): clears dwords +0 and +0x48 and
  returns pool_state.
- FUN_00527e70 (ECX = &pool_state_ptr, stack0 = out, stack1 = n, ret 8):
  drains n bytes from the 20-byte pool at +0x34..+0x48 (remaining count at
  +0x48), refilling +0x34 = SHA-1(+0xc || +0x34 || +0x20) via real SHA-1
  whenever the pool runs dry.
- FUN_005284f0 (ECX = ctx, ret 0): returns 1 if *(uint32*)ctx != 0, else 0.
- FUN_00528c90 (ECX = state[5], EAX = block[64], ret 0): unrolled 80-round
  SHA-1 block compression, updating state[0..4] in place.
- FUN_00529f50 (ECX = sha_ctx, ret 0): initializes SHA-1 IVs at +0..+0x10 and
  zeroes the 64-bit bit counter at +0x14..+0x18.
- FUN_00529f80 (ECX = sha_ctx, EDX = data, stack0 = len, ret 4): SHA-1
  streaming update with 64-bit bit counter carry and 64-byte block buffering.
- FUN_0052a040 (ECX = out[20], EDX = sha_ctx, ret 0): SHA-1 padding, length
  append, and 20-byte big-endian digest output.

All seven functions run natively with zero hooks (CRT memcpy runs natively).
d2d is not compared.
"""
import argparse
import hashlib
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EIP

if not __debug__:
    sys.exit("sha1_pool_helpers.py requires assertions; do not use python -O")

CALL_LIMIT = 500000
SHA1_IV = (0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0)
SHA_CTX_SIZE = 0x5C


def call_native(engine, addr, *args, **kwargs):
    """Run one native function and require it to reach emu.RET_MAGIC."""
    got = engine.call(addr, *args, limit=CALL_LIMIT, **kwargs)
    eip = engine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise RuntimeError(f"call {addr:#x} stopped at {eip:#x} before RET_MAGIC")
    return got


def rotl32(val, shift):
    """32-bit left rotation."""
    return ((val << shift) | (val >> (32 - shift))) & 0xFFFFFFFF


def ref_sha1_compress(state, block):
    """Reference FIPS 180-4 SHA-1 compression of one 64-byte block."""
    words = list(struct.unpack(">16I", block))
    for idx in range(16, 80):
        words.append(rotl32(words[idx - 3] ^ words[idx - 8] ^ words[idx - 14] ^ words[idx - 16], 1))
    reg_a, reg_b, reg_c, reg_d, reg_e = state
    for idx in range(80):
        if idx < 20:
            func = (reg_b & reg_c) | ((~reg_b) & reg_d)
            const = 0x5A827999
        elif idx < 40:
            func = reg_b ^ reg_c ^ reg_d
            const = 0x6ED9EBA1
        elif idx < 60:
            func = (reg_b & reg_c) | (reg_b & reg_d) | (reg_c & reg_d)
            const = 0x8F1BBCDC
        else:
            func = reg_b ^ reg_c ^ reg_d
            const = 0xCA62C1D6
        temp = (rotl32(reg_a, 5) + func + reg_e + const + words[idx]) & 0xFFFFFFFF
        reg_e = reg_d
        reg_d = reg_c
        reg_c = rotl32(reg_b, 30)
        reg_b = reg_a
        reg_a = temp
    return tuple((prev + delta) & 0xFFFFFFFF for prev, delta in zip(state, (reg_a, reg_b, reg_c, reg_d, reg_e)))


def ref_pool_draw(seed_a, seed_b, pool, remaining, count):
    """Reference model for FUN_00527e70."""
    out = bytearray()
    while remaining < count:
        if remaining:
            out.extend(pool[20 - remaining:])
            count -= remaining
        pool = hashlib.sha1(seed_a + pool + seed_b).digest()
        remaining = 20
    if count:
        start = 20 - remaining
        out.extend(pool[start:start + count])
        remaining -= count
    return bytes(out), pool, remaining


def check_pool_init(engine):
    """FUN_00527dc0: clears +0 and +0x48, preserves interior bytes, returns state."""
    state = engine.alloc(0x4C)
    engine.mu.mem_write(state, b"\xaa" * 0x4C)
    got = call_native(engine, 0x527DC0, ecx=state)
    assert got == state
    assert engine.r32(state + 0x00) == 0
    assert engine.r32(state + 0x48) == 0
    assert engine.read(state + 0x04, 0x44) == b"\xaa" * 0x44
    return 1


def check_pool_draw(engine):
    """FUN_00527e70: drains pool bytes and refills via real SHA-1(+0xc || +0x34 || +0x20)."""
    state = engine.alloc(0x4C)
    state_holder = engine.alloc(4)
    out_buf = engine.alloc(128)
    engine.w32(state_holder, state)

    seed_a = bytes(range(0x10, 0x24))
    seed_b = bytes(range(0x40, 0x54))
    pool = bytes(range(0x80, 0x94))
    remaining = 12
    engine.mu.mem_write(state + 0x0C, seed_a)
    engine.mu.mem_write(state + 0x20, seed_b)
    engine.mu.mem_write(state + 0x34, pool)
    engine.w32(state + 0x48, remaining)

    cases = 0
    for count in (0, 5, 7, 20, 32, 65):
        engine.mu.mem_write(out_buf, b"\xcc" * 128)
        call_native(engine, 0x527E70, out_buf, count, ecx=state_holder)
        want, pool, remaining = ref_pool_draw(seed_a, seed_b, pool, remaining, count)
        assert engine.read(out_buf, count) == want, count
        assert engine.read(out_buf + count, 4) == b"\xcc" * 4, count
        assert engine.read(state + 0x34, 20) == pool, count
        assert engine.r32(state + 0x48) == remaining, count
        cases += 1
    return cases


def check_ctx_is_set(engine):
    """FUN_005284f0: returns 1 when *ctx != 0, else 0."""
    ctx = engine.alloc(4)
    cases = 0
    for val, want in ((0, 0), (1, 1), (0xFFFFFFFF, 1)):
        engine.w32(ctx, val)
        assert call_native(engine, 0x5284F0, ecx=ctx) == want, val
        cases += 1
    return cases


def check_sha1_compress(engine):
    """FUN_00528c90: unrolled 80-round SHA-1 block compression matches reference."""
    state_buf = engine.alloc(20)
    block_buf = engine.alloc(64)
    blocks = (
        b"\x00" * 64,
        b"abc\x80" + b"\x00" * 52 + struct.pack(">Q", 24),
        bytes((idx * 37 + 13) & 0xFF for idx in range(64)),
    )
    cases = 0
    for block in blocks:
        engine.mu.mem_write(state_buf, struct.pack("<5I", *SHA1_IV))
        engine.mu.mem_write(block_buf, block)
        call_native(engine, 0x528C90, ecx=state_buf, regs={"eax": block_buf})
        got = struct.unpack("<5I", engine.read(state_buf, 20))
        want = ref_sha1_compress(SHA1_IV, block)
        assert got == want, (got, want)
        cases += 1
    return cases


def check_sha1_init(engine):
    """FUN_00529f50: writes standard SHA-1 IVs and zeroes bit counters."""
    ctx = engine.alloc(SHA_CTX_SIZE)
    engine.mu.mem_write(ctx, b"\x55" * SHA_CTX_SIZE)
    call_native(engine, 0x529F50, ecx=ctx)
    got_iv = struct.unpack("<5I", engine.read(ctx, 20))
    assert got_iv == SHA1_IV, got_iv
    assert engine.r32(ctx + 0x14) == 0 and engine.r32(ctx + 0x18) == 0
    return 1


def check_sha1_update(engine):
    """FUN_00529f80: streaming updates across 64-byte boundaries and 32-bit bit-count carry."""
    ctx = engine.alloc(SHA_CTX_SIZE)
    data_buf = engine.alloc(256)
    digest_buf = engine.alloc(20)
    cases = 0

    # 1. Multi-chunk streaming across 63, 64, 65 byte boundaries.
    payload = bytes((idx * 19 + 5) & 0xFF for idx in range(195))
    for splits in ((0, 195), (63, 1, 131), (64, 64, 67), (10, 54, 1, 130)):
        call_native(engine, 0x529F50, ecx=ctx)
        offset = 0
        for chunk_len in splits:
            chunk = payload[offset:offset + chunk_len]
            engine.mu.mem_write(data_buf, chunk)
            call_native(engine, 0x529F80, chunk_len, ecx=ctx, edx=data_buf)
            offset += chunk_len
            assert engine.r32(ctx + 0x14) == offset * 8, (splits, offset)
        call_native(engine, 0x52A040, ecx=digest_buf, edx=ctx)
        assert engine.read(digest_buf, 20) == hashlib.sha1(payload).digest(), splits
        cases += 1

    # 2. 32-bit bit-counter carry: +0x14 wraps past 2^32, incrementing +0x18.
    call_native(engine, 0x529F50, ecx=ctx)
    engine.w32(ctx + 0x14, 0xFFFFFFF0)
    engine.w32(ctx + 0x18, 0)
    engine.mu.mem_write(data_buf, b"ABCD")
    call_native(engine, 0x529F80, 4, ecx=ctx, edx=data_buf)
    assert engine.r32(ctx + 0x14) == 0x00000010 and engine.r32(ctx + 0x18) == 1
    cases += 1

    return cases


def check_sha1_final(engine):
    """FUN_0052a040: full SHA-1 padding and big-endian digest across boundary lengths."""
    ctx = engine.alloc(SHA_CTX_SIZE)
    data_buf = engine.alloc(256)
    digest_buf = engine.alloc(24)
    cases = 0

    for length in (0, 1, 3, 55, 56, 63, 64, 65, 128, 200):
        msg = bytes((idx * 29 + 11) & 0xFF for idx in range(length))
        engine.mu.mem_write(data_buf, msg)
        engine.mu.mem_write(digest_buf, b"\xee" * 24)
        call_native(engine, 0x529F50, ecx=ctx)
        if length:
            call_native(engine, 0x529F80, length, ecx=ctx, edx=data_buf)
        call_native(engine, 0x52A040, ecx=digest_buf, edx=ctx)
        assert engine.read(digest_buf, 20) == hashlib.sha1(msg).digest(), length
        assert engine.read(digest_buf + 20, 4) == b"\xee" * 4, length
        cases += 1
    return cases


CHECKS = (
    ("FUN_00527dc0", 0x527DC0, check_pool_init),
    ("FUN_00527e70", 0x527E70, check_pool_draw),
    ("FUN_005284f0", 0x5284F0, check_ctx_is_set),
    ("FUN_00528c90", 0x528C90, check_sha1_compress),
    ("FUN_00529f50", 0x529F50, check_sha1_init),
    ("FUN_00529f80", 0x529F80, check_sha1_update),
    ("FUN_0052a040", 0x52A040, check_sha1_final),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_00527dc0": (
        (0x527DCA, b"\x48", b"\x44"),
        (0x527DC0, None, b"\xc3"),
    ),
    "FUN_00527e70": (
        (0x527F00, b"\x14", b"\x13"),
        (0x527E70, None, b"\xc2\x08\x00"),
    ),
    "FUN_005284f0": (
        (0x5284F5, b"\x95", b"\x94"),
        (0x5284F0, None, b"\x33\xc0\xc3"),
    ),
    "FUN_00528c90": (
        (0x529F30, b"\xc1\x62\xca", b"\xc2\x62\xca"),
        (0x528C90, None, b"\xc3"),
    ),
    "FUN_00529f50": (
        (0x529F54, b"\x01", b"\x02"),
        (0x529F50, None, b"\xc3"),
    ),
    "FUN_00529f80": (
        (0x529FA9, b"\x73", b"\x72"),
        (0x529FBC, b"\x3f", b"\x40"),
        (0x529F80, None, b"\xc2\x04\x00"),
    ),
    "FUN_0052a040": (
        (0x52A101, b"\x14", b"\x13"),
        (0x52A040, None, b"\xc3"),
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
