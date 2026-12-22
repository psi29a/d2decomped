# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c7130 (bnet_chat_decode) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_chat_decode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006c7130

`FUN_006c7130` (`0x6c7130..0x6c72d2`, 421 bytes, no calls; Disasm to
/tmp/bk668.txt on 2026-12-16) is the UTF-16 to UTF-8 encoder of the Battle.net
chat path: `d2d_bnet_chat_command` (`FUN_0051af40`, C->S 0x0E) is its only
caller (names.tsv). It takes six stack words (`RET 0x18`): arg0 the destination
buffer, arg1 its capacity, arg2 the source buffer of UTF-16 code units, arg3 the
unit count (`0x7fffffff` walks until a NUL unit instead), arg4 a nullable slot
receiving the bytes written and arg5 a nullable slot receiving the units
consumed. Per unit it reads a code point: a high surrogate (`0xD800..0xDBFF`)
whose next unit is a low one (`0xDC00..0xDFFF`) joins into `(hi-0xD800)*0x400 +
(lo-0xDC00) + 0x10000` over two units, any other unit stands alone (lone
surrogates encode raw). The UTF-8 length comes from the bucket chain `< 0x80`
1, `< 0x800` 2, `< 0x10000` 3, `< 0x200000` 4, `< 0x4000000` 5, `<= 0x7fffffff`
6, above that the value becomes 0xFFFD at length 2. A unit of 0 stores one 0x00
byte and stops with 0. When the character does not fit the capacity the length
comes back with nothing written; a window that runs out without a NUL unit
answers -1; the high surrogate whose second unit sits at or past the window end
also answers -1. The bytes are written back to front from the end of the
character: `length-1` continuation bytes `0x80 | ((cp >> 6k) & 0x3f)` from the
least significant group, then the lead byte from the stride-4 table at
`0x6fcda0` (`00 c0 e0 f0 f8 fc`, read with pefile on 2026-12-16) OR'd with
`cp >> 6*(length-1)`. The backward encoder dispatches through the jump table at
`0x6c72d8` (entries `0x6c728a 0x6c727c 0x6c726e 0x6c7260 0x6c7252 0x6c7244`
for length 1..6). Both counters go out through the epilogue on path: arg4 gets
the bytes written, arg5 the units consumed (the NUL unit itself is not counted,
the walk stops on it before advancing the source cursor).

The twin length-only walk `FUN_006c7030` (`utf16_to_utf8_len`,
`tools/emu/utf16_to_utf8_len.py`) shares the bucket chain and the surrogate
join; this function adds the encoding, the capacity check and the counters.

The observables of a case: the returned EAX (unsigned), the destination block
image (capacity bytes plus padding past it, so a stray write shows) and the two
counter slots (decoy 0xDEADBEEF before the call, `None` when the slot argument
is null). The function is pure, so no callee is hooked. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught: the NUL path (`nul_not_written`, `nul_overflow_returns_zero`), the
capacity answer (`overflow_returns_zero`, `dst_end_off_by_one`), the surrogate
join (`surrogate_pair_not_decoded`, `surrogate_high_bound_wrong`,
`surrogate_low_bound_wrong`, `pair_offset_wrong`, `pair_consumes_one_word`),
the length chain (`len_bound_wrong`), the encoding (`lead_table_wrong`,
`lead_shift_lost`, `cont_mask_wrong`, `shift_order_wrong`), the window answer
(`exhaustion_returns_zero`) and the counters (`out4_off_by_one`,
`out5_off_by_one_word`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

FUNC = 0x6C7130
NAME = "bnet_chat_decode"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
UNLIMITED = 0x7FFFFFFF          # the arg3 value that walks until a NUL unit
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 100000
DST_PAD = 32                    # watched padding past the capacity, so a stray write shows
OUT_DECOY = 0xDEADBEEF
LEADS = {1: 0x00, 2: 0xC0, 3: 0xE0, 4: 0xF0, 5: 0xF8, 6: 0xFC}   # table 0x6fcda0, stride 4


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    alone: the counters and the destination image are computed from the case,
    independent of what the run produces."""
    words = case["words"]
    size = case["size"]
    dst = bytearray(pattern(size + DST_PAD, case["seed"]))

    def word(i):
        return words[i] if i < len(words) else 0

    end = UNLIMITED if case["n"] == UNLIMITED else case["n"]
    cur = 0                                  # source unit cursor
    written = 0                              # destination bytes written
    retval = None
    while cur < end:
        w = word(cur)
        consumed = 1
        cp = w
        hi_end = 0xDBFE if mutation == "surrogate_high_bound_wrong" else 0xDBFF
        if mutation != "surrogate_pair_not_decoded" and 0xD800 <= w <= hi_end:
            nxt = cur + 1
            if nxt >= end:
                retval = -1                  # the second unit is at or past the window
                break
            w2 = word(nxt)
            low_ok = (w2 <= 0xDFFF) if mutation == "surrogate_low_bound_wrong" \
                else (0xDC00 <= w2 <= 0xDFFF)
            if low_ok:
                if mutation == "pair_offset_wrong":
                    cp = (w - 0xD800) * 0x400 + (w2 - 0xDC00)
                else:
                    cp = (w - 0xD800) * 0x400 + (w2 - 0xDC00) + 0x10000
                consumed = 1 if mutation == "pair_consumes_one_word" else 2
        if cp == 0:                          # the NUL unit stores one byte and stops
            if written >= size:
                retval = 0 if mutation == "nul_overflow_returns_zero" else 1
                break
            dst[written] = 0xFF if mutation == "nul_not_written" else 0x00
            written += 1
            retval = 0
            break
        if cp < 0x80:
            length = 1
        elif cp < (0x700 if mutation == "len_bound_wrong" else 0x800):
            length = 2
        elif cp < 0x10000:
            length = 3
        elif cp < 0x200000:
            length = 4
        elif cp < 0x4000000:
            length = 5
        elif cp <= UNLIMITED:
            length = 6
        else:
            cp, length = 0xFFFD, 2
        room = size - 1 if mutation == "dst_end_off_by_one" else size
        if written + length > room:          # exact fit is allowed (JA, not JAE)
            retval = 0 if mutation == "overflow_returns_zero" else length
            break
        pos = written + length               # written back to front
        mask = 0x1F if mutation == "cont_mask_wrong" else 0x3F
        for k in range(length - 1):
            pos -= 1
            shift = 6 * (length - 2 - k) if mutation == "shift_order_wrong" else 6 * k
            dst[pos] = 0x80 | ((cp >> shift) & mask)
        pos -= 1
        lead = 0xE1 if (mutation == "lead_table_wrong" and length == 3) else LEADS[length]
        if mutation == "lead_shift_lost":
            dst[pos] = (lead | (cp & 0xFF)) & 0xFF
        else:
            dst[pos] = (lead | ((cp >> (6 * (length - 1))) & 0xFF)) & 0xFF
        written += length
        cur += consumed
    if retval is None:
        retval = 0 if mutation == "exhaustion_returns_zero" else -1
    out4 = out5 = None
    if case["out4"]:
        out4 = written + 1 if mutation == "out4_off_by_one" else written
    if case["out5"]:
        out5 = cur + 1 if mutation == "out5_off_by_one_word" else cur
    return {"retval": retval & MASK32, "dst": bytes(dst), "out4": out4, "out5": out5}


def fixed_cases():
    """The branches the random walk may miss: both counter slots, null slots, a
    zero capacity, an exact fit, the window edges and the surrogate corners."""
    def case(words, n, size, out4=True, out5=True, seed=7):
        return {"words": words, "n": n, "size": size, "out4": out4, "out5": out5, "seed": seed}

    return [
        case([0x0041, 0x0042, 0x0000], 3, 16),                    # "AB" + NUL: 3 bytes, 2 units counted
        case([0x00E9, 0x0000], 2, 16),                            # a two-byte code point
        case([0x0750, 0x0000], 2, 16, seed=11),                   # just under the 0x800 bucket edge
        case([0xD83D, 0xDE00, 0x0000], 3, 16),                    # U+1F600 as a pair: 4 bytes + NUL
        case([0xD800, 0x0000], 2, 16, seed=13),                   # lone high surrogate: raw 3 bytes + NUL
        case([0xD800], 1, 16),                                    # high surrogate with no next unit: -1
        case([0x0041, 0x0000], 0, 16),                            # zero window: -1, counters 0/0
        case([0x0041, 0x0042], 2, 16, seed=17),                   # window out before a NUL: -1 with 2/2
        case([0x0750, 0x0000], 2, 1),                             # capacity too small: the length 2 comes back
        case([0x0750, 0x0000], 2, 2),                             # exact fit, then the NUL has no room: 1
        case([0x0041, 0x0042, 0x0043, 0x0044, 0x0000], UNLIMITED, 16),   # sentinel walk to the NUL unit
        case([0x0041, 0x0000], 2, 16, out4=False, out5=False),    # both counter slots null
        case([0x0041, 0x0000], 2, 0),                             # zero capacity: the length 1 comes back
        case([0xDBFF, 0xDFFF, 0x0000], 3, 16, seed=19),           # the top pair U+10FFFF: F4 8F BF AF
        case([0xD800, 0xE000, 0x0000], 3, 16),                    # high surrogate before a non-low unit
        case([0xD800, 0x0041, 0x0000], 3, 16, seed=23),           # high surrogate before 'A'
        case([0x00E9, 0x4E2D, 0xD83D, 0xDE00, 0x0000], 5, 16),    # a mixed run: 2 + 3 + 4 bytes + NUL
        case([0xDE00, 0x0000], 2, 16, seed=29),                   # a lone low surrogate: raw 3 bytes + NUL
    ]


def random_case(rng):
    """A random unit run over a mix of buckets and surrogate shapes; the window
    ends early now and then, the sentinel now and then, the counters both ways."""
    words = []
    for _ in range(rng.randrange(0, 12)):
        kind = rng.randrange(6)
        if kind == 0:
            words.append(rng.randrange(1, 0x80))                  # one byte
        elif kind == 1:
            words.append(rng.randrange(0x80, 0x800))              # two bytes
        elif kind == 2:
            words.append(rng.randrange(0x800, 0x10000))           # three bytes
        elif kind == 3:
            hi = rng.randrange(0xD800, 0xDC00)                    # paired, lone high or bogus partner
            words.append(rng.choice([hi, rng.randrange(0xDC00, 0xE000), rng.randrange(1, 0x80)]))
        else:
            words.append(rng.randrange(1, 0x10000))
    if rng.randrange(2):
        words.append(0x0000)
    n = UNLIMITED if rng.randrange(5) == 0 else rng.randrange(0, len(words) + 4)
    if n == UNLIMITED and 0x0000 not in words:
        words.append(0x0000)                                      # the sentinel walk needs a NUL unit
    return {"words": words, "n": n, "size": rng.randrange(0, 24),
            "out4": rng.randrange(2) == 0, "out5": rng.randrange(2) == 0,
            "seed": rng.randrange(1 << 20)}


OBSERVABLES = ("retval", "dst", "out4", "out5")

MUTATIONS = ("nul_not_written", "nul_overflow_returns_zero", "overflow_returns_zero",
             "dst_end_off_by_one", "surrogate_pair_not_decoded", "surrogate_high_bound_wrong",
             "surrogate_low_bound_wrong", "pair_offset_wrong", "pair_consumes_one_word",
             "len_bound_wrong", "lead_table_wrong", "lead_shift_lost", "cont_mask_wrong",
             "shift_order_wrong", "exhaustion_returns_zero", "out4_off_by_one",
             "out5_off_by_one_word")


class Rig:
    """One emulator; each case lays out its own blocks, so nothing carries over."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, case):
        machine = self.machine
        size = case["size"]
        block = pattern(size + DST_PAD, case["seed"])
        dst = machine.alloc(len(block))
        machine.mu.mem_write(dst, block)
        src = machine.alloc(2 * len(case["words"]) + 64)
        if case["words"]:
            machine.mu.mem_write(src, b"".join(struct.pack("<H", w) for w in case["words"]))
        out4 = machine.alloc(8) if case["out4"] else 0
        out5 = machine.alloc(8) if case["out5"] else 0
        for slot in (out4, out5):
            if slot:
                machine.w32(slot, OUT_DECOY)
        retval = machine.call(FUNC, dst, size, src, case["n"], out4, out5, limit=CALL_LIMIT)
        return {"retval": retval & MASK32,
                "dst": machine.read(dst, len(block)),
                "out4": machine.r32(out4) if case["out4"] else None,
                "out5": machine.r32(out5) if case["out5"] else None}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "dst":
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) or isinstance(want, int):
        return f"got={got!r} want={want!r}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(exe)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} words={[hex(w) for w in case['words']]} "
                        f"n={case['n']:#x} size={case['size']} out4={case['out4']} "
                        f"out5={case['out5']} {key}: {describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()