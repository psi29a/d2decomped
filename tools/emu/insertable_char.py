# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00502550 (insertable_char) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python insertable_char.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00502550

FUN_00502550 answers whether one character may go into a text box. The
character arrives in the low byte of `ECX` (`MOV CL,BL` at the call site
0x4bb68d), no stack word, and it ends on a bare `RET`.

A character equal to 0xff is refused at once: `CMP AX,0xff` / `SETZ` builds
1 in `EDX`, and a nonzero answer falls into `XOR EAX,EAX` before the `RET`, so
the refusal is 0 and every other character continues. The `CMP AX,0x100` /
`JNC` above it never jumps — `MOVZX AX,CL` leaves at most 0xff, which is below
0x100 — so that branch is not reachable in this oracle.

Past the refusal the index is `(c >> 5) & 7`, tested against 8 (line 0x4d8,
the internal error block: `FUN_00408090`, `DAT_006cc837` to `FUN_00408a60`,
`ADD ESP,0xc`, then -1 to `FUN_00681e09`) — a test an index of at most 7 never
fails. The eight class words in the loaded image sit at 0x6dc9b8 (0,
0xffffffff, 0xffffffff, 0x7fffffff, 0x00060000, 0xffffffff, 0xffffffff,
0xffffffff; read on 2026-12-24); the answer is bit `c & 0x1f` of the word
for that index, `MOVZX EAX,DL` then `AND EAX,1`. So a low-byte character
answers 1 for 0x20..0x7e, 0x91, 0x92 and 0xa0..0xfe, and 0 otherwise,
which is the low-byte set `editbox_session.printable` and `edit_printable` model.
That is what d2win-messages.md:100 and chat-commands.md:44 rely on.

The oracle models the routine against the words in the loaded image; this
loaded table gives the set above. Each bend of `--mutation-check` moves one
decision: `ff_is_not_refused`, `ff_refusal_answers_one`,
`the_early_test_reads_the_incoming_word`, `group_comes_from_the_low_bits`,
`shift_count_comes_from_the_group`, `table_word_is_not_shifted`,
`the_shift_goes_left`, `the_table_starts_one_word_earlier`,
`the_low_bit_test_is_missing`, `the_answer_carries_the_index` and
`the_result_takes_two_bits`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x502550
CLASS_TABLE = 0x6DC9B8              # eight class words in the loaded image, read 2026-12-24
CLASS_WORDS = 8
GROUP_MASK = 7
SHIFT_MASK = 0x1F
REFUSED_BYTE = 0xFF
LINE_SITE = 0x408090                # assert line in, site dword out (line 0x4d8)
REPORT = 0x408A60                   # (text, site, line) reporter
EXIT = 0x681E09                     # exit(code)
EMPTY_TEXT = 0x6CC837
ASSERT_LINE = 0x4D8
M32 = 0xFFFFFFFF
LIMIT = 200
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4
FINAL_ESP = ENTRY_ESP + 4
KEEP = {"ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "edx": 0xD12ED12E}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


class FatalExit(Exception):
    """The line-0x4d8 block ran: an index reached 8."""


class Rig:
    """Hooks the three callees of that block; any of them running is a finding."""

    def __init__(self, machine):
        self.calls = []
        self.exit_registers = {}
        machine.hook(LINE_SITE, self.on_site, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def reset(self):
        self.calls = []
        self.exit_registers = {}

    def on_site(self, machine):
        """FUN_00408090: the address its own CALL left."""
        site = machine.r32(machine.mu.reg_read(x86_const.UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, machine):
        """FUN_00408a60: the text, the site passed on and the line."""
        self.calls.append(("report", tuple(machine.arg(index) for index in range(3))))
        return 0

    def on_exit(self, machine):
        """FUN_00681e09: the code; where execution stops."""
        self.exit_registers = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
        self.calls.append(("exit", (machine.arg(0),)))
        raise FatalExit()


def expected_of(machine, incoming, bend=None):
    """What game.exe answers and what its registers keep; `bend` moves one decision."""
    low = incoming & 0xFF
    tested = incoming if bend == "the_early_test_reads_the_incoming_word" else low

    def table_answer(group, count, shift="right"):
        address = CLASS_TABLE + 4 * group - (4 if bend == "the_table_starts_one_word_earlier" else 0)
        word = machine.r32(address)
        shifted = ((word << count) & M32) if (shift == "left" or bend == "the_shift_goes_left") \
            else ((word >> count) & M32)
        if bend == "table_word_is_not_shifted":
            shifted = word
        return group, shifted

    if tested != REFUSED_BYTE:
        group = (low >> 5) & GROUP_MASK
        count = low & SHIFT_MASK
        if bend == "group_comes_from_the_low_bits":
            group = low & GROUP_MASK
        elif bend == "shift_count_comes_from_the_group":
            count = group
        group, shifted = table_answer(group, count)
        if bend == "the_low_bit_test_is_missing":
            result = {"halt": False, "answer": shifted & 0xFF, "edx": shifted}
        elif bend == "the_answer_carries_the_index":
            result = {"halt": False, "answer": group, "edx": shifted}
        elif bend == "the_result_takes_two_bits":
            result = {"halt": False, "answer": shifted & 3, "edx": shifted}
        else:
            result = {"halt": False, "answer": shifted & 1, "edx": shifted}
        result["ecx"] = low & SHIFT_MASK
        return result

    group = (low >> 5) & GROUP_MASK
    if bend == "ff_is_not_refused":
        _, shifted = table_answer(group, low & SHIFT_MASK)
        result = {"halt": False, "answer": shifted & 1, "edx": shifted}
        result["ecx"] = low & SHIFT_MASK
        return result
    refused_at = 1 if bend == "ff_refusal_answers_one" else 0
    return {"halt": False, "answer": refused_at, "ecx": incoming, "edx": 1}


MUTATIONS = {
    "ff_is_not_refused": "0xff takes the class table instead of the refusal",
    "ff_refusal_answers_one": "the refusal answers 1 rather than 0",
    "the_early_test_reads_the_incoming_word": "the refusal tests the whole incoming ECX, not its low byte",
    "group_comes_from_the_low_bits": "the class index is the low three bits of the character",
    "shift_count_comes_from_the_group": "the bit taken comes from the class index rather than the character",
    "table_word_is_not_shifted": "bit 0 of the class word answers instead of the shifted one",
    "the_shift_goes_left": "the word is shifted left, so the far end answers",
    "the_table_starts_one_word_earlier": "the class word is read one slot before its index",
    "the_low_bit_test_is_missing": "the whole shifted byte answers instead of its low bit",
    "the_answer_carries_the_index": "the answer is the class index rather than the bit",
    "the_result_takes_two_bits": "two bits of the shifted word answer instead of one",
}


def make_case(rng):
    """A random incoming ECX: garbage above the low byte once out of three."""
    low = rng.randrange(0x100)
    high = rng.getrandbits(24) if rng.randrange(3) == 0 else 0
    return (high << 8) | low


FIXED_CASES = [
    {"incoming": 0x00},                                     # a control character, class word 0
    {"incoming": 0x1F},                                    # the last control character
    {"incoming": 0x20},                                    # the first accepted one, space
    {"incoming": 0x30},                                    # '0'
    {"incoming": 0x41},                                    # 'A'
    {"incoming": 0x7E},                                    # last accepted below 0x7f
    {"incoming": 0x7F},                                    # bit 31 of class word 3 is clear
    {"incoming": 0x80},                                    # class word 4, bit 0 clear
    {"incoming": 0x90},                                    # class word 4, bit 16 clear
    {"incoming": 0x91},                                    # class word 4, bit 17 set
    {"incoming": 0x92},                                    # class word 4, bit 18 set
    {"incoming": 0x93},                                    # class word 4, bit 19 clear
    {"incoming": 0x9E},                                    # bit 30 of class word 4 is clear
    {"incoming": 0x9F},                                    # bit 31 of class word 4 is clear
    {"incoming": 0xA0},                                    # class word 5, bit 0
    {"incoming": 0xFE},                                    # last accepted below the refused 0xff
    {"incoming": 0xFF},                                    # the refusal
    {"incoming": 0xABCD_FF00 | 0x30},                      # garbage above a character that answers
    {"incoming": 0x0000_01FF},                             # garbage above the refused byte
]


def run(machine, case):
    """One call; the registers it leaves behind."""
    incoming = dict(KEEP)
    incoming["ecx"] = case["incoming"]
    machine.call(FUNC, ecx=incoming.pop("ecx"), edx=incoming.pop("edx"), limit=LIMIT, regs=incoming)
    return {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}


def describe(want):
    if want["halt"]:
        return f"the line-{ASSERT_LINE:#x} block ran"
    return f"an answer of {want['answer']}"


def compare(want, case, rig, got):
    """Every observable that differs from the model."""
    diffs = []
    if want["halt"]:
        diffs.append(f"the run answered {got['eax']:#x} instead of running the line-{ASSERT_LINE:#x} block")
        return diffs
    if isinstance(got, tuple):
        return [f"the run ran the line-{ASSERT_LINE:#x} block ({rig.calls}), the model says {describe(want)}"]
    if rig.calls:
        diffs.append(f"a callee ran where the model expects none: {rig.calls}")
    for name, value in (("eax", want["answer"]), ("ecx", want["ecx"]), ("edx", want["edx"])):
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    for name, keep in KEEP.items():
        if name == "edx":
            continue
        if got[name] != keep:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
    for name, value in (("ebp", 0), ("esp", FINAL_ESP), ("eip", emu.RET_MAGIC)):
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def attempt(machine, case, rig):
    """Run one case; the registers, or a marker for the line-0x4d8 block."""
    rig.reset()
    try:
        return run(machine, case)
    except FatalExit:
        return ("halt",)


def check_case(machine, case, rig):
    """One real run against the model."""
    got = attempt(machine, case, rig)
    want = expected_of(machine, case["incoming"])
    diffs = compare(want, case, rig, got)
    if diffs:
        raise SystemExit(f"{describe(want)} (incoming {case['incoming']:#010x}): {'; '.join(diffs)}")


def mutated_check(machine, name, case, rig):
    """One bent expectation against the real function; None when it matches."""
    got = attempt(machine, case, rig)
    want = expected_of(machine, case["incoming"], name)
    diffs = compare(want, case, rig, got)
    return "; ".join(diffs) if diffs else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = [dict(case) for case in FIXED_CASES]
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append({"incoming": make_case(rng)})

    for index, case in enumerate(cases):
        try:
            check_case(machine, case, rig)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} insertable_char ({len(FIXED_CASES)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, dict(case), rig)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()