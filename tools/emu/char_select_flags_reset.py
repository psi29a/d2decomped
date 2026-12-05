# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043a730 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python char_select_flags_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043a730

`FUN_0043a730` (`0x43a730..0x43a7de`, 174 bytes, 37 instructions) has no frame
of its own, reads globals only and ends in a tail `JMP`:

    CMP dword ptr [0x00779dc4],0x0 ; JLE 0x43a74d
    MOV EAX,[0x0070cc00] ; CMP EAX,[0x0070cc04] ; JLE 0x43a74d
    MOV EDX,0x1 ; JMP 0x43a74f
    0x43a74d: XOR EDX,EDX
    0x43a74f: MOV ECX,[0x007799f4] ; CALL 0x004f96f0          ; the first flag
    0x43a75a: MOV ECX,[0x00779c68] ; XOR EDX,EDX
              CMP dword ptr [0x00779dc4],EDX ; SETG DL ; CALL 0x004f96f0
    0x43a770/0x43a780/0x43a790: MOV ECX,[0x007799f8] / [0x00779a1c] /
              [0x00779b64] ; MOV EDX,0x1 ; CALL 0x004f96f0
    0x43a7a0: CALL 0x00408f20 ; TEST EAX,EAX ; JZ 0x43a7cf
    0x43a7a9: MOV ECX,[0x00779c80] ; MOV EDX,0x1 ; CALL 0x004f96f0
    0x43a7b9: MOV ECX,[0x00779d90] ; XOR EDX,EDX
              CMP dword ptr [0x00779db8],EDX ; SETZ DL ; CALL 0x004f96f0
    0x43a7cf: MOV dword ptr [0x0070cc00],0x0 ; JMP 0x00439210

The first flag is 1 when the signed character count `DAT_00779dc4` is above 0
and the signed selected index `0x70cc00` is above the signed dword `0x70cc04`
(char-select.md:11 and :15 give those two names); the second flag is the
signed `SETG` of the count against 0. `0x4f96f0` (no names.tsv row) is the
record flag setter: fastcall, the record in `ECX` and the flag in `EDX`, a
plain `RET`, so its hook takes 0 stack words. `0x408f20` (no names.tsv row,
the expansion test other rows describe) takes no stack word and answers in
`EAX`; with 0 the two last setters are skipped. `0x439210` (no names.tsv row)
is the tail target, a plain `RET`, hooked with 0 stack words: its answer is
what `EAX` holds when control comes back, and `ESP` is what the tail left.

The three callees are hooked. Each flag setter answers a fresh per-case value
the model drops (no instruction reads `EAX` after those calls), `0x408f20`
answers a fresh value the two `TEST`/`JZ` arms read, and the tail answers a
fresh value that becomes the return. The observables of a case are the ordered
hook events (which callee, the `ECX`/`EDX` it is entered with and the return
address of its call site), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EBP`, `ESP`,
`EIP == emu.RET_MAGIC`, the nine dwords around the count, the selected index
and `DAT_00779db8` (only `0x70cc00` is stored, with 0), the seven record
globals, a watched heap block with a guard on each side and the 0x50-byte
stack region (0x40 bytes below the incoming `ESP`, so 0x10 bytes above it are
a guard). The fixed cases cross the six count values with four
(selected, `0x70cc04`) pairs on both sides of the signed test and both
answers of `0x408f20`, cycling `DAT_00779db8` between 0 and 1; `--mutation-check`
plants one defect at a time in the model.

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
FUNC = 0x43A730
SET_FLAG = 0x4F96F0            # fastcall (ECX record, EDX flag), RET, pops 0
PROBE = 0x408F20               # no stack word, RET, the answer in EAX
TAIL = 0x439210                # the JMP target, RET, pops 0
COUNT, SELECTED, LINES = 0x779DC4, 0x70CC00, 0x70CC04
DB8 = 0x779DB8
RECS = (0x7799F4, 0x779C68, 0x7799F8, 0x779A1C, 0x779B64, 0x779C80, 0x779D90)
SITE_FIRST, SITE_COUNT = 0x43A75A, 0x43A770     # the call sites, past their CALL
SITE_THIRD, SITE_FOURTH, SITE_FIFTH = 0x43A780, 0x43A790, 0x43A7A0
SITE_PROBE, SITE_SIXTH = 0x43A7A5, 0x43A7B9
SITE_SEVENTH = 0x43A7CF                 # the past-the-CALL of 0x43a7ca
SLOTS = 8                              # dwords of the watched block
BLOCK = 4 * SLOTS
GUARD = 0x40                           # bytes on each side that nothing may touch
BELOW = 0x40                           # bytes of stack region watched under ESP
FRAME = 0x50                           # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ESP_AFTER_RET = SP_INIT                # the function pushes and pops nothing
SENTINEL = 0x5A5A5A5A
MASK = 0xFFFFFFFF
WATCH = (COUNT - 4, COUNT, SELECTED - 4, SELECTED, LINES, LINES + 4,
         DB8 - 4, DB8, DB8 + 4)          # the nine dwords watched around them


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def signed(value):
    """The dword as the signed CMP/SETG see it."""
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """One emulator; each case refills the watched block, the globals and the
    stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.machine.hook(SET_FLAG, self.on_set_flag, 0)
        self.machine.hook(PROBE, self.on_probe, 0)
        self.machine.hook(TAIL, self.on_tail, 0)
        self.calls = None
        self.answers = None

    def site(self):
        """The return address the call site pushed: the hook runs on the stub."""
        return self.machine.r32(self.machine.mu.reg_read(UC_X86_REG_ESP))

    def on_set_flag(self, e):
        mu = self.machine.mu
        self.calls.append(("set", mu.reg_read(UC_X86_REG_ECX),
                           mu.reg_read(UC_X86_REG_EDX), self.site()))
        return self.answers[0]

    def on_probe(self, e):
        self.calls.append(("probe", self.site()))
        return self.answers[1]

    def on_tail(self, e):
        self.calls.append(("tail", self.site()))
        return self.answers[2]

    def run(self, case):
        """(count, selected, lines, db8, records, probe answer, tail answer,
        ebp, seed): set the globals and the sentinels, call FUN_0043a730 and
        return what it did and left behind."""
        (count, selected, lines, db8, records, probe_answer, tail_answer,
         ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answers, self.calls = (0x11, probe_answer, tail_answer), []
        machine.mu.mem_write(self.block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        machine.mu.mem_write(SP_INIT - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        for address, value in ((COUNT, count), (SELECTED, selected),
                               (LINES, lines), (DB8, db8)):
            machine.w32(address, value)
        for address, value in zip(RECS, records, strict=True):
            machine.w32(address, value)
        for address in (COUNT - 4, SELECTED - 4, DB8 - 4, LINES + 4, DB8 + 4):
            machine.w32(address, SENTINEL)
        machine.call(FUNC, regs={"ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "calls": list(self.calls),
            "image": bytes(machine.read(self.block, BLOCK + 2 * GUARD)),
            "frame": bytes(machine.read(SP_INIT - BELOW, FRAME)),
            "globals": tuple(machine.r32(a) for a in WATCH + RECS),   # read back, not the inputs
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def frame_image(seed, last_site):
    """The stack region as the call should leave it: the pre-call pattern with
    the return address emu.call put at SP_INIT - 4 and the return address of
    the last CALL, which each hooked callee pops back."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    data[BELOW - 4:BELOW] = struct.pack('<I', emu.RET_MAGIC)
    data[BELOW - 8:BELOW - 4] = struct.pack('<I', last_site)
    return bytes(data)


def block_image(seed):
    """The watched block with its guards, as the call should leave it."""
    return pattern(BLOCK + 2 * GUARD, seed & 0x7F)


def poke(image, offset):
    """The image with one zero byte written where the mutant claims a write."""
    data = bytearray(image)
    data[offset] = 0
    return bytes(data)


COUNTS = (0, 1, 2, MASK, 0x7FFFFFFF, 0x80000000)
PAIRS = ((0, 0), (1, 0), (0, 1), (0x80000000, 0x7FFFFFFF))


def fixed_cases():
    """(count, selected, lines, db8, records, probe answer, tail answer, ebp,
    seed): each count against each of the four (selected, lines) pairs on both
    sides of the signed test, with both answers of 0x408f20 and DAT_00779db8
    cycling between 0 and 1."""
    return [(count, selected, lines, (index + step + probe) & 1,
             tuple(0x00600000 + 0x40 * (slot + 8 * index) for slot in range(7)),
             probe, 0x30000 + index * 8 + probe, 0x7FFE0000 + index, index)
            for index, count in enumerate(COUNTS)
            for step, (selected, lines) in enumerate(PAIRS)
            for probe in (0, 1)]


def random_case(rng):
    """A count above 0 four times out of five, the expansion answer nonzero
    four times out of five, DAT_00779db8 zero half of the time and seven
    distinct record values."""
    count = rng.choice([0, 1, MASK, 0x7FFFFFFF, 0x80000000]
                       if rng.randrange(5) == 0 else [rng.getrandbits(31)])
    selected = rng.choice([0, 1, MASK, 0x7FFFFFFF, 0x80000000]
                          if rng.randrange(4) == 0 else [rng.getrandbits(32)])
    lines = selected if rng.randrange(3) == 0 else rng.getrandbits(32)
    records = rng.sample(range(0x00600000, 0x00700000), 7)
    return (count, selected, lines, rng.randrange(2), records,
            0 if rng.randrange(5) == 0 else rng.getrandbits(31),
            rng.getrandbits(32), rng.choice([0, MASK, 0x7FFE1234,
                                             rng.getrandbits(32)]),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_0043a730 should do, from the disassembly and the case only."""
    (count, selected, lines, db8, records, probe_answer, tail_answer,
     ebp_in, seed) = case
    first, second, third, fourth, fifth, sixth, seventh = records
    flag_first = int(signed(count) > 0 and signed(selected) > signed(lines))
    flag_second = int(signed(count) > 0)
    if mutation == "first_never_set":
        flag_first = 0
    elif mutation == "first_count_test_dropped":
        flag_first = int(signed(selected) > signed(lines))
    elif mutation == "first_sel_test_dropped":
        flag_first = int(signed(count) > 0)
    elif mutation == "first_sel_inverted":
        flag_first = int(signed(count) > 0 and signed(selected) < signed(lines))
    elif mutation == "first_sel_equal":
        flag_first = int(signed(count) > 0 and signed(selected) >= signed(lines))
    elif mutation == "first_count_ge_zero":
        flag_first = int(signed(count) >= 0 and signed(selected) > signed(lines))
    elif mutation == "first_sel_unsigned":
        flag_first = int(count > 0 and (selected & MASK) > (lines & MASK))
    elif mutation == "second_is_zero":
        flag_second = 0
    elif mutation == "second_always_one":
        flag_second = 1
    if mutation == "second_record_is_third":
        second = third
    elif mutation == "third_record_is_second":
        third = second
    elif mutation == "fourth_record_is_third":
        fourth = third
    elif mutation == "fifth_record_is_fourth":
        fifth = fourth
    elif mutation == "sixth_record_is_fifth":
        sixth = fifth
    elif mutation == "seventh_record_is_sixth":
        seventh = sixth
    flag_third = 0 if mutation == "third_flag_zero" else 1
    flag_fourth = 0 if mutation == "fourth_flag_zero" else 1
    flag_fifth = 0 if mutation == "fifth_flag_zero" else 1
    flag_sixth = 0 if mutation == "sixth_flag_zero" else 1
    flag_seventh = int(db8 == 0)
    if mutation == "seventh_zero_test_inverted":
        flag_seventh = int(db8 != 0)
    elif mutation == "seventh_flag_is_one":
        flag_seventh = 1
    expansion = probe_answer != 0
    if mutation == "probe_test_inverted":
        expansion = probe_answer == 0
    elif mutation == "probe_answer_is_zero":
        expansion = False
    elif mutation == "probe_answer_is_one":
        expansion = True
    calls = []
    if mutation != "first_not_called":
        calls.append(("set", first, flag_first, SITE_FIRST))
    if mutation != "second_not_called":
        calls.append(("set", second, flag_second, SITE_COUNT))
    if mutation == "third_and_fourth_swapped":
        if mutation != "third_not_called":
            calls.append(("set", fourth, flag_fourth, SITE_THIRD))
        calls.append(("set", third, flag_third, SITE_FOURTH))
    else:
        if mutation != "third_not_called":
            calls.append(("set", third, flag_third, SITE_THIRD))
        if mutation != "fourth_not_called":
            calls.append(("set", fourth, flag_fourth, SITE_FOURTH))
    if mutation != "fifth_not_called":
        calls.append(("set", fifth, flag_fifth, SITE_FIFTH))
    if mutation != "probe_not_called":
        calls.append(("probe", SITE_PROBE))
    if expansion or mutation == "sixth_called_without_probe":
        if mutation != "sixth_not_called":
            calls.append(("set", sixth, flag_sixth, SITE_SIXTH))
        if mutation != "seventh_not_called":
            calls.append(("set", seventh, flag_seventh, SITE_SEVENTH))
    if mutation != "tail_not_called":
        # the JMP pushes nothing: the hook sees the caller's return address
        calls.append(("tail", 0 if mutation == "tail_site_is_zero"
                      else emu.RET_MAGIC))
    # the one store: the selected index goes to 0, its neighbours keep their value
    stored, lines_after = 0, lines
    if mutation == "store_not_done":
        stored = selected
    elif mutation == "store_is_minus_one":
        stored = MASK
    elif mutation == "store_is_count":
        stored = count
    elif mutation == "store_is_lines":
        stored = lines
    elif mutation == "store_plus_one":
        stored = 1
    elif mutation == "store_neighbour_clobbered":
        lines_after = 0
    elif mutation == "count_clobbered":
        count = SENTINEL
    globals_after = ((SENTINEL, count, SENTINEL, stored, lines_after, SENTINEL,
                      SENTINEL, db8, SENTINEL)) + tuple(records)
    image = block_image(seed)
    if mutation == "heap_guard_written":
        image = poke(image, GUARD // 2)
    elif mutation == "heap_block_written":
        image = poke(image, GUARD + 4)
    eax = tail_answer
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_probe_answer":
        eax = probe_answer
    elif mutation == "eax_is_first_flag":
        eax = flag_first
    ecx = seventh if expansion else fifth
    if mutation == "ecx_is_zero":
        ecx = 0
    elif mutation == "ecx_is_fifth":
        ecx = fifth
    edx = 1 if not expansion else flag_seventh
    if mutation == "edx_is_zero":
        edx = 0
    elif mutation == "edx_is_flag_first":
        edx = flag_first
    # the last CALL's return address is what the region holds under the incoming ESP
    last_site = next(c[-1] for c in reversed(calls) if c[0] != "tail")
    frame = frame_image(seed, last_site)
    if mutation == "frame_word_written":
        frame = poke(frame, BELOW - 12)
    return {"calls": calls, "image": image, "frame": frame,
            "globals": globals_after, "eax": eax, "ebx": 0, "ecx": ecx,
            "edx": edx, "esi": 0x1234 if mutation == "esi_set" else 0,
            "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
            "esp": SP_INIT - 4 if mutation == "esp_off_by_four" else SP_INIT,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("first_never_set", "first_count_test_dropped",
             "first_sel_test_dropped", "first_sel_inverted", "first_sel_equal",
             "first_count_ge_zero", "first_sel_unsigned", "first_not_called",
             "second_is_zero", "second_always_one", "second_not_called",
             "second_record_is_third", "third_record_is_second",
             "fourth_record_is_third", "fifth_record_is_fourth",
             "sixth_record_is_fifth", "seventh_record_is_sixth",
             "third_flag_zero", "fourth_flag_zero", "fifth_flag_zero",
             "sixth_flag_zero", "third_and_fourth_swapped", "third_not_called",
             "fourth_not_called", "fifth_not_called", "seventh_zero_test_inverted",
             "seventh_flag_is_one", "sixth_not_called", "seventh_not_called",
             "probe_not_called", "probe_test_inverted", "probe_answer_is_zero",
             "probe_answer_is_one", "sixth_called_without_probe",
             "tail_not_called", "tail_site_is_zero", "store_not_done",
             "store_is_minus_one", "store_is_count", "store_is_lines",
             "store_plus_one", "store_neighbour_clobbered", "count_clobbered",
             "heap_guard_written", "heap_block_written", "frame_word_written",
             "eax_is_zero", "eax_is_probe_answer", "eax_is_first_flag",
             "ecx_is_zero", "ecx_is_fifth", "edx_is_zero", "edx_is_flag_first",
             "ebp_not_restored", "esi_set", "esp_off_by_four")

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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} char_select_flags_reset")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
