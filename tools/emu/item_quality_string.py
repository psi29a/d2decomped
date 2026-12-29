# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00484a70 (item_quality_string) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python item_quality_string.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00484a70

FUN_00484a70 turns an item quality into its string id, in EAX. It has no frame of its own: `CMP EAX,0x7`
/ `JNC` sends anything from 7 up to the assert at line 0x69c, and a jump table of seven entries at
0x484aec (`DumpBytes 0x484aec..0x484b10` on 2026-12-22: 0x484a81, 0x484a8b, 0x484a95, 0x484a9f,
0x484aa9, 0x484ab3 and 0x484abd) picks the id — 0xfab, 0xfaa, 0xfa9, 0xfa8, 0xfa7 for five and then
0x2771 and 0x2772 — which each entry puts in ECX before it tail-jumps to `FUN_00524A30`, the string table
lookup. So this function is one dispatch: ECX holds the id at the return and EAX whatever that lookup
answers.

`CMP EAX,0x6` / `JA 0x484ac7` sits between those two tests and can never be taken: an EAX above 6 has
already left through the carry test, so the `XOR EAX,EAX` / `RET` below it is dead code rather than a
second range check.

Its caller is the item name path (`XrefsTo 0x484a70`, 2026-12-22): one site in `FUN_0048c060`.
unnamed-frontier.md:126 carries the row.

The oracle hooks the lookup and records the id it was handed, answering an address of its own per id so
a wrong index shows in EAX; the assert's reporter and exit are hooked and `FUN_00408090` is left as
game.exe wrote it, so the reported site is measured (0x484ad4) rather than assumed. Nine fixed cases take
all seven ids and the two values that leave through the carry test; random cases re-roll them. Twelve
bends of `--mutation-check` each move one decision: `an_id_of_seven_is_not_fatal`,
`the_over_range_ids_return_zero_rather_than_asserting`, `the_jump_table_skips_its_first_entry`,
`the_ids_go_up_rather_than_down`, `the_two_highest_ids_change_places`,
`the_lowest_index_takes_the_last_id_of_the_run`, `the_assert_line_is_another_number`,
`the_reported_file_word_is_another_one`, `the_exit_word_is_not_minus_one`,
`eax_keeps_the_id_it_looked_up`, `esp_comes_back_where_it_was_found` and
`the_lookup_happens_twice`. The string table itself is not loaded here, so the ids are checked rather
than the text behind them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x484A70

LOOKUP = 0x524A30                # the string table lookup, a fastcall on ECX with no stack word
REPORT = 0x408A60                # (text, site), both words on the stack; its caller pops them
EXIT = 0x681E09                  # which does not come back
EMPTY_TEXT = 0x6CC837            # the file word that report carries
REPORTED_SITE = 0x484AD4         # measured: the address FUN_00408090 answers with from 0x484acf
ASSERT_LINE = 0x69C              # its one assert, for an EAX of 7 or above
OUT_OF_RANGE = 7                 # and where it starts
STRING_BASE = 0x2A00_0000        # the address this oracle's lookup answers with, per id

IDS = (0xFAB, 0xFAA, 0xFA9, 0xFA8, 0xFA7, 0x2771, 0x2772)   # table at 0x484aec, in index order
LIMIT = 200

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4
FINAL_ESP = ENTRY_ESP + 4        # no frame of its own: the lookup's return is all that pops
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}


class Fatal(Exception):
    """Raised inside the FUN_00681E09 hook, from which the real code does not come back."""

    def __init__(self, word):
        super().__init__(f"the dispatch ended inside the fatal exit at {word:#x}")
        self.word = word


class Rig:
    """Hooks the lookup and the two functions of the error path; each records what it was given."""

    def __init__(self, machine):
        self.events = []
        machine.hook(LOOKUP, self.on_lookup, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def begin(self):
        self.events = []

    def on_lookup(self, machine):
        """The string table lookup: the id in ECX."""
        ident = machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        self.events.append(("lookup", (ident,)))
        return STRING_BASE + ident

    def on_report(self, machine):
        """The report itself: the file word, the measured site and the line pushed beside it."""
        self.events.append(("report", (machine.arg(0), machine.arg(1), machine.arg(2))))
        return 0

    def on_exit(self, machine):
        """The fatal exit, from which the real code does not come back."""
        self.events.append(("exit", (machine.arg(0) & 0xFFFFFFFF,)))
        raise Fatal(machine.arg(0))


def id_at(index, bend=None):
    """The id this index selects; the bends move entries rather than the table's own bytes."""
    if bend == "the_jump_table_skips_its_first_entry":
        index = (index + 1) % len(IDS)
    elif bend == "the_ids_go_up_rather_than_down":
        return IDS[len(IDS) - 1 - index]
    elif bend == "the_two_highest_ids_change_places" and index >= len(IDS) - 2:
        return IDS[2 * len(IDS) - 3 - index]
    elif bend == "the_lowest_index_takes_the_last_id_of_the_run":
        return IDS[len(IDS) - 1] if index == 0 else IDS[index]
    return IDS[index]


def expected_of(case, bend=None):
    """What the call leaves: the id it looks up, or the assert it ends on."""
    index = case["index"]
    over_range = index >= OUT_OF_RANGE
    if over_range and bend not in ("an_id_of_seven_is_not_fatal",
                                   "the_over_range_ids_return_zero_rather_than_asserting"):
        line = 0x69D if bend == "the_assert_line_is_another_number" else ASSERT_LINE
        text = 0x6CC838 if bend == "the_reported_file_word_is_another_one" else EMPTY_TEXT
        word = 0xFFFFFFFE if bend == "the_exit_word_is_not_minus_one" else 0xFFFFFFFF
        return ("halt", [("report", (text, REPORTED_SITE, line)), ("exit", (word,))])

    wanted_id = id_at(index % len(IDS), bend)
    events = [("lookup", (wanted_id,))]
    if bend == "the_lookup_happens_twice":
        events.append(("lookup", (wanted_id,)))
    eax = STRING_BASE + wanted_id
    if bend == "eax_keeps_the_id_it_looked_up":
        eax = wanted_id
    return ("return", events, {
        "ecx": wanted_id, "eax": eax, "ebx": KEEP["ebx"], "edx": KEEP["edx"], "esi": KEEP["esi"],
        "edi": KEEP["edi"], "ebp": KEEP["ebp"],
        "esp": ENTRY_ESP if bend == "esp_comes_back_where_it_was_found" else FINAL_ESP})


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls and the eight registers."""
    kind = expectation[0]
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]

    if kind == "halt" and not got["halted"]:
        return ["the call came back rather than ending inside the fatal exit"]
    if kind == "return" and got["halted"]:
        return ["the call ended inside the fatal exit, where a lookup was expected"]

    if kind == "halt":
        want = expectation[1]
        found = [tuple(event) for event in rig.events]
        if found != want:
            shown = "; ".join(f"{label} with {given}" for label, given in found) or "nothing recorded"
            return [f"the assert gives {shown}, want {want}"]
        return []

    events, registers = expectation[1], expectation[2]
    diffs = []
    found = [tuple(event) for event in rig.events]
    if found != events:
        shown = "; ".join(f"{label} with {given}" for label, given in found) or "nothing recorded"
        diffs.append(f"the calls are [{shown}], want {events}")
    for name, value in registers.items():
        if got[name] != value & 0xFFFFFFFF:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value & 0xFFFFFFFF:#010x}")
    return diffs


def run(machine, case):
    """One dispatch; what it looked up and the registers after it."""
    try:
        machine.call(FUNC, limit=LIMIT, regs={**KEEP, "eax": case["index"]})
    except Fatal:
        return {"halted": True, "fault": ""}
    except RuntimeError as stop:
        return {"halted": False, "fault": str(stop)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got.update({"halted": False, "fault": ""})
    return got


def attempt(machine, rig, case, bend=None):
    """Work out the model's expectation and run the real thing."""
    bent = dict(case)
    bent["bend"] = bend or ""
    rig.begin()
    got = run(machine, bent)
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    return compare(bent, rig, expected_of(bent, bend), got)


def mutated_check(machine, rig, case, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(machine, rig, case, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "an_id_of_seven_is_not_fatal": "an EAX of 7 stays inside instead of asserting",
    "the_over_range_ids_return_zero_rather_than_asserting": "an out-of-range EAX answers 0 rather than asserting",
    "the_jump_table_skips_its_first_entry": "the dispatch starts one entry further on",
    "the_ids_go_up_rather_than_down": "the ids run up the table rather than down it",
    "the_two_highest_ids_change_places": "the last two ids change places",
    "the_lowest_index_takes_the_last_id_of_the_run": "index 0 takes the pair's id rather than its own",
    "the_assert_line_is_another_number": "the assert reports line 0x69d",
    "the_reported_file_word_is_another_one": "that report carries another file word",
    "the_exit_word_is_not_minus_one": "the exit is handed another word",
    "eax_keeps_the_id_it_looked_up": "EAX comes back holding the id rather than the lookup's answer",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past it",
    "the_lookup_happens_twice": "the lookup runs a second time for the same id",
}


def make_case(rng):
    """An EAX: one of the seven, or one of the values that leave through the carry test."""
    if rng.randrange(4) == 0:
        return {"index": OUT_OF_RANGE + rng.randrange(1, 8)}
    return {"index": rng.randrange(OUT_OF_RANGE)}


def fixed_cases():
    """One case per id and one per side of the carry test."""
    cases = [{"index": index} for index in range(OUT_OF_RANGE)]
    cases += [{"index": OUT_OF_RANGE}, {"index": 0xFFFF_FFFE}]
    return cases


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
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            diffs = attempt(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} item_quality_string "
          f"({len(fixed)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases[:len(fixed)]):
            problem = mutated_check(machine, rig, case, name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:200]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()