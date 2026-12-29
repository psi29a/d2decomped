# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's cube_token_number FUN_006685c0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python cube_token_number.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 006685c0

    006685c0  PUSH EDI
    006685c1  MOV EDI,dword ptr [ESI]        ; the text the cursor holds
    006685c3  PUSH EAX                       ; the separators that came in with it
    006685c4  PUSH EDI
    006685c5  CALL 0x00688990                ; how far the text runs before a separator
    006685ca  ADD dword ptr [ESI],EAX        ; the cursor moves that far on
    006685cc  MOV EAX,dword ptr [ESI]
    006685ce  ADD ESP,0x8                    ; its two words are the caller's to pop
    006685d1  CMP byte ptr [EAX],0x0
    006685d4  JZ 0x006685e7                  ; the end of the text: the cursor becomes nothing
    006685d6  MOV byte ptr [EAX],0x0         ; otherwise that character is replaced by a NUL ...
    006685d9  ADD dword ptr [ESI],0x1        ; ... and stepped over
    006685dc  PUSH EDI
    006685dd  CALL 0x00681ebb                ; the old text is freed either way
    006685e2  ADD ESP,0x4
    006685e5  POP EDI
    006685e6  RET
    006685e7  PUSH EDI
    006685e8  MOV dword ptr [ESI],0x0
    006685ee  CALL 0x00681ebb
    006685f3  ADD ESP,0x4
    006685f6  POP EDI
    006685f7  RET

(`Disasm 006685C0..00668600`, 56 bytes, read on 2026-12-21.) No argument of its own: ESI a cell whose
dword is the text still to be read and EAX the separators. It moves that cell on past the run of
characters that are not separators, writes a NUL over whatever sits there unless that is already the
text's end — in which case the cell becomes 0 — frees the old text through `FUN_00681ebb`, and hands
back whatever that call left in EAX: nothing here sets an answer of its own afterwards. EDI is saved
and put back, and its one caller keeps only the low byte (`MOV byte ptr [EDI + 0x7],AL` at 0x668f6f).

The scanner runs for real here. `Disasm 00688990..006889D5` shows it setting a bit per separator
character (`BTS [ESP],EAX`) and then counting the text's leading characters while their bit is clear
(`BT [ESP],EAX` / `JNC`), so its answer is that count; measured on `"12abc"` with `" "` it answers 5,
on `" 7"` 0, on `"5+3"` with `"+"` 1 and on `"abc"` with no separators at all 3. `FUN_00681ebb` is a
`JMP` thunk to the free at 0x681e95, so it is hooked and its argument recorded.

`XrefsTo 006685c0` lists one site, 0x668a90 in `FUN_00668a90` (unnamed-frontier.md:517 names this
`cube_token_number`); that caller scans a quoted string the same way before it hands the text over.
names.tsv:3919 already carries the name and its description, which this oracle checks.

The oracle puts a cursor cell between guard bytes, fills a sentinel block with the case's text and
allocates the separators beside it, then calls with that cell in ESI and the separators in EAX. The
free is hooked; the scanner runs for real. Observables: what was freed, every byte of the text block
before and after the call, the cursor cell, EAX and EBX/ECX/EDX/ESI/EDI/EBP/ESP/EIP. Text stays in
ASCII below 0x80, where the scanner's bit index is the character itself.
The free's answer is a fixed value this oracle plants, so EAX says what that call left rather than a
position. `--mutation-check` plants one defect at a time in the model: `token_length_ignored`,
`token_length_off_by_one`, `separator_not_stepped_over`, `terminator_write_dropped`,
`terminator_written_at_the_token_start`, `end_of_input_keeps_the_cursor`, `end_branch_frees_nothing`,
`free_not_called`, `free_argument_is_the_new_position`, `cursor_zeroed_in_both_branches`,
`answer_left_as_it_came`, `answer_clobbered`, `scan_counts_separators`, `ebx_clobbered`,
`esi_clobbered`, `edi_clobbered`, `edi_not_restored` and `stack_imbalanced`.

d2d has no counterpart of this helper compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6685C0                     # cube_token_number: ESI the cursor cell, EAX the separators
SCANNER = 0x688990                  # runs for real: the count of leading non-separator characters
FREE = 0x681EBB                     # a JMP thunk to the free at 0x681e95; hooked and recorded
FREE_ANSWER = 0xF1EE0005            # what that hook leaves in EAX, which is all this returns
GUARD = 32                          # a band either side of the cursor cell, to catch writes outside
TEXT_SLACK = 32                     # slack after the text inside its block

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
CLOBBERED = 0xC1ABE7                # what a defect claims these registers hold at the end
# The registers a caller leaves behind. Only EDI is saved and put back by this function.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_EDX = 0xBEEFBAAD
INCOMING_ESI = 0x5A5A00
INCOMING_EDI = 0x17EB00D1
INCOMING_EBP = 0x7FFE0000


def mask(value):
    return value & MASK32


class Case:
    """The text the cursor holds and the separators read with it."""

    def __init__(self, text="42 +3", separators=" "):
        self.text = text
        self.separators = separators

    def __repr__(self):
        return f"text={self.text!r} separators={self.separators!r}"


class Rig:
    """One emulator; the free is hooked and the scanner runs for real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.machine.hook(FREE, lambda current: self.on_free(current), 0)

    def on_free(self, machine):
        self.events += (("free", machine.arg(0)),)
        return FREE_ANSWER

    def run(self, case):
        """Fill the cursor cell and a sentinel block with the text, then call."""
        machine = self.machine
        self.events = ()
        region_size = GUARD * 2 + TEXT_SLACK + len(case.text.encode()) + 1
        region = machine.alloc(region_size)
        separators = machine.alloc(len(case.separators.encode()) + 1)
        cursor = region + GUARD                       # the cell holding the text pointer
        before = block_before(case, region_size, region + GUARD * 2)
        machine.mu.mem_write(region, before)
        machine.mu.mem_write(separators, case.separators.encode() + b"\x00")

        eax = machine.call(FUNC, ecx=INCOMING_EBX, edx=INCOMING_EDX, limit=CALL_LIMIT,
                           regs={"eax": separators, "ebx": INCOMING_EBX, "esi": cursor,
                                 "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "events": self.events,
            "cursor": machine.r32(cursor),
            "region": region,
            "separators": separators,
            "before": before,
            "after": bytes(machine.read(region, region_size)),
            "text": region + GUARD * 2,
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


# No stack words of its own and none it takes back: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
RET_MAGIC_EIP = emu.RET_MAGIC


def block_before(case, region_size, cursor_value=0):
    """The sentinel-filled block with this case's text and its NUL planted past the cursor cell."""
    data = bytearray((0x5B + 0x1F * offset) & 0xFF for offset in range(region_size))
    position = GUARD * 2
    raw = case.text.encode()
    data[position: position + len(raw) + 1] = raw + b"\x00"
    if cursor_value:
        data[GUARD: GUARD + 4] = cursor_value.to_bytes(4, "little")
    return bytes(data)


def token_length(case):
    """How far the text runs before a separator: what FUN_00688990 answers for it."""
    separators = set(case.separators)
    length = 0
    while length < len(case.text) and case.text[length] not in separators:
        length += 1
    return length


def scan_length(case, mutation=None):
    """The count the model uses for the cursor's move."""
    if mutation == "token_length_ignored":
        return 0
    length = token_length(case)
    if mutation == "token_length_off_by_one":
        length += 1
    elif mutation == "scan_counts_separators":
        separators = set(case.separators)
        length = sum(1 for character in case.text if character in separators)
    return min(length, len(case.text))


def expected(case, got, mutation=None):
    """The observables for that text and those separators, with one defect bent."""
    text = got["text"]
    length = scan_length(case, mutation)
    position = text + length
    at_the_end = case.text[length:length + 1] == ""
    # The scanner leaves its own count in ECX and the separator string's NUL in EDX.
    scanner_ecx = mask(length)
    scanner_edx = mask(got["separators"] + len(case.separators))

    block = block_before(case, len(got["after"]), got["region"] + GUARD * 2)
    data = bytearray(block)
    if not at_the_end:
        target = 0 if mutation == "terminator_written_at_the_token_start" else length
        write_here = mutation != "terminator_write_dropped"
        if write_here:
            data[GUARD * 2 + target] = 0

    if at_the_end:
        cursor = got["text"] if mutation == "end_of_input_keeps_the_cursor" else 0
        events = () if mutation == "end_branch_frees_nothing" else (("free", text),)
    else:
        cursor = position + (0 if mutation == "separator_not_stepped_over" else 1)
        if mutation == "cursor_zeroed_in_both_branches":
            cursor = 0
        freed = text if mutation != "free_argument_is_the_new_position" else position
        events = () if mutation == "free_not_called" else (("free", mask(freed)),)

    # The cursor cell sits inside the compared block, so it carries the value the model expects.
    data[GUARD: GUARD + 4] = mask(cursor).to_bytes(4, "little")

    # Nothing here sets an answer after the free: EAX at the return is what that call left.
    answer = INCOMING_EDX if mutation == "answer_left_as_it_came" else FREE_ANSWER
    return {
        "events": events,
        "cursor": cursor,
        "before": block,
        "after": bytes(data),
        "eax": CLOBBERED if mutation == "answer_clobbered" else mask(answer),
        "ecx": CLOBBERED if mutation == "ecx_clobbered" else scanner_ecx,
        "edx": CLOBBERED if mutation == "edx_clobbered" else scanner_edx,
        "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
        "esi": CLOBBERED if mutation == "esi_clobbered" else mask(got["region"] + GUARD),
        "edi": (CLOBBERED if mutation == "edi_clobbered" else text
                if mutation == "edi_not_restored" else INCOMING_EDI),
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": RET_MAGIC_EIP,
    }


MUTATIONS = (
    "token_length_ignored", "token_length_off_by_one", "separator_not_stepped_over",
    "terminator_write_dropped", "terminator_written_at_the_token_start", "end_of_input_keeps_the_cursor",
    "end_branch_frees_nothing", "free_not_called", "free_argument_is_the_new_position",
    "cursor_zeroed_in_both_branches", "answer_left_as_it_came", "answer_clobbered",
    "scan_counts_separators", "ebx_clobbered", "esi_clobbered", "edi_clobbered", "edi_not_restored",
    "stack_imbalanced",
)

KEYS = ("events", "cursor", "before", "after", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp",
        "eip")


def model(got, case, mutation=None):
    """The expected observables for that text and those separators."""
    want = expected(case, got, mutation)
    return {key: want[key] for key in KEYS}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected_value in want.items():
        found = got.get(key)
        if isinstance(expected_value, bytes):
            length = min(len(found or b""), len(expected_value))
            position = next((offset for offset in range(length)
                             if found[offset] != expected_value[offset]), -1)
            if position < 0 and len(found or b"") != len(expected_value):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif found != expected_value:
            return f"{key}: got={found!r} want={expected_value!r}"
    return None


def fixed_cases():
    """A token ending the text, one followed by a separator, a separator first, no text at all and
    separators that match nothing."""
    return (
        Case("42 +3", " "),                        # a token with a separator after it
        Case("12abc", " "),                        # and one that runs to the end of the text
        Case(" 7", " "),                           # a separator as the first character
        Case("", " "),                             # no text at all
        Case("abc", ""),                           # separators that match nothing
        Case("   ", " "),                          # nothing but separators
        Case("12,34", "+,;"),                      # several separators, one of them in the text
        Case("7", "+,;"),                          # and a lone token under the same set
    )


def random_case(rng):
    """A short string over digits, letters, spaces and two punctuation marks, with a separator set
    drawn from the same."""
    alphabet = "0123456789ab ,;+"
    text = "".join(rng.choice(alphabet) for _ in range(rng.randrange(9)))
    separators = "".join(rng.choice(" ,;+") for _ in range(rng.randrange(4)))
    return Case(text, separators)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(got, case, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} cube_token_number")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()