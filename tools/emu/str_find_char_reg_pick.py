# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043cc00 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python str_find_char_reg_pick.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043cc00

`FUN_0043cc00` (`0x43cc00..0x43cc1c`, 29 bytes, 11 instructions) takes one stack
argument - the selector `P` at `[EBP + 0x8]` - and passes the incoming `ECX` and
`EDX` to one of two scanners (`0x43cc00..0x43cc1c`):

    PUSH EBP ; MOV EBP,ESP
    CMP dword ptr [EBP + 0x8],0x0      ; the selector, read before the pushes
    PUSH EDX ; PUSH ECX                ; the scanner's two arguments
    JZ 0x43cc14
    CALL 0x004134d0 ; POP EBP ; RET 0x4
    0x43cc14: CALL 0x00413490 ; POP EBP ; RET 0x4

`0x413490` is `str_find_char` and `0x4134d0` is its last-match twin (str-helpers.md
and names.tsv); each takes the stack pair its caller pushed - `ECX`'s value first,
then `EDX`'s - and pops those two words (`RET 0x8`), so both hooks are entered
with 2 stack words. The `JZ` runs on the selector dword: 0 takes
`str_find_char`, any other value the last-match twin. The function itself
stores nothing but its own frame, and `RET 0x4` pops the selector word.

Both scanners are hooked; each answers a fresh per-case value that the model
propagates to `EAX`. The observables of a case are the hook event (which
scanner, the two words it is entered with, the ESP it saw and the return address
of its call site), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EBP`, `ESP`,
`EIP == emu.RET_MAGIC`, a watched heap block with a guard on each side and a
second block that nothing may touch, and the 0x60-byte stack region (0x40 bytes
below the incoming `ESP`, and 0x20 bytes above it of which the caller's selector
word is the first) holding the saved `EBP`, the pushed `EDX` and `ECX`, the
return address the `CALL` left, the `RET_MAGIC` `emu.call` put there and the
selector word. The fixed cases put the
selector at 0, 1, 0x100, 0xffffff00, 0x7fffffff, 0x80000000 and -1 against four
register pairs; `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43CC00
SCAN_FIRST = 0x413490          # str_find_char: RET 0x8 at 0x4134a8 and 0x4134c5
SCAN_LAST = 0x4134D0           # its last-match twin: RET 0x8 at 0x4134e8/0x41350b
SCAN_STACK = 2                 # the two words both scanners pop
SITE_FIRST, SITE_LAST = 0x43CC19, 0x43CC10     # past their CALL
SLOTS = 8                              # dwords of the watched block
BLOCK = 4 * SLOTS
GUARD = 0x40                           # bytes on each side that nothing may touch
BELOW = 0x40                           # bytes of stack region watched under ESP
FRAME = 0x60                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8            # emu.call pushes RET_MAGIC and the selector
ESP_AFTER_RET = ENTRY_ESP + 8      # RET 0x4 pops the return word and the selector
OFF_RET, OFF_ARG = BELOW, BELOW + 4           # RET_MAGIC, the selector word
OFF_EBP, OFF_EDX = BELOW - 4, BELOW - 8       # PUSH EBP, PUSH EDX
OFF_ECX, OFF_CALL = BELOW - 12, BELOW - 16    # PUSH ECX, the return address
HOOK_ESP = ENTRY_ESP - 16          # where the scanner hooks are entered
SENTINEL = 0x5A5A5A5A
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the two watched blocks, the selector and
    the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.other = self.machine.alloc(BLOCK + 2 * GUARD)
        self.machine.hook(SCAN_FIRST, self.scanner("first"), SCAN_STACK)
        self.machine.hook(SCAN_LAST, self.scanner("last"), SCAN_STACK)
        self.events = None
        self.answer = None

    def scanner(self, name):
        def handler(machine):
            mu = machine.mu
            self.events.append((name, machine.arg(0), machine.arg(1),
                                mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP,
                                machine.r32(mu.reg_read(UC_X86_REG_ESP))))
            return self.answer
        return handler

    def run(self, case):
        """(selector, ecx, edx, answer, ebp, seed): set the sentinels and the
        selector, call FUN_0043cc00 and return what it did and left behind."""
        (selector, ecx_in, edx_in, answer, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = [], answer
        for block in (self.block, self.other):
            machine.mu.mem_write(block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(FUNC, selector, ecx=ecx_in, edx=edx_in,
                     regs={"ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "image": bytes(machine.read(self.block, BLOCK + 2 * GUARD)),
            "other": bytes(machine.read(self.other, BLOCK + 2 * GUARD)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def frame_image(writes, seed):
    """The stack region as the case should leave it: the pre-call pattern with
    the selector word emu.call put at ENTRY_ESP and each write."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    for offset in sorted(writes):
        data[offset:offset + 4] = struct.pack('<I', writes[offset] & MASK)
    return bytes(data)


def block_image(seed):
    """The watched block with its guards, as the call should leave it."""
    return pattern(BLOCK + 2 * GUARD, seed & 0x7F)


def poke(image, offset):
    """The image with one zero byte written where the mutant claims a write."""
    data = bytearray(image)
    data[offset] = 0
    return bytes(data)


SELECTORS = (0, 1, 0x100, 0xFFFFFF00, 0x7FFFFFFF, 0x80000000, MASK)
REG_PAIRS = ((0, 0), (1, MASK), (MASK, 0), (0x80000000, 0x7FFFFFFF))


def fixed_cases():
    """(selector, ecx, edx, answer, ebp, seed): each selector against each of
    the four incoming register pairs, so the two words the scanners receive and
    the scanner the zero test picks are both pinned down."""
    return [(selector, ecx, edx, 0x10000 + index * 8 + step, 0x7FFE0000 + step,
             index * 8 + step)
            for index, selector in enumerate(SELECTORS)
            for step, (ecx, edx) in enumerate(REG_PAIRS)]


def random_case(rng):
    """A zero selector once in four times, register pairs whose two words
    differ most of the time, and a random answer."""
    selector = rng.choice([0, 1, 0x100, MASK, 0x7FFFFFFF, 0x80000000]
                          if rng.randrange(4) == 0 else [rng.getrandbits(32)])
    ecx = (rng.getrandbits(16) << 16 | rng.getrandbits(16)
           if rng.randrange(4) else rng.getrandbits(32))
    return (selector, ecx,
            ecx if rng.randrange(5) == 0 else rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice([0, MASK, 0x7FFE1234, rng.getrandbits(32)]),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_0043cc00 should do, from the disassembly and the case only."""
    (selector, ecx_in, edx_in, answer, ebp_in, seed) = case
    zero = selector == 0
    if mutation == "selector_zero_byte":
        zero = (selector & 0xFF) == 0
    elif mutation == "selector_always_last":
        zero = False
    elif mutation == "selector_always_first":
        zero = True
    name, site = ("first", SITE_FIRST) if zero else ("last", SITE_LAST)
    if mutation == "scanner_swapped":
        name, site = ("last", SITE_LAST) if zero else ("first", SITE_FIRST)
    elif mutation == "call_site_swapped":
        site = SITE_LAST if zero else SITE_FIRST
    first, second = ecx_in, edx_in
    if mutation == "words_swapped":
        first, second = edx_in, ecx_in
    elif mutation == "first_word_is_selector":
        first = selector
    elif mutation == "first_word_dropped":
        first = 0
    elif mutation == "second_word_dropped":
        second = 0
    elif mutation == "second_word_is_selector":
        second = selector
    elif mutation == "second_word_plus_one":
        second = (edx_in + 1) & MASK
    events = [(name, first, second, HOOK_ESP - ENTRY_ESP, site)]
    writes = {OFF_RET: emu.RET_MAGIC, OFF_ARG: selector, OFF_EBP: ebp_in,
              OFF_EDX: edx_in, OFF_ECX: ecx_in, OFF_CALL: site}
    if mutation == "ebp_save_dropped":
        del writes[OFF_EBP]
    elif mutation == "edx_push_dropped":
        del writes[OFF_EDX]
    elif mutation == "ecx_push_dropped":
        del writes[OFF_ECX]
    elif mutation == "call_word_dropped":
        del writes[OFF_CALL]
    elif mutation == "call_word_is_sibling_site":
        writes[OFF_CALL] = SITE_FIRST if site == SITE_LAST else SITE_LAST
    elif mutation == "selector_word_dropped":
        del writes[OFF_ARG]
    image = block_image(seed)
    other = block_image(seed)
    if mutation == "heap_guard_written":
        image = poke(image, GUARD // 2)
    elif mutation == "heap_block_written":
        image = poke(image, GUARD + 4)
    elif mutation == "other_block_written":
        other = poke(other, GUARD + 8)
    frame = frame_image(writes, seed)
    if mutation == "frame_word_written":
        frame = poke(frame, BELOW - 24)
    eax = answer
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_selector":
        eax = selector
    elif mutation == "eax_is_ecx":
        eax = ecx_in
    ecx = 0 if mutation == "ecx_dropped" else ecx_in
    edx = 0 if mutation == "edx_dropped" else edx_in
    return {"events": events, "image": image, "other": other, "frame": frame,
            "eax": eax, "ebx": 0, "ecx": ecx, "edx": edx,
            "esi": 0x1234 if mutation == "esi_set" else 0,
            "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
            "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four"
            else (ESP_AFTER_RET - 4 * SCAN_STACK if mutation == "esp_off_by_stack"
                  else ESP_AFTER_RET),
            "eip": emu.RET_MAGIC}


MUTATIONS = ("selector_zero_byte", "selector_always_last",
             "selector_always_first", "scanner_swapped", "call_site_swapped",
             "words_swapped", "first_word_is_selector", "first_word_dropped",
             "second_word_dropped", "second_word_is_selector",
             "second_word_plus_one", "ebp_save_dropped", "edx_push_dropped",
             "ecx_push_dropped", "call_word_dropped",
             "call_word_is_sibling_site", "selector_word_dropped",
             "heap_guard_written", "heap_block_written", "other_block_written",
             "frame_word_written", "eax_is_zero", "eax_is_selector",
             "eax_is_ecx", "ecx_dropped", "edx_dropped", "esi_set",
             "ebp_not_restored", "esp_off_by_four", "esp_off_by_stack")

OBSERVABLES = ("events", "eax", "ebx", "ecx", "edx", "esi", "ebp", "esp",
               "image", "other", "frame")


def describe(key, got, want):
    if key in ("image", "other", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} str_find_char_reg_pick")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
