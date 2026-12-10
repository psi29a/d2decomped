# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045fb80 on game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python cursor_span_pair_hit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045fb80

`FUN_0045fb80` (`0x45fb80..0x45fbc0`, 64 bytes, 30 instructions, read
2026-12-08) asks whether the cursor sits inside two spans that come from its
arguments (`DumpBytes 0x45fb80 0x45fbc0`, 2026-12-08):

    PUSH EBP                       ; 55
    MOV EBP,ESP                    ; 8b ec
    PUSH ESI                       ; 56
    PUSH EDI                       ; 57
    MOV EDI,EAX                    ; 8b f8         EDI takes a, the word in EAX
    CALL 0x00468730                ; e8 a4 8b 00 00  the cursor x, a plain RET
    MOV ESI,EAX                    ; 8b f0         ESI takes x
    CALL 0x00468740                ; e8 ad 8b 00 00  the cursor y, a plain RET
    CMP ESI,EDI                    ; 3b f7         x against a
    JL  0x0045fbb8                 ; 7c 21
    MOV ECX,[EBP+0x8]              ; 8b 4d 08      the first stack word, b
    ADD EDI,ECX                    ; 03 f9         a + b
    CMP ESI,EDI                    ; 3b f7         x against a + b
    JG  0x0045fbb8                 ; 7f 18
    MOV EDX,EBX                    ; 8b d3         EDX takes base, the word in EBX
    SUB EDX,[EBP+0xc]              ; 2b 55 0c      minus the second stack word, c
    CMP EAX,EDX                    ; 3b c2         y against base - c
    JL  0x0045fbb8                 ; 7c 0f
    CMP EAX,EBX                    ; 3b c3         y against base
    JG  0x0045fbb8                 ; 7f 0b
    POP EDI; MOV EAX,0x1; POP ESI; POP EBP; RET 0x8       the hit arm
    POP EDI; XOR EAX,EAX; POP ESI; POP EBP; RET 0x8       the miss arm

The four inputs: `a` in `EAX`, `base` in `EBX`, `b` at the entry ESP + 4 (read
as `[ebp+8]`) and `c` at the entry ESP + 8 (`[ebp+0xc]`). Both stack words are
cleaned by the callee (`ret 8`), so the call leaves the entry ESP + 12. The two
getters are 5-byte helpers with no names.tsv row and are cited by address:
`0x468730` loads `[0x7a6ab0]` and `0x468740` loads `[0x7a6aac]`, both on a plain
`RET`, so their hooks take no stack word. `EAX` is `a` when the first is entered
and `x` when the second is.

The four tests are signed (`CMP` with `JL` and `JG`) and both bounds are
reached: the x span is `a` to `a + b` and the y span is `base - c` to `base`,
where `a + b` and `base - c` are the dwords the `ADD` and the `SUB` leave, so
either one wraps through the signed range; a span is empty when its signed
lower bound is above its signed upper bound, and only then is it a miss. The hit
arm gives 1 back in `EAX` and the miss arm 0; `EBX` is only read, and `EBP`,
`ESI` and `EDI` come back from the three `POP`s as they went in.

`XrefsTo` (2026-12-08) lists no reference to it, and the same 30 instructions
run at `FUN_0044d320` (net-join.md's mouse-in-box test).

The observables of one case: the two hook events in order (which getter, the
ESP it is entered at against the entry ESP, the return address it reads from the
stack, `EAX` where it is entered), `EAX`, `EBX`, `ESI`, `EDI`, `EBP`, the ESP
the `ret 8` leaves, `EIP == emu.RET_MAGIC`, the 28 bytes from the entry ESP - 16
(the second call's return site, the three saved registers, `RET_MAGIC`, then the
two argument words the callee pops), a 32-byte band under that frame and a
0x40-byte heap buffer, both of which nothing may write. The two getters answer
one distinct word of the case each and the model expects the word of the right
call.

The fixed cases put `x` and `y` strictly inside both spans, one below and one
above each of the four bounds with the bound itself reached on three of them,
the two sums where they wrap the signed range, one case per answer of the wrong
call and one per swapped stack word. The random cases take their four words from
the ends of the dword now and then, place both answers inside their spans four
times in five, and keep the three saved registers non-zero.

`--mutation-check` runs the function and plants one defect at a time in the
model: the four tests (`x_lower_test_inverted`, `x_upper_test_inverted`,
`y_lower_test_inverted`, `y_upper_test_inverted`), the two bounds
(`x_upper_is_b`, `y_lower_is_c`, `x_sum_unwrapped`, `y_diff_unwrapped`,
`stack_words_swapped`), the calls (`wrong_callee_answer`, `second_call_missing`,
`y_site_is_sibling`, `y_call_eax_is_entry_a`), the answer and the registers
(`return_is_always_one`, `return_is_always_zero`, `esp_off_by_four`,
`esi_not_kept`, `edi_not_kept`, `ebp_not_restored`, `ebx_clobbered`), the frame
(`saved_frame_not_written`, `argument_slot_written`) and the two sentinels
(`heap_written`, `below_band_written`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45FB80
NAME = "cursor_span_pair_hit"
STOCK = bytes.fromhex(
    "558bec56578bf8e8a48b00008bf0e8ad8b00003bf77c218b4d0803f93bf77f18"
    "8bd32b550c3bc27c0f3bc37f0b5fb8010000005e5dc208005f33c05e5dc20800")
CURSOR_X = 0x468730          # the cursor x, a plain RET
CURSOR_Y = 0x468740          # the cursor y, a plain RET
SITE_X = FUNC + 0x0C         # 0x45fb8c, where the first CALL returns to
SITE_Y = FUNC + 0x13         # 0x45fb93, where the second CALL returns to
M32 = 0xFFFFFFFF
FRAME = 28                   # the entry ESP - 0x10 .. the entry ESP + 0x0c
BELOW = 0x20                 # the band under the frame, nothing may write
HEAP = 0x40
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.call starts
ENTRY_ESP = SP_INIT - 12      # emu.call pushes RET_MAGIC and the two words
ESP_AFTER_RET = ENTRY_ESP + 12                   # the RET 0x8 over both words
FRAME_LOW = ENTRY_ESP - 16   # the second CALL's return site is the first word
BAND_LOW = FRAME_LOW - BELOW
OFF_SITE, OFF_EDI, OFF_ESI, OFF_EBP = 0, 4, 8, 12
OFF_RET, OFF_B, OFF_C = 16, 20, 24
SAVED = (OFF_EDI, OFF_ESI, OFF_EBP)
ENDS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def signed(value):
    """A dword read as a signed word, which the JL and the JG do."""
    return value - 0x100000000 if value >= 0x80000000 else value


def span_hit(x, y, a, b, base, c, mutation=None):
    """The four signed tests of the disassembly, on the two words the getters
    gave and the two bounds the ADD and the SUB leave."""
    if mutation == "wrong_callee_answer":
        x, y = y, x                                     # bug: the wrong call's word
    high, low = (a + b) & M32, (base - c) & M32
    if mutation == "x_upper_is_b":
        high = b                                         # bug: the ADD dropped
    elif mutation == "stack_words_swapped":
        high, low = (a + c) & M32, (base - b) & M32      # bug: b and c swapped
    if mutation == "y_lower_is_c":
        low = c                                          # bug: the SUB dropped
    tests = [signed(x) >= signed(a), signed(x) <= signed(high),
             signed(y) >= signed(low), signed(y) <= signed(base)]
    if mutation == "x_sum_unwrapped":
        tests[1] = signed(x) <= signed(a) + signed(b)    # bug: no 32-bit wrap
    elif mutation == "y_diff_unwrapped":
        tests[2] = signed(y) >= signed(base) - signed(c)
    inverted = {"x_lower_test_inverted": 0, "x_upper_test_inverted": 1,
                "y_lower_test_inverted": 2, "y_upper_test_inverted": 3}
    if mutation in inverted:
        index = inverted[mutation]
        tests[index] = not tests[index]                  # bug: the branch flipped
    return all(tests)


def fixed_cases():
    """(a, b, base, c, x, y, esi, edi, ebp, answers, seed): both sides of each of
    the four bounds with three of them reached on the bound, the two sums where
    they wrap the signed range, and one case per answer of the wrong call and per
    swapped stack word. The three saved registers stay non-zero and out of the
    way of the words the function computes, so a dropped POP shows."""
    rows = (
        (0x1000, 0x0800, 0x2000, 0x0400, 0x1400, 0x1E00),   # both inside
        (0x1000, 0x0800, 0x2000, 0x0400, 0x0FFF, 0x2000),   # x below, y on top
        (0x0000, 0x7FFFFFFF, 0x1000, 0x2000, 0x7FFFFFFF, 0xFFFFEFFF),
        (0x1000, 0x0800, 0x2000, 0x0400, 0x1200, 0x2001),   # y above the top
        (0x7FFFFFFF, 0x0001, 0x0100, 0x0010, 0x7FFFFFFF, 0x0100),
        (0x1000, 0x0800, 0x7FFFFFFF, 0xFFFFFFFF, 0x1000, 0x80000000),
        (0x1000, 0x0800, 0x4000, 0x0800, 0x1400, 0x3C00),   # each in one span
        (0x1000, 0x0800, 0x9000, 0x0100, 0x1500, 0x8F80),   # b and c differ
        (0x1000, 0x0800, 0x5000, 0x0400, 0x1200, 0x4800),   # y at or above c
        (0x2000, 0x1000, 0x6000, 0x0800, 0x2800, 0x5C00),   # x past b
        (0x1000, 0x0800, 0x2000, 0x0400, 0x1801, 0x1E00),   # x above the bound
        (0x1000, 0x0800, 0x5000, 0x0400, 0x1200, 0x4C00),   # y on its bound
        (0x0100, 0x0100, 0x7FFFFFFF, 0x80000000, 0x0180, 0x0000),
    )
    return [(a, b, base, c, 0x20000000 + 0x1111 * i, 0x60000000 + 0x1111 * i,
             0x70000000 + 0x1111 * i, (x, y), i)
            for i, (a, b, base, c, x, y) in enumerate(rows)]


def random_case(rng):
    """Four times in five the four words are drawn so that both spans reach
    upwards and downwards inside the signed range and hold a word, which puts the
    hit path first; the rest take the ends of the dword, so a wrapped sum and an
    empty span show up too. The three saved registers stay non-zero."""
    if rng.randrange(5):
        a = rng.randint(-0x7FFFFFFF, 0x3FFFFFFF) & M32   # a + b stays in range
        b = rng.randint(0, 0x40000000)
        base = rng.randint(-0x40000000, 0x7FFFFFFF) & M32   # base - c too
        c = rng.randint(0, 0x40000000)
    else:
        a, b, base, c = (rng.choice(ENDS) if rng.getrandbits(3) == 0
                         else rng.getrandbits(32) for _ in range(4))
    high, low = (a + b) & M32, (base - c) & M32

    def word(start, end):
        """A word of the signed span start..end when that span has one, and a
        neighbour of its upper bound otherwise."""
        room = signed(end) - signed(start)
        if room >= 0 and rng.randrange(5):
            return (start + rng.randint(0, room)) & M32
        if rng.getrandbits(2) == 0:
            return rng.choice(ENDS)
        return (end + rng.choice((-1, 1))) & M32

    x = word(a, high)
    y = word(low, base)
    if x == y:
        y = (y + 1) & M32
    return (a, b, base, c, rng.getrandbits(31) + 1, rng.getrandbits(31) + 1,
            rng.getrandbits(31) + 1, (x, y), rng.getrandbits(8))


class Rig:
    """One emulator with the two getters hooked; each case refills the frame, the
    band under it and the heap block, and answers the two getters with the
    case's own two words."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes "
                             "the oracle rebuilds")
        machine.hook(CURSOR_X, self.on_cursor_x, 0)
        machine.hook(CURSOR_Y, self.on_cursor_y, 0)
        self.heap = machine.alloc(HEAP)
        self.events = ()
        self.answers = ()

    def on_cursor_x(self, e):
        """0x468730: records which getter ran, the ESP it is entered at, the
        return address it reads from the stack and EAX where it is entered, then
        answers the case's x word."""
        mu = e.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("x", esp - ENTRY_ESP, e.r32(esp),
                         mu.reg_read(UC_X86_REG_EAX)),)
        return self.answers[0]

    def on_cursor_y(self, e):
        """0x468740: as above, on the case's y word."""
        mu = e.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("y", esp - ENTRY_ESP, e.r32(esp),
                         mu.reg_read(UC_X86_REG_EAX)),)
        return self.answers[1]

    def run(self, case):
        """(a, b, base, c, esi, edi, ebp, answers, seed): plant the three watched
        blocks, call the function with the case's registers and its two stack
        words, and return what it did and left behind."""
        (a, b, base, c, esi_in, edi_in, ebp_in, answers, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answers = answers
        self.events = ()
        machine.mu.mem_write(FRAME_LOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(BAND_LOW, pattern(BELOW, (seed + 1) & 0x7F))
        machine.mu.mem_write(self.heap, pattern(HEAP, (seed + 2) & 0x7F))
        machine.call(FUNC, b, c, regs={"eax": a, "ebx": base, "esi": esi_in,
                                       "edi": edi_in, "ebp": ebp_in},
                     limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(FRAME_LOW, FRAME)),
            "band": bytes(machine.read(BAND_LOW, BELOW)),
            "heap": bytes(machine.read(self.heap, HEAP)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def frame_image(case, mutation=None):
    """The frame as the call should leave it, built from the case inputs before
    the run: the pattern with the second call's return site, the three saved
    registers, RET_MAGIC and the two argument words."""
    (_, b, _, c, esi_in, edi_in, ebp_in, _, seed) = case
    data = bytearray(pattern(FRAME, seed & 0x7F))
    writes = ((OFF_SITE, SITE_Y), (OFF_EDI, edi_in), (OFF_ESI, esi_in),
              (OFF_EBP, ebp_in), (OFF_RET, emu.RET_MAGIC), (OFF_B, b), (OFF_C, c))
    if mutation == "saved_frame_not_written":
        writes = tuple(w for w in writes if w[0] not in SAVED)
    elif mutation == "argument_slot_written":
        writes = tuple((OFF_B, 0) if w[0] == OFF_B else w for w in writes)
    for offset, value in writes:
        data[offset:offset + 4] = value.to_bytes(4, "little")
    return bytes(data)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the two answers are inputs of the model, never words read back from
    the hooks."""
    (a, b, base, c, esi_in, edi_in, ebp_in, answers, seed) = case
    x, y = answers
    hit = span_hit(x, y, a, b, base, c, mutation)
    events = [("x", -16, SITE_X, a)]
    if mutation != "second_call_missing":
        site = SITE_X if mutation == "y_site_is_sibling" else SITE_Y
        entered = a if mutation == "y_call_eax_is_entry_a" else x
        events.append(("y", -16, site, entered))
    eax = (1 if hit else 0)
    if mutation == "return_is_always_one":
        eax = 1
    elif mutation == "return_is_always_zero":
        eax = 0
    ebx = 0 if mutation == "ebx_clobbered" else base
    esi = x if mutation == "esi_not_kept" else esi_in
    edi = (a + b) & M32 if mutation == "edi_not_kept" else edi_in
    ebp = ENTRY_ESP - 4 if mutation == "ebp_not_restored" else ebp_in
    band = bytearray(pattern(BELOW, (seed + 1) & 0x7F))
    if mutation == "below_band_written":
        band[8] = 0x00                                    # bug: the band written
    heap = bytearray(pattern(HEAP, (seed + 2) & 0x7F))
    if mutation == "heap_written":
        heap[16] = 0x00                                   # bug: the block written
    return {
        "events": tuple(events),
        "frame": frame_image(case, mutation),
        "band": bytes(band),
        "heap": bytes(heap),
        "eax": eax,
        "ebx": ebx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "frame", "band", "heap", "eax", "ebx", "esi", "edi",
               "ebp", "esp")

MUTATIONS = ("x_lower_test_inverted", "x_upper_test_inverted",
             "y_lower_test_inverted", "y_upper_test_inverted", "x_upper_is_b",
             "y_lower_is_c", "wrong_callee_answer", "x_sum_unwrapped",
             "y_diff_unwrapped", "stack_words_swapped", "second_call_missing",
             "y_site_is_sibling", "y_call_eax_is_entry_a", "return_is_always_one",
             "return_is_always_zero", "esp_off_by_four", "esi_not_kept",
             "edi_not_kept", "ebp_not_restored", "ebx_clobbered",
             "saved_frame_not_written", "argument_slot_written", "heap_written",
             "below_band_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "band", "heap"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"{key}[{i}]: got=0x{got[i]:02x} want=0x{want[i]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"{key} length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"events count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {NAME} inputs={case!r} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} {NAME} did not return: "
                    f"eip={got['eip']:08x}")
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} {NAME} left "
                    f"esp={got['esp']:08x} want={ESP_AFTER_RET:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()