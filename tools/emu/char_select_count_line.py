# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043a610 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python char_select_count_line.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043a610

`FUN_0043a610` hands the character count to a line call and gives that call's
answer (`0x43a610..0x43a642`, 50 bytes, a plain `RET` over a frame torn down
with `MOV ESP,EBP`):

    PUSH EBP ; MOV EBP,ESP
    PUSH ECX                              ; the incoming ECX, at [EBP - 0x4]
    MOV ECX,0x2b3b ; CALL 0x00524a30      ; fastcall, RET, the answer in EAX
    MOV ECX,[0x00779dc4]                  ; the character count
    PUSH 0x12 ; PUSH 0x2
    LEA EDX,[EBP - 0x4] ; PUSH EDX ; PUSH EAX
    MOV word ptr [EBP - 0x4],0x0          ; the slot's low word cleared
    MOV dword ptr [0x0070cc08],ECX        ; the count stored there
    CALL 0x0043a460                       ; fastcall ECX + four stack words
    MOV ESP,EBP ; POP EBP ; RET

`0x524a30` and `0x43a460` have no names.tsv row, so the doc row cites them by
address. `0x524a30` takes its id in `ECX` and pops nothing. `0x43a460` takes
the count in `ECX` and four stack words - the `0x524a30` answer first, then
the slot's address, then 2, then 0x12 - and pops those four (`RET 0x10`), so
its hook is entered with 4 stack words. char-select.md:171 and :224 call it
the call that adds a line, `0x70cc04` being a count next to `0x70cc08`.

The slot `PUSH ECX` used keeps the incoming `ECX`'s high word: the store
clears its low word only, after the pointer to it was pushed. `EAX` after the
return is `0x43a460`'s answer, which the function itself does not touch.
XrefsTo: no code reference (2026-12-05); no image dword names it (image scan,
2026-12-05).

Both callees are hooked (`machine.hook`, 0 and 4 stack words). Each answers a
fresh per-case value; the `0x524a30` answer becomes the line call's first
stack word and the line call's answer becomes the return. The observables of a
case are the two calls with the registers and stack words each is entered with
plus the return address of its call site, for the line call also the dword at
`0x70cc08` and the dword behind its slot pointer as they stand when it is entered
(the count must be published and the low word cleared before the call), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`,
`EBP`, `ESP`, the count and its neighbour, the dword below, at and above
`0x70cc08` before anything is restored, a watched heap block with a guard on
each side (the function stores nothing there), the 0x50-byte stack region
(0x40 bytes below the incoming `ESP`, so 0x10 bytes above it are a guard) and
`EIP == emu.RET_MAGIC`. The fixed cases put the count at 0, 1, 2 and the three
extremes against each of eight incoming `ECX` values whose high and low words
differ, so the cleared low word shows; `--mutation-check` plants one defect at
a time in the model.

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
FUNC = 0x43A610
ASK = 0x524A30               # fastcall (ECX = the id), RET, pops 0
LINE = 0x43A460              # fastcall (ECX) + four stack words, RET 0x10
ASK_ID = 0x2B3B              # MOV ECX,0x2b3b
COUNT, STORE = 0x779DC4, 0x70CC08     # the character count, where it is stored
WORD_TWO, WORD_LINE = 0x2, 0x12       # PUSH 0x2 and PUSH 0x12
LINE_STACK = 4                        # the words 0x43a460 pops
RET_AFTER_ASK, RET_AFTER_LINE = 0xE, 0x2E
M32 = 0xFFFFFFFF
SLOTS = 8                              # dwords of watched block
BLOCK = 4 * SLOTS
GUARD = 0x40                           # bytes on each side that nothing may touch
BELOW = 0x40                           # bytes of stack region watched under ESP
FRAME = 0x50                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4                # emu.call pushes RET_MAGIC and no argument
ESP_AFTER_RET = SP_INIT                # the RET over the frame leaves
SLOT = SP_INIT - 12                    # EBP - 4, the slot PUSH ECX used
OFF_RET, OFF_EBP = 0x3C, 0x38          # RET_MAGIC, PUSH EBP
OFF_SLOT, OFF_LINE = 0x34, 0x30        # PUSH ECX, then PUSH 0x12
OFF_TWO, OFF_PTR, OFF_ANSWER = 0x2C, 0x28, 0x24   # PUSH 0x2, EDX, EAX
OFF_RET_LINE = 0x20                    # the CALL to 0x43a460's word
BELOW_COUNT, ABOVE_STORE = 0x779DC8, 0x70CC0C     # dwords watched next to them
SENTINEL = 0x5A5A5A5A
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the watched block, the globals and the
    stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.machine.hook(ASK, self.on_ask, 0)
        self.machine.hook(LINE, self.on_line, LINE_STACK)
        self.calls = None
        self.answers = None

    def site(self, e):
        """The return address the call site pushed: the hook runs on the stub."""
        mu = self.machine.mu
        return self.machine.r32(mu.reg_read(UC_X86_REG_ESP))

    def on_ask(self, e):
        mu = self.machine.mu
        self.calls.append(("ask", mu.reg_read(UC_X86_REG_ECX), self.site(e)))
        return self.answers[0]

    def on_line(self, e):
        mu = self.machine.mu
        self.calls.append(("line", mu.reg_read(UC_X86_REG_ECX), e.arg(0),
                           e.arg(1), e.arg(2), e.arg(3), self.site(e),
                           self.machine.r32(STORE),          # published before the call
                           self.machine.r32(e.arg(1))))      # the dword behind the saved-slot pointer
        return self.answers[1]

    def run(self, case):
        """(count, ecx, edx, ask answer, line answer, ebp, seed): set the count
        and the sentinels, call FUN_0043a610 and return what it did and left
        behind."""
        (count, ecx_in, edx_in, ask_answer, line_answer, ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answers, self.calls = (ask_answer, line_answer), []
        machine.mu.mem_write(self.block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        machine.mu.mem_write(SP_INIT - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.w32(COUNT, count)
        machine.w32(BELOW_COUNT, SENTINEL)
        machine.w32(STORE - 4, SENTINEL)
        machine.w32(STORE, SENTINEL)
        machine.w32(ABOVE_STORE, SENTINEL)
        machine.call(FUNC, ecx=ecx_in, edx=edx_in, regs={"ebp": ebp_in},
                     limit=CALL_LIMIT)
        return {
            "calls": list(self.calls),
            "image": bytes(machine.read(self.block, BLOCK + 2 * GUARD)),
            "frame": bytes(machine.read(SP_INIT - BELOW, FRAME)),
            "globals": (machine.r32(COUNT), machine.r32(BELOW_COUNT),
                        machine.r32(STORE - 4), machine.r32(STORE),
                        machine.r32(ABOVE_STORE)),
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
    the return address emu.call put there, then each write."""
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


COUNTS = (0, 1, 2, 0x7FFFFFFF, 0x80000000, M32)
ECXS = (0, 1, 0xFFFF, 0x10000, 0x12345678, 0x7FFFFFFF, 0x80000000, M32)


def fixed_cases():
    """(count, ecx, edx, ask answer, line answer, ebp, seed): each count against
    each incoming ECX, so the high word the slot keeps and the low word the
    store clears are both pinned down."""
    return [(count, ecx, 0x30000000 + index * 8 + step, 0x10000 + index * 8 + step,
             0x20000 + index * 8 + step, 0x7FFE0000 + step, index * 8 + step)
            for index, count in enumerate(COUNTS)
            for step, ecx in enumerate(ECXS)]


def random_case(rng):
    """A count in range four times out of five, an ECX whose two words differ
    most of the time, and both callee answers random."""
    count = rng.choice([0, 1, M32, 0x7FFFFFFF, 0x80000000]
                       if rng.randrange(5) == 0 else [rng.getrandbits(31)])
    ecx = (rng.getrandbits(16) << 16 | rng.getrandbits(16)
           if rng.randrange(4) else rng.getrandbits(32))
    return (count, ecx, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice([0, M32, 0x7FFE1234, rng.getrandbits(32)]),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_0043a610 should do, from the disassembly and the case only."""
    (count, ecx_in, edx_in, ask_answer, line_answer, ebp_in, seed) = case
    ask_id = ASK_ID
    line_ecx = count
    first, second, third, fourth = ask_answer, SLOT, WORD_TWO, WORD_LINE
    if mutation == "ask_id_sibling":
        ask_id = ASK_ID + 1
    elif mutation == "ask_id_is_count":
        ask_id = count
    elif mutation == "line_ecx_dropped":
        line_ecx = 0
    elif mutation == "line_ecx_is_ask_id":
        line_ecx = ASK_ID
    elif mutation == "line_ecx_plus_one":
        line_ecx = (count + 1) & MASK
    elif mutation == "line_first_word_dropped":
        first = 0
    elif mutation == "line_first_word_is_count":
        first = count
    elif mutation == "line_first_word_plus_one":
        first = (ask_answer + 1) & MASK
    elif mutation == "line_ptr_dropped":
        second = 0
    elif mutation == "line_ptr_off_by_one":
        second = (SLOT + 4) & MASK
    elif mutation == "line_ptr_is_ecx":
        second = ecx_in
    elif mutation == "line_words_swapped":
        third, fourth = WORD_LINE, WORD_TWO
    elif mutation == "line_two_word_one":
        third = 1
    elif mutation == "line_two_word_dropped":
        third = 0
    elif mutation == "line_word_minus_one":
        fourth = WORD_LINE - 1
    calls = []
    if mutation != "ask_not_called":
        calls.append(("ask", ask_id, FUNC + RET_AFTER_ASK))
    if mutation != "line_not_called":
        store_seen = SENTINEL if mutation == "line_sees_store_unset" else count
        slot_seen = ecx_in if mutation == "line_sees_slot_uncleared" else ecx_in & 0xFFFF0000
        calls.append(("line", line_ecx, first, second, third, fourth,
                      FUNC + RET_AFTER_LINE, store_seen, slot_seen))
    # the slot keeps the incoming ECX's high word: the store clears its low one
    slot = ecx_in & 0xFFFF0000
    if mutation == "slot_low_word_kept":
        slot = ecx_in
    elif mutation == "slot_high_word_kept":
        slot = ecx_in & 0xFFFF
    elif mutation == "slot_word_offset":
        slot = (ecx_in & 0xFFFF0000) >> 16
    elif mutation == "slot_is_count":
        slot = count
    writes = {OFF_RET: emu.RET_MAGIC, OFF_EBP: ebp_in, OFF_SLOT: slot,
              OFF_LINE: WORD_LINE, OFF_TWO: WORD_TWO, OFF_PTR: SLOT,
              OFF_ANSWER: ask_answer, OFF_RET_LINE: FUNC + RET_AFTER_LINE}
    if mutation == "slot_not_written":
        del writes[OFF_SLOT]
    elif mutation == "line_word_is_one":
        writes[OFF_LINE] = 1
    elif mutation == "two_word_dropped":
        del writes[OFF_TWO]
    elif mutation == "answer_word_dropped":
        writes[OFF_ANSWER] = 0
    elif mutation == "ptr_word_off_by_one":
        writes[OFF_PTR] = (SLOT + 4) & MASK
    elif mutation == "line_ret_dropped":
        del writes[OFF_RET_LINE]
    elif mutation == "ebp_save_dropped":
        del writes[OFF_EBP]
    # the globals: the count is read, 0x70cc08 takes it, its neighbours stay
    globals_after = (count, SENTINEL, SENTINEL, count, SENTINEL)
    if mutation == "store_not_done":
        globals_after = (count, SENTINEL, SENTINEL, SENTINEL, SENTINEL)
    elif mutation == "store_is_zero":
        globals_after = (count, SENTINEL, SENTINEL, 0, SENTINEL)
    elif mutation == "store_plus_one":
        globals_after = (count, SENTINEL, SENTINEL, (count + 1) & MASK, SENTINEL)
    elif mutation == "store_is_ask_id":
        globals_after = (count, SENTINEL, SENTINEL, ASK_ID, SENTINEL)
    elif mutation == "store_address_off_by_one":
        globals_after = (count, SENTINEL, count, SENTINEL, SENTINEL)
    elif mutation == "store_neighbour_clobbered":
        globals_after = (count, SENTINEL, SENTINEL, count, count)
    elif mutation == "count_clobbered":
        globals_after = (SENTINEL, SENTINEL, SENTINEL, count, SENTINEL)
    image = block_image(seed)
    if mutation == "heap_guard_written":
        image = poke(image, GUARD // 2)
    elif mutation == "heap_block_written":
        image = poke(image, GUARD + 4)
    eax = line_answer
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_ask_answer":
        eax = ask_answer
    elif mutation == "eax_is_count":
        eax = count
    ecx = count
    if mutation == "ecx_is_zero":
        ecx = 0
    elif mutation == "ecx_is_ask_id":
        ecx = ASK_ID
    edx = 0 if mutation == "edx_dropped" else SLOT
    esi = count if mutation == "esi_set" else 0
    ebp = 0 if mutation == "ebp_not_restored" else ebp_in
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET - 4
    elif mutation == "esp_off_by_sixteen":
        esp = ESP_AFTER_RET - 4 * LINE_STACK
    return {"calls": calls, "image": image, "frame": frame_image(writes, seed),
            "globals": globals_after, "eax": eax, "ebx": 0, "ecx": ecx,
            "edx": edx, "esi": esi, "ebp": ebp, "esp": esp,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("line_sees_store_unset", "line_sees_slot_uncleared", "ask_id_sibling", "ask_id_is_count", "ask_not_called",
             "line_not_called", "line_ecx_dropped", "line_ecx_is_ask_id",
             "line_ecx_plus_one", "line_first_word_dropped",
             "line_first_word_is_count", "line_first_word_plus_one",
             "line_ptr_dropped", "line_ptr_off_by_one", "line_ptr_is_ecx",
             "line_words_swapped", "line_two_word_one", "line_two_word_dropped",
             "line_word_minus_one", "slot_low_word_kept", "slot_high_word_kept",
             "slot_word_offset", "slot_is_count", "slot_not_written",
             "line_word_is_one", "two_word_dropped", "answer_word_dropped",
             "ptr_word_off_by_one", "line_ret_dropped", "ebp_save_dropped",
             "store_not_done", "store_is_zero", "store_plus_one",
             "store_is_ask_id", "store_address_off_by_one",
             "store_neighbour_clobbered", "count_clobbered", "heap_guard_written",
             "heap_block_written", "eax_is_zero", "eax_is_ask_answer",
             "eax_is_count", "ecx_is_zero", "ecx_is_ask_id", "edx_dropped",
             "esi_set", "ebp_not_restored", "esp_off_by_four",
             "esp_off_by_sixteen")

OBSERVABLES = ("calls", "eax", "ebx", "ecx", "edx", "esi", "ebp", "esp",
               "image", "globals", "frame")


def describe(key, got, want):
    if key in ("image", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key in ("calls", "globals"):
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
    while len(cases) < count:
        cases.append(random_case(rng))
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} char_select_count_line")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
