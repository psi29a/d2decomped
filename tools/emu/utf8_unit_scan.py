# SPDX-License-Identifier: GPL-3.0-or-lent
"""Verify FUN_006c72f0 (utf8_unit_scan) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python utf8_unit_scan.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c72f0

FUN_006c72f0 (cdecl, ret 0xc) walks a text and counts tokens like the reader documented in
tbl-strings.md ("The second UTF-8 reader"), with *taken receiving the bytes walked. XrefsTo
finds no references, so no caller reaches it; the oracle pins what the machine code does
either way. Each iteration reads c = sign-extended *cur and the class k at
mem[(int32)c + 0x6FCCA0] — a wrapped index: bytes below 0x80 reach the table properly, high
bytes land on fixed data below it. cur + k >= end stops with (0xFFFFFFFF - k). A class of
1..5 sums the sign-extended bytes cur..cur+k base-64 (k+1 reads; the jump table at 0x6C73F4
positions the loop entry by class), subtracts bias[k] from the dword offsets at 0x6FCC88 and:
v <= 0xFFFF counts one token, a 0 v stops after counting it, 0x10000..0x10FFFF counts two,
more than that counts one. A class above 5 skips the sums with an out-of-range bias read and
does not advance; generated cases stay off those bytes because such a walk can spin. The loop
ends at end: it returns -1 with *taken = bytes walked. Null text or zero length store 0
through *taken and return -1. len == 0x7fffffff would set the end to 0xFFFFFFFF — no case
exercises it since the walk would leave the heap.

## The oracle

Each case writes its buffer, poisons *taken, runs the real code and compares return value and
stored word against a Python model that reads classes and biases live from the same emulated
memory. Generation draws only from bytes whose class stays within 0..5 on the real route, so
heads stay walkable; the safe alphabet holds plain ASCII plus high bytes whose wrapped class
hits fixed data. Modes cover plain strings, NUL-unit stops at each position, F7 heads (its
wrapped class is 3) with tails, sequences cut short by the end, whole-sequence tails and the
null-argument shapes. Mutants predict a zero-extended lead index like the reader's MOVZX form
(safe high bytes such as 0xE0 take different classes on that route), a sum one digit short, a
dropped v == 0 stop and a taken store left at zero; each is caught when some generated case
shows the mutant prediction disagreeing with the real run. The two-token branch
(0x10000..0x10FFFF) has no generated case that reaches it — ASCII units stay under 0x10000 and
the reachable high-lead sums land outside — so it stays unprobed rather than claimed.

Harness note: the wrapped class read must use the masked address; an unmapped one would raise
instead of returning the fixed data byte the code sees.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6c72f0
CLS_BASE = 0x6FCCA0
BIAS_BASE = 0x6FCC88
MASK = 0xFFFFFFFF
SENTINEL = 0xDEADBEEF          # what *taken holds before the walk writes bytes-walked
CALL_LIMIT = 50000
MODEL_CAP = 100000             # cap the model walk so a stuck mutant fails instead of spinning


def s8(b):
    return b - 256 if b >= 128 else b


def class_map(e):
    """The class each byte reaches, computed exactly as the code's wrapped index does."""
    out = []
    for b in range(256):
        out.append(e.read((s8(b) + CLS_BASE) & MASK, 1)[0])
    return out


def safe_alphabet(cls):
    """Bytes whose class stays within the table's 0..5 on the real route."""
    return [b for b in range(256) if cls[b] <= 5]


def model_walk(e, buf, n, zero_extend=False, short_sum=False, no_zero_stop=False):
    """Predict (ret, taken) for a walk over buf of length n; taken is the bytes-walked value
    a store would land. Mutant flags alter the sums the way a wrong implementation might."""
    end = (buf + n) & MASK

    def u8(a):
        return e.read(a & MASK, 1)[0]

    cur = buf
    start = buf
    units = 0
    for _ in range(MODEL_CAP):
        if cur >= end:
            break
        b = u8(cur)
        c = b if zero_extend else s8(b)
        k = u8((c + CLS_BASE) & MASK)
        if (cur + k) & MASK >= end:
            return (MASK - k) & MASK, cur - start     # or eax,-1; sub eax,edi
        acc = 0
        walked = 0
        if k <= 5:
            digits = k if short_sum else k + 1       # the real block reads k+1 bytes
            for i in range(digits):
                acc = (acc * 64 + s8(u8(cur + i))) & MASK
            walked = digits
            cur += digits
        bias = e.r32((BIAS_BASE + 4 * k) & MASK)
        v = (acc - bias) & MASK
        if v <= 0xFFFF:
            units += 1
            if v == 0 and not no_zero_stop:
                return units & MASK, cur - start     # je lands on the store with eax counted
        elif v <= 0x10FFFF:
            units += 2
        else:
            units += 1
    else:
        raise RuntimeError("model walk did not finish — mutant stuck")
    return 0xFFFFFFFF, cur - start                   # or eax,-1 at the loop end


def make_case(cls, seed):
    """One deterministic case: (data bytes or None for a NULL text, length to pass, store)."""
    rng = random.Random(seed)
    alphabet = safe_alphabet(cls)
    ascii_bytes = [b for b in alphabet if b < 128]
    mode = seed % 7

    if mode == 0:                                    # plain walks over the safe alphabet
        n = rng.randrange(0, 49)
        return bytes(rng.choice(alphabet) for _ in range(n)), n, True

    if mode == 1:                                    # a NUL unit stops the walk somewhere
        n = rng.randrange(2, 40)
        data = bytearray(rng.choice(ascii_bytes) for _ in range(n))
        data[rng.randrange(0, n)] = 0                # a NUL unit somewhere inside the text
        return bytes(data), n, True

    if mode == 2:                                    # F7 heads (wrapped class 3) with a tail
        parts = []
        for _ in range(rng.randrange(1, 5)):
            if rng.random() < 0.6:
                parts.append(bytes([0xF7]) + bytes(rng.choice(alphabet) for _ in range(3)))
            else:
                parts.append(bytes(rng.choice(alphabet) for _ in range(rng.randrange(1, 6))))
        data = b"".join(parts)
        data = data[:rng.randrange(len(data) + 1)]
        return data, len(data), True

    if mode == 3:                                    # a sequence cut short by the end
        n = rng.randrange(0, 48)
        head = bytes(rng.choice(ascii_bytes) for _ in range(n))
        tail = rng.randrange(0, 4)                   # under the k+1 = 4 digits F7 needs
        data = head + bytes([0xF7]) + bytes(rng.choice(alphabet) for _ in range(tail))
        return data, len(data), True

    if mode == 4:                                    # a whole sequence exactly at the end
        n = rng.randrange(0, 32)
        head = bytes(rng.choice(ascii_bytes) for _ in range(n))
        data = head + bytes([0xF7]) + bytes(rng.choice(alphabet) for _ in range(3))
        return data, len(data), True

    if mode == 5:                                    # null shapes: no text / zero length / no slot
        choice = rng.randrange(4)
        filler = bytes(rng.choice(ascii_bytes) for _ in range(rng.randrange(0, 8)))
        if choice == 0:
            return None, rng.randrange(1, 8), True   # text NULL with a live *taken
        if choice == 1:
            return b"", rng.randrange(1, 8), True    # zero length over a real buffer
        if choice == 2:
            return filler, len(filler), False        # *taken is NULL; the slot must stay
        return None, rng.randrange(1, 8), False      # text NULL and no slot

    n = rng.randrange(1, 80)                         # mixed strings that reach high heads
    return bytes(rng.choice(alphabet) for _ in range(n)), n, True


def execute(e, data, n, store_taken):
    """Run the real function once over data (None stands for a NULL text pointer); return
    (ret, word, buf) where word is *taken after the run — SENTINEL when no slot existed."""
    buf = e.alloc(max(len(data) if data else 0, 16))
    if data:
        e.mu.mem_write(buf, bytes(data))
    slot = e.alloc(8)
    e.w32(slot, SENTINEL)
    first = 0 if data is None else buf
    third = slot if store_taken else 0
    ret = e.call(FUNC, first, n, third, limit=CALL_LIMIT)
    return ret & MASK, e.r32(slot), buf


class CaseFailure(Exception):
    pass


MUTANT_FLAGS = {"zero_extend_lead": dict(zero_extend=True), "short_sum": dict(short_sum=True),
                "no_zero_stop": dict(no_zero_stop=True)}


def verify_case(e, case, claim=None):
    """Base: the faithful model must agree with the run. With a mutant claim: does that
    prediction disagree with what the real run produced on this case?"""
    data, n, store_taken = case
    ret, word, buf = execute(e, data, n, store_taken)

    if not store_taken and word != SENTINEL:
        raise CaseFailure(f"the NULL *taken shape wrote {word:#x} over the slot")

    if data is None:
        want_ret, want_taken = MASK, 0               # the null path stores 0 through *taken
    else:
        flags = {} if claim == "taken_zero" else MUTANT_FLAGS.get(claim) or {}
        want_ret, want_taken = model_walk(e, buf, n, **flags)

    if claim is None:
        if ret != want_ret or (store_taken and word != want_taken):
            raise CaseFailure(
                f"real run ret={ret:#x} taken={word:#x} vs model ret={want_ret:#x} "
                f"taken={want_taken:#x} for {data!r}")
        return False

    if claim == "taken_zero":
        return store_taken and data is not None and word != 0
    return ret != want_ret or (store_taken and word != want_taken)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261345)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    cls = class_map(machine)
    alphabet = safe_alphabet(cls)
    if not any(b >= 128 and cls[b] > 0 for b in alphabet):
        print("note: no safe high byte reaches a nonzero class; digit mutants lean on F7")

    made = 0
    seed = args.seed
    while made < args.count:
        case = make_case(cls, seed + made)
        try:
            verify_case(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}, mode {(seed+made)%7}): "
                             f"{err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_006c72f0 utf8_unit_scan")

    if args.mutation_check:
        for claim in ("zero_extend_lead", "short_sum", "no_zero_stop", "taken_zero"):
            caught = False
            probe = 0
            while not caught and probe < 400:
                case = make_case(cls, args.seed + 7000 + probe)
                try:
                    caught = verify_case(machine, case, claim=claim)
                except CaseFailure as err:
                    raise SystemExit(f"mutant {claim} broke the harness on seed "
                                     f"{args.seed + 7000 + probe}: {err}") from None
                except RuntimeError:                 # a stuck mutant walk hangs too
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_006c72f0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()