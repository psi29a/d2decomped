# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00404150 (bounded_str_append) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bounded_str_append.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00404150

FUN_00404150 appends the string at [ebp+8] to the buffer at ECX with a
capacity held in EAX, and returns EAX; `ret 4`. The code (0x404150..0x4041c2)
works as follows:

* it walks the destination forward one byte per capacity unit while bytes are
  non-zero, stopping at a NUL or when the budget runs out (n == 0 stops it at
  the start without any walk); `a` is the distance walked;
* if r = capacity - a is zero it measures only and returns a plus the length of
  the second string, with no write at all;
* an empty second string goes straight to the terminator write; otherwise it
  copies one byte per slot while r stays above 1 (when r reaches 1 the source
  keeps advancing without writing), then writes one NUL at the destination end;
* on every returning path EAX evaluates to (a - s2) + q2, where q2 is the
  address where the scan of the second string stopped — with the addresses it
  cancels out and yields a plus the length of the second string.

Callers in the image: 18 call sites inside FUN_00401790. The oracle lays the
destination and the second string out in one allocation behind guard regions,
fills untouched destination space with a pattern so stray or missing writes are
visible, and requires the whole memory image plus EAX to match the model for
each case. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x404150
GUARD = 64           # guards around the layout, so a stray write is visible
DST_LEN = 32         # capacity budgets stay far below this length
TAIL = 24            # zero tail after the second string: its scan always stops

PAD = b"\xab"        # pattern byte filling untouched destination space


def model(img, n, mutation):
    """The expected (memory image, EAX) for FUN_00404150.

    `img` is the whole allocation before the call: the destination starts at
    index GUARD and the second string at 2*GUARD + DST_LEN; `n` is the capacity
    the code receives in EAX.
    """
    out = bytearray(img)
    s2 = 2 * GUARD + DST_LEN

    cur = GUARD
    if out[GUARD] != 0:                                   # a non-empty destination walks
        if mutation == "no_cap_scan":                     # bug: ignore the capacity budget
            while out[cur] != 0 and cur < len(out):
                cur += 1
        else:
            remaining = n
            while True:                                   # walk loop at 0x404162..0x404171
                old = remaining
                remaining -= 1
                if old == 0:
                    break                                 # budget ran out mid-walk
                cur += 1
                if out[cur] == 0:
                    break                                 # found the NUL
    a = cur - GUARD
    r = n - a

    def scan(q):                                          # length of the second string
        while out[q] != 0 and q < len(out):
            q += 1
        return q - s2

    if r == 0:                                            # measure-only path at 0x40417b
        if mutation == "measure_writes_nul":              # bug: a terminator appears anyway
            out[cur] = 0
        return bytes(out), (a + scan(s2)) & 0xFFFFFFFF

    q2 = s2
    if out[s2] != 0:                                      # an empty second string skips the copy
        while True:                                       # copy loop at 0x4041a0..0x4041b5
            skip_last = r == 1 and mutation != "copy_at_last_byte"   # bug: writes the last slot too
            if not skip_last:
                assert cur < len(out), "case writes past the allocation"
                out[cur] = out[q2]
                cur += 1
                r -= 1
            q2 += 1
            if out[q2] == 0:
                break

    if mutation != "no_dest_term":                        # bug: no terminator at all
        assert cur < len(out), "case writes past the allocation"
        out[cur] = 0                                      # MOV byte [ECX],0 at 0x4041bb

    return bytes(out), ((a - s2) + q2) & 0xFFFFFFFF


def make_image(dst_text, second):
    """One allocation: leading guard, the destination region (the text or pure
    pattern, with pattern padding so a missed terminator changes a byte),
    guard, the second string with its zero tail, then a trailing zero run for
    scans that would run away."""
    image = bytearray(PAD * GUARD)
    region = bytearray(PAD * DST_LEN)
    if dst_text is not None:
        region[:len(dst_text)] = dst_text
    image += bytes(region)
    image += PAD * GUARD
    image += second + b"\x00" + b"\x00" * TAIL
    image += b"\x00" * GUARD
    return bytes(image)


def fixed_cases():
    """(destination text or None, capacity, second string): budgets around the
    walk distance on both sides, r landing on 1 and on 0, empty inputs, and a
    pattern-filled destination to pin the measure-only path."""
    return [
        (None, 0, b""),               # no walk, no copy, measure only
        (None, 5, b"ABCDEFG"),        # budget exhausted: measure-only over pattern
        (b"\x00", 1, b"Z"),           # empty destination, r = 1: no copy, NUL at slot 0
        (b"\x00", 3, b"WXYZQ"),       # empty destination: copies WX, then the terminator
        (b"", 1, b"Z"),               # pattern destination: budget spent, measure only
        (b"AB\x00", 0, b"YZ"),        # n == 0: stops at the start, measure only
        (b"AB\x00", 1, b""),          # terminator lands on 'A' (a visible byte)
        (b"AB\x00", 1, b"YZW"),       # r = 1: source never copied, just terminated
        (b"AB\x00", 2, b""),          # walk spent the whole budget exactly on the NUL
        (b"AB\x00", 3, b"YZ"),        # r = 1 at the terminator's next slot
        (b"AB\x00", 5, b"YZWQ"),      # truncated copy into pattern space
        (b"ABCDEFGH\x00", 4, b"Z"),   # budget runs out mid-walk on a text
    ]


def random_cases(rng, n):
    cases = []
    for _ in range(n):
        length = rng.randint(0, 10)
        body = bytes(rng.choice(b"ABCDEFG") for _ in range(length))
        kind = rng.randrange(3)
        if kind == 0:
            dst = None                                            # pattern-filled region
        elif kind == 1:
            dst = body                                           # unterminated: walk uses budget
        else:
            dst = body + b"\x00"                                 # terminated text
        capacity = rng.randint(0, (length + 6) if dst is not None else 9)
        second_len = rng.randint(0, 12)
        second = bytes(rng.choice(b"XYZWQ") for _ in range(second_len))
        cases.append((dst, capacity, second))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    def run_case(dst_text, capacity, second):
        image = make_image(dst_text, second)
        buf = machine.alloc(len(image))
        machine.mu.mem_write(buf, image)
        s2_ptr = buf + 2 * GUARD + DST_LEN
        eax = machine.call(ADDR, s2_ptr, regs={"ECX": buf + GUARD, "EAX": capacity & 0xFFFFFFFF},
                           limit=1_000_000)
        return image, eax, bytearray(machine.read(buf, len(image)))

    def check_one(dst_text, capacity, second, mutation):
        image, eax, got = run_case(dst_text, capacity, second)
        want_img, want_ret = model(image, capacity, mutation)
        problems = []
        if bytes(got) != want_img:
            index = next(i for i, (g, w) in enumerate(zip(bytes(got), want_img)) if g != w)
            problems.append(f"memory differs at index {index} "
                            f"(want={want_img[index]:#x}, got={bytes(got)[index]:#x})")
        if eax != want_ret:
            problems.append(f"EAX={eax & 0xFFFFFFFF:x} want={want_ret:x}")
        return problems

    for number, (dst_text, capacity, second) in enumerate(cases):
        problems = check_one(dst_text, capacity, second, None)
        if problems:
            raise SystemExit(f"case {number} dst={dst_text!r} cap={capacity} s2={second!r}: "
                             + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00404150 (bounded_str_append)")

    if args.mutation_check:
        for mutation in ("no_cap_scan", "measure_writes_nul", "copy_at_last_byte",
                         "no_dest_term"):
            caught = None
            for number, (dst_text, capacity, second) in enumerate(cases):
                problems = check_one(dst_text, capacity, second, mutation)
                if problems:
                    caught = (number, dst_text, capacity, second, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, dst_text, capacity, second, problem = caught
            print(f"caught {mutation}: case {number} dst={dst_text!r} cap={capacity} "
                  f"s2={second!r} {problem}")


if __name__ == "__main__":
    main()