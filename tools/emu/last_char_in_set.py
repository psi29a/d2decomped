# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005271a0 (last_char_in_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python last_char_in_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005271a0

FUN_005271a0 takes ECX a narrow (byte) set of characters and EDI a wide text,
ends in a plain `RET` and answers in AL. It widens the set into a 20-word frame
buffer five bytes at a time, measures that buffer and the text with wide_length
(0x526800), then compares the text's last unit against the widened set's words
and answers 1 on the first equality.

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x2c
    [EBP-4] = [0x749de0] ^ EBP                    ; the stack cookie
    [EBP-0x2c] .. [EBP-0x8] = 0                   ; the 20-word buffer, zeroed
    EAX = 0
  loop:                                           ; 0x5271d0
    for k in 0..4: c = set[EAX+k]
      c == 0: EAX += k, leave the loop
      else:    buffer[EAX+k] = c (zero-extended)
    all five non-zero: EAX += 5; while EAX < 0x14 repeat
  after:                                          ; 0x527240
    set[EAX] == 0: buffer[EAX] = 0                ; the terminator slot
    else:          buffer[EAX-1] = 0              ; the cut, as narrow_to_wide does
    ESI = wide_length(buffer)                     ; the widened set's length
    EAX = wide_length(EDI)                        ; the text's length
    ESI <= 0: skip the loop                       ; an empty set keeps EAX as the text length
    for ECX in 0 .. ESI-1:
      if word[EDI + EAX*2 - 2] == buffer[ECX]: answer 1
    answer 0                                      ; XOR AL,AL

Three facts the disassembly fixes and the oracle pins:

- The unit compared is the text's LAST one, read at `EDI + len*2 - 2`. An empty
  text (EAX 0) therefore reads the word BEFORE the text pointer, at `EDI - 2`;
  the callers' name buffers carry a real unit there, and the oracle plants one.
- The widening is `narrow_to_wide`'s rule with a count of 20. A set of 20
  non-zero bytes whose 21st byte is 0 writes the terminator slot `buffer[20]`,
  past the 20-word frame buffer: in the real frame that store lands on the low
  half of the stack cookie at `[EBP-4]`, and `buffer[19]` keeps its byte. Only
  a non-zero 21st byte clears the word before the cursor (`buffer[19] = 0`, the
  cut). A set shorter than 20 leaves the cookie intact. The real
  `__security_check_cookie` (0x681a48) compares ECX with `0x749de0` and jumps to
  its mismatch path (0x6889d6) otherwise, so a 20-byte set takes that path in
  the game; the oracle hooks the check, as label_compose.py does, and records
  that EAX survives it.
- The answer is not a clean 0/1. On no match the exit at 0x527281 is
  `XOR AL,AL`, which clears only AL: the returned EAX is the compared unit with
  its low byte cleared (`unit & 0xff00`), and for an empty set — where ESI is 0
  and the loop is skipped — it is the text's length with its low byte cleared.
  A match goes through `MOV AL,1` at 0x527297 and answers 1, because a set holds
  bytes only and so can never equal a unit above 0xff.

The stock sets the two callers pass are read from the image: `"s"` at 0x6e03a8
and `"sz"` at 0x6e0398 (label_compose.md records both; `"aeiou"` sits at
0x6e038c for the first-character predicate FUN_00527090).

The oracle hooks wide_length and the cookie check, runs the entry for real and
compares the returned EAX, the set block and the text block against a model of
the widening and the comparison above. The fixed cases cover the empty set, the
empty text with a planted unit before it, a unit above 0xff, a set of 19, 20
and 21 characters, a set with an interior NUL and a set whose 21st byte is
non-zero; random cases cover the rest. `--mutation-check`
plants one defect per run; a mutant must be caught.

`d2d` keeps its own label connectors (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5271A0                  # last_char_in_set
WLEN = 0x526800                  # wide_length: ECX a wide string, plain ret
COOKIE = 0x681A48                # __security_check_cookie: no-op here
CAP = 20                         # the frame buffer holds 20 words
PRE = 0x0073                     # the unit planted at text - 2 for an empty text
CALL_LIMIT = 100000

ALPHABET = list("aeiousz") + ["\u00e9", "\u4e2d"]      # set characters and wide units
LAST = [ord(c) for c in "szex"]                        # biases the last unit toward a set member


def pack(units):
    return b"".join(struct.pack("<H", u) for u in units) + b"\x00\x00"


def widen(setb, cut=True, cap=CAP):
    """The `cap` words the entry builds from the set.

    `cut` is the trailing store's rule: a zero byte there leaves the slot zero,
    a non-zero one clears the word before it (narrow_to_wide's truncation).

    The walk stops with the cursor on the NUL's own index: a zero byte found at
    offset k inside a block adds k to the cursor (0x52722e/33/38/3d), and a
    block of five non-zero bytes adds 5 until the cursor reaches the bound.
    """
    buf = [0] * cap
    i = 0
    while True:
        k = 0
        while k < 5:
            c = setb[i + k] if i + k < len(setb) else 0
            if not c:
                break
            if i + k < cap:
                buf[i + k] = c
            k += 1
        if k < 5:
            i += k
            break
        i += 5
        if i >= cap:
            break
    c = setb[i] if i < len(setb) else 0
    if not cut:
        return buf
    if not c:
        # the NUL is at the cursor: its slot is zeroed, past the bound that
        # store lands on the stack canary at [EBP-4]
        if i < cap:
            buf[i] = 0
    elif 0 < i and i - 1 < cap:
        # a non-zero byte at the cursor clears the word before it
        buf[i - 1] = 0
    return buf


def set_len(buf):
    n = 0
    while n < len(buf) and buf[n]:
        n += 1
    return n


def model(setb, units, mutation=None, pre=PRE):
    """The EAX the entry answers, from the case alone."""
    buf = widen(setb, cut=mutation != "widen_cut_dropped",
                cap=CAP - 1 if mutation == "widen_cap_off_by_one" else CAP)
    n = set_len(buf)
    if mutation == "set_length_off_by_one":
        n = max(0, n - 1)
    # the unit compared: the text's last one, or the word before it when empty
    last = units[-1] if units else None
    if last is None:
        last = 0 if mutation == "empty_text_reads_unit_zero" else pre
    if mutation == "compare_first_unit":
        last = units[0] if units else last
    if mutation == "compare_byte_not_word":
        last &= 0xFF
    if n == 0:
        # the loop is skipped: EAX still holds wide_length(text), whose low
        # byte is zero, so the answer is that length's high byte
        return 1 if mutation == "empty_set_answers_one" else (len(units) & 0xFF00)
    hit = any(buf[i] == last for i in range(n))
    if mutation == "match_test_inverted":
        return 0 if hit else 1
    return 1 if hit else (last & 0xFF00)


class Rig:
    """One emulator; wide_length and the cookie check are hooked and logged."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.lengths = []
        self.cookies = []
        self.machine.hook(WLEN, self.on_wlen, 0)
        self.machine.hook(COOKIE, self.on_cookie, 0)

    def on_wlen(self, e):
        src = e.mu.reg_read(UC_X86_REG_ECX)
        n = 0
        if src:
            while e.r16(src + 2 * n):
                n += 1
        self.lengths.append((src, n))
        return n

    def on_cookie(self, e):
        self.cookies.append(e.mu.reg_read(UC_X86_REG_ECX))
        return e.mu.reg_read(UC_X86_REG_EAX)

    def setup(self, spec):
        m = self.machine
        self.lengths = []
        self.cookies = []
        setb = bytes(spec["set"]) + b"\x00"
        setp = m.put(setb)
        # the text block carries a unit before it, read when the text is empty
        blk = m.alloc(2 * (len(spec["units"]) + 4) + 8)
        m.mu.mem_write(blk + 2, struct.pack("<H", spec["pre"]))
        text = blk + 4
        m.mu.mem_write(text, pack(spec["units"]))
        return dict(spec, setp=setp, text=text, blk=blk)


SETB_STOCK_S = b"s"
SETB_STOCK_SZ = b"sz"


def case(setb=(), units=(), pre=PRE):
    return {"set": tuple(setb), "units": tuple(units), "pre": pre}


def fixed_cases():
    """The empty set, the empty text, the unit above 0xff, the set at 19, 20 and
    21 characters, the set with an interior NUL and the set whose 21st byte is
    non-zero."""
    return [
        case(),                                                     # empty set, empty text
        case(setb=b"s", units=()),                                  # empty text, pre "s"
        case(setb=b"sz", units=()),                                 # empty text, pre "s" in "sz"
        case(setb=b"s", units=(ord("s"),)),                         # a match
        case(setb=b"s", units=(ord("z"),)),                         # no match, low unit
        case(setb=b"sz", units=(ord("z"),)),                        # a match in "sz"
        case(setb=b"s", units=(ord("s"), 0x100)),                   # the last unit is above 0xff
        case(setb=b"s", units=(0x11E3,)),                           # no match, high unit
        case(setb=b"ab\x00cdefgh", units=(ord("a"),)),              # interior NUL: "a" kept
        case(setb=b"ab\x00cdefgh", units=(ord("c"),)),              # interior NUL: "c" dropped
        case(setb=bytes(range(ord("A"), ord("A") + 19)), units=(ord("S"),)),   # 19 characters
        case(setb=bytes(range(ord("A"), ord("A") + 20)), units=(ord("T"),)),   # 20: the cut
        case(setb=bytes(range(ord("A"), ord("A") + 20)), units=(ord("S"),)),   # 20: index 18 kept
        case(setb=bytes(range(ord("A"), ord("A") + 21)), units=(ord("T"),)),   # 21: index 19 cut
        case(setb=bytes(range(ord("A"), ord("A") + 21)), units=(ord("U"),)),   # 21: index 20 absent
        case(setb=b"abcdefghijklmnopqrs\x00TUVWXYZ", units=(ord("s"),)),        # NUL at 19
        case(setb=SETB_STOCK_S, units=(ord("s"),)),                 # the stock "s" set
        case(setb=SETB_STOCK_SZ, units=(ord("z"),)),                # the stock "sz" set
    ]


def random_case(rng):
    """A set of 0..30 bytes drawn from a small alphabet with occasional NULs,
    and a text of 0..12 units, its last one often a set member."""
    n = rng.randrange(0, 31)
    setb = tuple(rng.choice([0] * 2 + [ord(c) for c in ALPHABET[:6]]) for _ in range(n))
    m = rng.randrange(0, 13)
    units = tuple(rng.randrange(1, 0x10000) for _ in range(m))
    if units and rng.random() < 0.5:
        units = units[:-1] + (rng.choice(LAST),)
    return case(setb=setb, units=units, pre=rng.choice([PRE, ord("s"), ord("z"), 0x11E3]))


def brief(value, limit=240):
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class EmuFailure(RuntimeError):
    """The emulator could not complete a case: never a mutation catch."""


def observe(rig, spec):
    m = rig.machine
    return {"set": m.read(spec["setp"], len(spec["set"]) + 1),
            "text": m.read(spec["text"], 2 * (len(spec["units"]) + 1)),
            "cookies": list(rig.cookies)}


def check(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)
    for number, spec in enumerate(cases):
        try:
            live = rig.setup(spec)
            m = rig.machine
            eax = m.call(FUNC, ecx=live["setp"], regs={"edi": live["text"]}, limit=CALL_LIMIT)
            if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise RuntimeError("did not return")
            esp = m.mu.reg_read(UC_X86_REG_ESP)
            if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
                raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
            got = observe(rig, live)
        except RuntimeError as err:
            raise EmuFailure(f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}") from None
        want = model(spec["set"], spec["units"], mutation, pre=spec["pre"])
        if eax != want:
            return (f"case {number} FUN_{FUNC:08x} spec={spec!r} EAX: "
                    f"got={eax:#x} want={want:#x}")
        if got["set"] != bytes(spec["set"]) + b"\x00":
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: the set block moved"
        if got["text"] != pack(spec["units"]):
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: the text block moved"
    return None


MUTATIONS = ("widen_cap_off_by_one", "widen_cut_dropped", "set_length_off_by_one",
             "empty_set_answers_one", "compare_first_unit", "compare_byte_not_word",
             "match_test_inverted", "empty_text_reads_unit_zero")

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    try:
        difference = check(rig, args.seed, args.count)
    except EmuFailure as err:
        raise SystemExit(f"FAIL {err}") from None
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} last_char_in_set")
    if args.mutation_check:
        fixed = len(fixed_cases())
        for mutation in MUTATIONS:
            try:
                caught = check(rig, args.seed, fixed, mutation)
            except EmuFailure as err:
                raise SystemExit(f"FAIL mutation {mutation}: {err}") from None
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()