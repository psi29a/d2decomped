# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051ddd0 (hex_token_triple_decode) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hex_token_triple_decode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051ddd0

FUN_0051ddd0 takes a source string in `[ebp+8]` and an out pointer in `[ebp+0xc]`,
with the two other out pointers in ECX and EDX, and returns through `ret 0x8`.
It zeroes the three dwords, then answers 0 when the source pointer is null.
Otherwise `FUN_004135d0` copies the source string into a frame buffer: it writes
at most 0x1f characters and closes them with a NUL at the buffer's 0x20th byte,
or stops on a source NUL and writes that instead, so the frame tail past the
string keeps whatever was there. `FUN_0051dd50` (`table_hex_encode`) then turns
the first sixteen of those bytes into hex digits in place and leaves a mask byte
in its output dword, and a sixteen-pass loop folds the digits into a running
dword: `_tolower` the byte, subtract 0x57 past 0x61 else 0x30, then
`EBX += (2*EBX) ^ value` from a start of 3. A match against the low byte of that
mask is required; a mismatch answers 0 with the three dwords left at zero.

On a match the frame buffer is permuted by swapping index i with `(i+7) & 0xf`
walking i down from 0xf, then each of the sixteen bytes goes through `_toupper`
and is rewritten: at or below 0x37 signed it takes `(hash & 7) ^ byte` and the
hash 0x13ac9741 shifts right 3, between 0x38 and 0x40 it takes `(i & 1) ^ byte`,
and 0x41 and up stay. Three `FUN_004135d0` copies then lay out three strings in
the frame: characters 0 and 1 plus a NUL over the low three bytes of the mask
dword at `[ebp-0x3c]`, characters 2..7 plus a NUL at `[ebp-0x2c]`, and
characters 8..15 plus a NUL at `[ebp-0x38]`. Three `_strtoul` calls with base
0x10 and a null end pointer turn those strings into the dwords ECX, EDX and
`[ebp+0xc]` point at. EAX is 1 on that path and 0 on the two exits above.

The oracle runs `FUN_004135d0`, `FUN_0051dd50`, `_tolower`, `_toupper` and
`__security_check_cookie` from game.exe and hooks only `_strtoul`, which records
the sixteen bytes at its string pointer along with the end pointer and base and
answers a value from a per-case table. The observables of a case are the three
output dwords, the recorded `_strtoul` calls, EAX, the final ESP and the whole
0x48-byte frame window, which the case pre-fills with 0x5a so the bytes the
function leaves alone (the gap at `[ebp-0x2f]`, the byte at `[ebp-0x25]` and the
buffer tail past the source's NUL) stay visible. Fixed cases search for two
tokens whose fold matches the mask, keep one that does not, and add a short
token, an empty string and a null source pointer; `--mutation-check` plants one
defect at a time in the model and each mutant has to be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x51DDD0
STRTOL = 0x6867B2            # _strtoul: the one callee this oracle hooks
TABLE = 0x6DF238             # the signed lookup FUN_0051dd50 reads
COOKIE = 0x749DE0            # the security cookie the prologue and epilogue xor
M32 = 0xFFFFFFFF
FRAME = 0x48                 # bytes the prologue reserves below EBP
PATTERN = 0x5A               # frame fill: 'Z', which is no hex digit
WINDOW = 16                  # bytes read at each _strtoul string pointer
OUT_GARBAGE = 0xDEADBEEF
STRTOL_BASE = 0x51510000     # the value the _strtoul hook answers, per call
ALPHABET = b"0123456789ABCDEFXYZ-=+.*"


class CaseFailure(Exception):
    pass


def s8(v):
    return v - 256 if v > 127 else v


def digit(nibble):
    return nibble + (0x37 if nibble > 9 else 0x30)


def load_table(machine):
    """The 256-byte signed lookup FUN_0051dd50 runs its eight passes over."""
    return [s8(b) for b in machine.read(TABLE, 256)]


def encode(data, table, mutation=None):
    """FUN_0051dd50 over sixteen bytes: the hex digits it writes and its mask."""
    out = bytearray(16)
    mask = 0
    for i in range(8):
        t1 = table[data[2 * i]]
        t2 = table[data[2 * i + 1]]
        v = (t2 + (t1 * 3) * 8) & M32
        wrapped = v >= 0x100
        if mutation == "encode_mask_never":
            wrapped = False
        if wrapped:
            v -= 0x100
            mask |= 1 << i
        out[2 * i] = digit((v >> 4) & 0xF)
        out[2 * i + 1] = digit(v & 0xF)
    return bytes(out), mask


def fold(buf, mutation=None):
    """The sixteen-pass dword the checksum loop builds over the digits."""
    h = 0 if mutation == "fold_start_zero" else 3
    count = 15 if mutation == "fold_count_15" else 16
    for i in range(count):
        c = buf[i]
        if mutation != "fold_no_tolower" and 0x41 <= c <= 0x5A:
            c += 0x20
        if mutation == "fold_fold_swapped":
            v = (c - 0x30) if c >= 0x61 else (c - 0x57)
        else:
            v = (c - 0x57) if c >= 0x61 else (c - 0x30)
        twice = h if mutation == "fold_double_dropped" else (2 * h) & M32
        if mutation == "fold_add_before_xor":
            mixed = ((h + twice) & M32) ^ v
        else:
            mixed = (twice ^ v)
        h = (h + mixed) & M32
    return h


def permute(buf, mutation=None):
    """The swap pass: index i trades with (i+7) & 0xf, walking i down."""
    if mutation == "swap_skipped":
        return bytes(buf)
    order = range(16) if mutation == "swap_walk_up" else range(15, -1, -1)
    step = 8 if mutation == "swap_step_8" else 7
    buf = bytearray(buf)
    for i in order:
        j = (i + step) & 0xF
        buf[i], buf[j] = buf[j], buf[i]
    return bytes(buf)


def mix(buf, mutation=None):
    """The toupper pass over the permuted digits, with the frame hash shifting.

    FUN_0051dd50 emits upper-case digits, so _toupper leaves the bytes as they
    are here; the walk direction and the two bound tests are what the
    mutants can move.
    """
    buf = bytearray(buf)
    h = 0x13AC9740 if mutation == "mix_hash_seed_other" else 0x13AC9741
    order = range(16) if mutation == "mix_walk_up" else range(15, -1, -1)
    for i in order:
        c = s8(buf[i])
        if 0x61 <= c <= 0x7A:
            c -= 0x20
        al = c & 0xFF
        buf[i] = al
        low = 0x30 if mutation == "mix_low_bound_30" else 0x37
        high = 0x47 if mutation == "mix_high_bound_47" else 0x41
        if s8(al) > low:
            if s8(al) < high:
                parity = 0 if mutation == "mix_parity_dropped" else (i & 1)
                buf[i] = parity ^ al
        else:
            width = 0xF if mutation == "mix_width_15" else 7
            buf[i] = ((h & width) ^ al) & 0xFF
            h = (h >> (2 if mutation == "mix_shift_2" else 3)) & M32
    return bytes(buf)


def copy_string(frame, dst, read, n, mutation=None):
    """FUN_004135d0: the string at read(), at most n-1 characters, NUL closed.

    The helper stops on a source NUL and writes it; when the character budget
    runs out first it drops the NUL at dst+n-1 instead of copying more.
    """
    limit = n - 1 if mutation != "copy_count_one_short" else n - 2
    written = 0
    while written < limit:
        c = read(written)
        frame[dst + written] = c
        written += 1
        if c == 0:
            return
    frame[dst + written] = 0


def at(off):
    """A negative ebp offset as an index into the frame window."""
    return FRAME + off


def model(src, table, mutation=None):
    """Predict one case: the frame window, the three dwords, EAX, the calls.

    ``src`` is the bytes at the source pointer, or None for the null pointer.
    """
    frame = bytearray([PATTERN]) * FRAME
    if src is not None:
        copy_string(frame, at(-0x24), lambda i: src[i] if i < len(src) else 0, 32, mutation)
        digits, mask = encode(bytes(frame[at(-0x24):at(-0x24) + 16]), table, mutation)
        frame[at(-0x24):at(-0x24) + 16] = digits
        frame[at(-0x3C):at(-0x3C) + 4] = struct.pack("<I", mask)
        if (fold(bytes(frame[at(-0x24):at(-0x24) + 16]), mutation) & 0xFF) != mask:
            return dict(frame=bytes(frame), outs=[0, 0, 0], eax=0, calls=[])
        body = mix(permute(bytes(frame[at(-0x24):at(-0x24) + 16]), mutation), mutation)
        frame[at(-0x24):at(-0x24) + 16] = body
        copy_string(frame, at(-0x3C), lambda i: frame[at(-0x24) + i], 3, mutation)
        copy_string(frame, at(-0x2C), lambda i: frame[at(-0x22) + i], 7, mutation)
        copy_string(frame, at(-0x38), lambda i: frame[at(-0x1C) + i], 9, mutation)
        calls = [(bytes(frame[at(p):at(p) + WINDOW]), 0, 0x10) for p in (-0x3C, -0x2C, -0x38)]
        outs = [STRTOL_BASE, STRTOL_BASE + 1, STRTOL_BASE + 2]
        if mutation == "out_order_swapped":
            outs = [outs[1], outs[0], outs[2]]
        return dict(frame=bytes(frame), outs=outs, eax=1, calls=calls)
    if mutation == "null_path_keeps_garbage":
        return dict(frame=bytes(frame), outs=[OUT_GARBAGE] * 3, eax=0, calls=[])
    return dict(frame=bytes(frame), outs=[0, 0, 0], eax=0, calls=[])


def stamped(frame, cookie, ebp, ptrs, mutation=None):
    """The writes the function makes outside the modelled byte moves."""
    frame = bytearray(frame)
    frame[at(-0x44):at(-0x44) + 4] = struct.pack("<I", 0 if mutation == "layout_out0_slot_other" else ptrs[0])
    frame[at(-0x48):at(-0x48) + 4] = struct.pack("<I", ptrs[1])
    frame[at(-0x40):at(-0x40) + 4] = struct.pack("<I", ptrs[2])
    frame[at(-0x04):at(-0x04) + 4] = struct.pack("<I", (cookie ^ ebp) & M32)
    return bytes(frame)


def find_tokens(table, pool, want):
    """Searching fixtures whose fold lands on the mask the encode produced."""
    found = []
    for src in pool:
        digits, mask = encode(src, table)
        if (fold(digits) & 0xFF) == mask:
            found.append(src)
            if len(found) >= want:
                break
    if len(found) < want:
        raise SystemExit(f"find_tokens: only {len(found)} of {want} searching fixtures matched")
    return found


def run_case(machine, table, cookie, src, mutation=None, state=None):
    state["calls"] = []
    state["index"] = 0
    if src is None:
        source = 0
    else:
        source = machine.alloc(len(src) + 64)
        machine.mu.mem_write(source, bytes(src) + b"\x00" + bytes([PATTERN]) * 63)
    ptrs = []
    for _ in range(3):
        out = machine.alloc(16)
        machine.mu.mem_write(out, struct.pack("<I", OUT_GARBAGE) + bytes([PATTERN]) * 12)
        ptrs.append(out)

    sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * 3
    ebp = sp - 4
    machine.mu.mem_write(ebp - FRAME, bytes([PATTERN]) * FRAME)

    machine.call(ADDR, source, ptrs[2], ecx=ptrs[0], edx=ptrs[1], limit=20_000)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")

    want = model(src, table, mutation)
    want_frame = stamped(want["frame"], cookie, ebp, ptrs, mutation)
    got_frame = bytes(machine.read(ebp - FRAME, FRAME))
    if got_frame != want_frame:
        diffs = [i for i in range(FRAME) if got_frame[i] != want_frame[i]]
        raise CaseFailure(f"frame differs at {diffs[:8]} of {len(diffs)} bytes")
    for i, out in enumerate(ptrs):
        got_out = machine.r32(out)
        if got_out != want["outs"][i]:
            raise CaseFailure(f"out{i} = {got_out:#x}, want {want['outs'][i]:#x}")
    got_eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if got_eax != want["eax"]:
        raise CaseFailure(f"EAX = {got_eax:#x}, want {want['eax']:#x}")
    if state["calls"] != want["calls"]:
        raise CaseFailure(f"_strtoul calls differ: got {state['calls']} want {want['calls']}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != sp + 12:
        raise CaseFailure(f"ESP after ret 8 = {esp:#x}, want {sp + 12:#x}")


MUTATIONS = [
    "encode_mask_never",
    "fold_start_zero",
    "fold_count_15",
    "fold_no_tolower",
    "fold_fold_swapped",
    "fold_double_dropped",
    "fold_add_before_xor",
    "swap_step_8",
    "swap_walk_up",
    "swap_skipped",
    "mix_walk_up",
    "mix_low_bound_30",
    "mix_high_bound_47",
    "mix_parity_dropped",
    "mix_width_15",
    "mix_shift_2",
    "mix_hash_seed_other",
    "copy_count_one_short",
    "out_order_swapped",
    "layout_out0_slot_other",
    "null_path_keeps_garbage",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    table = load_table(machine)
    cookie = machine.r32(COOKIE)
    state = {"calls": [], "index": 0}

    def strtoul_stub(e):
        text = bytes(e.read(e.arg(0), WINDOW))
        state["calls"].append((text, e.arg(1), e.arg(2)))
        value = STRTOL_BASE + state["index"]
        state["index"] += 1
        return value

    machine.hook(STRTOL, strtoul_stub, 0)

    rng = random.Random(args.seed)
    pool = [bytes(rng.choice(ALPHABET) for _ in range(16)) for _ in range(200000)]
    matches = find_tokens(table, pool, 24)
    token_a, token_b = matches[0], matches[1]
    mismatch = next(c for c in pool if (fold(encode(c, table)[0]) & 0xFF) != encode(c, table)[1])

    fixed = [token_a, token_b, mismatch, b"D2DK", b"", None]
    n_random = max(0, args.count - len(fixed))
    randoms = []
    for _i in range(n_random):
        pick = rng.randrange(3)
        if pick == 0:
            randoms.append(rng.choice(matches))
        elif pick == 1:
            randoms.append(bytes(rng.choice(ALPHABET) for _ in range(rng.randrange(1, 33))))
        else:
            randoms.append(None)

    cases = fixed + randoms
    failures = 0
    for index, src in enumerate(cases):
        try:
            run_case(machine, table, cookie, src, state=state)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            shown = "null" if src is None else src.hex()
            print(f"case {index} {shown}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(cases)} cases failed")
    print(f"ok: {len(cases)} cases")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, src in enumerate(fixed):
                try:
                    run_case(machine, table, cookie, src, mutation=mutation, state=state)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()