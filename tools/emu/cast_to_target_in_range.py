# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c5470 (cast_to_target_in_range) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python cast_to_target_in_range.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c5470

FUN_004c5470 asks whether a unit's target is near enough to be worth casting at, and if it is, spawns the
client missile for it. Two stack words and `RET 8`, no assert on any of its paths (`Disasm
0x4C5470..0x4C5500` and `DumpBytes` of nothing above it, 2026-12-22):

* `unit_target_point` (FUN_004c52e0) runs with the unit in ECX, EDX the address of its x slot at
  `[EBP-4]` and one pushed word the address of the y slot at `[EBP-8]`; a zero answer goes straight back.
* Either stored word being zero answers 0 as well, before either position getter has run.
* `FUN_0045ae20` then `FUN_0045adf0` give the unit's own y and x (each with the unit in ECX: the first
  reads `[unit+0x2c]+0x10`, the second `[unit+0x2c]+0xc`, for types 2, 4 and 5 and through the path
  getters otherwise). The four words already on the stack — those two answers and the target pair, in the
  order x, y, unit x, unit y — go to `FUN_006492a0`, which is `(x2-x1)^2 + (y2-y1)^2` over dwords and
  `RET 0x10`; it stays game.exe's own here.
* `CMP EAX,0x2710` / `JG` answers 0 on a square above that — a signed test, so a square whose top bit is
  set counts as near. At or below it, `FUN_004cdb40` takes the unit in ECX, the incoming EDX
  as its id and four stack words: the target x, the target y, then this function's own two words in the
  order they arrived. Its answer is returned as it stands.

The incoming EDX is saved in the frame at `[EBP-0xc]` before EDX is reused as the x out pointer (the `LEA`
at 0x4c547e), and only the spawn path puts it back. The exits before any call leave EDX holding that slot's
address; the one after the square-distance call leaves ECX and EDX holding what FUN_006492a0 had left, the
difference between the x pair and its square. The oracle checks all three. EBX, ESI and EDI come back what they were given on all of them, ECX the unit,
and ESP `RET 8` hands back past this function's two words. One caller reaches
it (`XrefsTo 0x4c5470`, 2026-12-22): `FUN_0048c060`'s neighbourhood is not among them; unnamed-frontier.md
carries the row for this function.

The oracle hooks that one target call, the two position getters and the spawn, each recording what it was
given and answering a planted number — the target call writing its two planted outputs through the frame's
own slots — and leaves the square-distance arithmetic as game.exe wrote it, so the range decision is its
own. Eight fixed cases cover a cast in range, a target call that answers 0, an answer that is neither 0
nor 1, a zero in each half of the target pair, a distance of exactly 0x2710, a pair whose two getters
exchanged would come in range where these do not, and one well out of range; random cases re-roll them.
Twelve bends of `--mutation-check` each move one decision:
`a_zero_answer_from_the_target_still_goes_on`, `the_target_answer_only_counts_as_true_for_one`,
`the_zero_target_x_is_tolerated`, `the_saved_registers_are_not_given_back`,
`the_x_out_and_the_y_out_pointers_change_places`, `the_position_calls_go_in_the_other_order`,
`the_two_position_getters_change_places`, `the_range_check_is_not_strict`,
`the_pass_through_args_change_places`, `the_terminal_edx_comes_from_a_stack_word`,
`the_unit_is_not_passed_on_to_the_terminal_call` and `esp_comes_back_where_it_was_found`.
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
FUNC = 0x4C5470

TARGET = 0x4C52E0                # unit_target_point: ECX the unit, EDX the x out slot, a word the y one
POSITION_Y = 0x45AE20            # the unit's own y, ECX the unit, plain RET
POSITION_X = 0x45ADF0            # and its x, likewise
SQUARE = 0x6492A0                # (x2-x1)^2 + (y2-y1)^2 over dwords, four stack words: left as game.exe
SPAWN = 0x4CDB40                 # the client missile spawn: ECX the unit, EDX an id, four stack words
RANGE_LIMIT = 0x2710             # a square above this answers 0; the test is the strict one

MASK = 0xFFFFFFFF
LIMIT = 4000
BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 4 * 3                       # the return address and this function's own two words
FRAME = ENTRY_ESP - 4                          # EBP after its PUSH EBP; EDX is saved at FRAME-0xc
X_SLOT = FRAME - 4                             # where unit_target_point writes x, and y at FRAME-8 below it
Y_SLOT = FRAME - 8
FINAL_ESP = BASE                               # RET 8 hands back past those two words
UNIT = emu.HEAP + 0x60000                      # a unit stand-in: every callee of this one is hooked

KEEP = {"ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}


def _u32(value):
    return value & MASK


class Rig:
    """Hooks the target call, both position getters and the spawn; each records what it was given."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(TARGET, self.on_target, 1)
        machine.hook(POSITION_Y, self.on_position_y, 0)
        machine.hook(POSITION_X, self.on_position_x, 0)
        machine.hook(SPAWN, self.on_spawn, 4)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_target(self, machine):
        """The target pair: the unit, its two out slots; both take the planted words, then the answer."""
        self.events.append(("target", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                            _u32(machine.mu.reg_read(UC_X86_REG_EDX)), machine.arg(0)))
        machine.w32(_u32(machine.mu.reg_read(UC_X86_REG_EDX)), _u32(self.case["fill_x"]))
        machine.w32(machine.arg(0), _u32(self.case["fill_y"]))
        return _u32(self.case["answer"])

    def on_position_y(self, machine):
        """The unit's own y: the unit in ECX, then the planted value."""
        self.events.append(("yget", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.case["unit_y"])

    def on_position_x(self, machine):
        """The unit's own x: the unit in ECX, then the planted value."""
        self.events.append(("xget", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.case["unit_x"])

    def on_spawn(self, machine):
        """The spawn: the unit, its id and the four words it was handed."""
        self.events.append(("spawn", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                            _u32(machine.mu.reg_read(UC_X86_REG_EDX)), machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return _u32(self.case["spawn_answer"])


def position_events(bend):
    """The two position calls in the order they happen; one bend reverses them."""
    if bend == "the_position_calls_go_in_the_other_order":
        return [("xget", UNIT), ("yget", UNIT)]
    return [("yget", UNIT), ("xget", UNIT)]


def register_set(case, eax, bend, exit_kind):
    """The eight registers this exit leaves; EDX and ECX say which one it is.

    `exit_kind` is "spawn", "distance" for the call that measured the square and left its difference and
    that square behind in ECX and EDX, or anything else for the exits before either.
    """
    saved = dict(KEEP)
    if bend == "the_saved_registers_are_not_given_back":
        saved["ebx"] = _u32(case["fill_x"])
        saved["edi"] = _u32(case["fill_y"])
    difference = (_u32(case["fill_x"]) - _u32(case["unit_x"])) & MASK
    if exit_kind == "spawn":
        caller, id_word = _u32(case["unit"]), _u32(case["id"])
        if bend == "the_unit_is_not_passed_on_to_the_terminal_call":
            caller = 0
        if bend == "the_terminal_edx_comes_from_a_stack_word":
            id_word = _u32(case["arg_one"])
    elif exit_kind == "distance":
        caller, id_word = difference, (difference * difference) & MASK
    else:
        caller, id_word = _u32(case["unit"]), X_SLOT
    return {"eax": _u32(eax), "ecx": caller, "edx": id_word,
            "esp": ENTRY_ESP if bend == "esp_comes_back_where_it_was_found" else FINAL_ESP, **saved}


def expected_of(case, bend=None):
    """What the call leaves: the calls it makes in order and the registers after it."""
    unit = _u32(case["unit"])
    answer = _u32(case["answer"])
    slots = ((Y_SLOT, X_SLOT) if bend == "the_x_out_and_the_y_out_pointers_change_places"
             else (X_SLOT, Y_SLOT))
    opening = [("target", unit, slots[0], slots[1])]

    goes_on = answer != 0
    if bend == "a_zero_answer_from_the_target_still_goes_on":
        goes_on = True
    elif bend == "the_target_answer_only_counts_as_true_for_one" and answer != 1:
        goes_on = False
    if not goes_on:
        return opening, register_set(case, answer, bend, "")

    x_target, y_target = _u32(case["fill_x"]), _u32(case["fill_y"])
    tolerates_zero = bend == "the_zero_target_x_is_tolerated" or bend == "the_zero_target_y_is_tolerated"
    if (x_target == 0 or y_target == 0) and not tolerates_zero:
        return opening, register_set(case, 0, bend, "")

    positions = position_events(bend)
    unit_x = _u32(case["unit_x"]) if bend != "the_two_position_getters_change_places" else _u32(case["unit_y"])
    unit_y = _u32(case["unit_y"]) if bend != "the_two_position_getters_change_places" else _u32(case["unit_x"])
    dx = (x_target - unit_x) & MASK
    dy = (y_target - unit_y) & MASK
    square = (dx * dx + dy * dy) & MASK
    signed = square - 0x1_0000_0000 if square & 0x8000_0000 else square   # the test is JG, a signed one
    out_of_range = (signed >= RANGE_LIMIT if bend == "the_range_check_is_not_strict"
                    else signed > RANGE_LIMIT)
    if out_of_range:
        return opening + positions, register_set(case, 0, bend, "distance")

    words = (x_target, y_target, _u32(case["arg_one"]), _u32(case["arg_two"]))
    if bend == "the_pass_through_args_change_places":
        words = (x_target, y_target, _u32(case["arg_two"]), _u32(case["arg_one"]))
    spawn = ("spawn", unit, _u32(case["id"]), *words)
    return opening + positions + [spawn], register_set(case, case["spawn_answer"], bend, "spawn")


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls and the eight registers."""
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    want_events, want_registers = expectation
    diffs = []
    found = [tuple(event) for event in rig.events]
    if found != want_events:
        shown = "; ".join(f"{event[0]} with {event[1:]}" for event in found) or "nothing recorded"
        diffs.append(f"the calls are [{shown}], want {want_events}")
    for name, value in want_registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One cast; what it called and the registers after it."""
    try:
        machine.call(FUNC, case["arg_one"], case["arg_two"], ecx=case["unit"], edx=case["id"],
                     limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop)}
    got = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    got.update({"fault": ""})
    return got


def attempt(machine, rig, spec, bend=None):
    """Work out the model's expectation and run the real thing."""
    case = dict(spec)
    case["bend"] = bend or ""
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, expected_of(case, bend), got)


def mutated_check(machine, rig, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(machine, rig, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "a_zero_answer_from_the_target_still_goes_on": "an answer of 0 from the target call still goes on",
    "the_target_answer_only_counts_as_true_for_one": "only an answer of 1 counts as a target at all",
    "the_zero_target_x_is_tolerated": "a target pair with a zero in it is cast at",
    "the_saved_registers_are_not_given_back": "EBX and EDI come back holding the target pair",
    "the_x_out_and_the_y_out_pointers_change_places": "the two out slots are handed over the other way",
    "the_position_calls_go_in_the_other_order": "the unit's x is asked for before its y",
    "the_two_position_getters_change_places": "the unit's x and y answers change places",
    "the_range_check_is_not_strict": "a square of exactly 0x2710 is out of range too",
    "the_pass_through_args_change_places": "the two pass-through words are handed over the other way",
    "the_terminal_edx_comes_from_a_stack_word": "the spawn's id comes from a stack word rather than EDX",
    "the_unit_is_not_passed_on_to_the_terminal_call": "the spawn is called with no unit",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past its words",
}


def make_case(rng):
    """A target pair, the unit's own coordinates, an answer and two stack words."""
    picks = (0, 1, 3, 20, 64, 101, 0x7FFF, 0xFFFFFFF1)
    return {"unit": UNIT, "id": rng.choice((3, 6, 0x15B, 0x25E)),
            "arg_one": rng.choice(picks), "arg_two": rng.choice(picks),
            "answer": rng.choice((0, 1, 1, 5, 7, 0xABCD)),
            "fill_x": rng.choice(picks), "fill_y": rng.choice(picks),
            "unit_x": rng.choice(picks), "unit_y": rng.choice(picks),
            "spawn_answer": rng.randint(2, MASK)}


def fixed_cases():
    """One case per shape worth pinning."""
    base = {"unit": UNIT, "arg_one": 7, "arg_two": 9}
    return [
        {**base, "id": 0x15B, "answer": 1, "fill_x": 30, "fill_y": 50, "unit_x": 10, "unit_y": 20,
         "spawn_answer": 0x6260},                       # in range: the spawn runs and answers it
        {**base, "id": 3, "answer": 0, "fill_x": 30, "fill_y": 50, "unit_x": 10, "unit_y": 20,
         "spawn_answer": 0x5150},                       # no target: nothing else runs
        {**base, "id": 6, "answer": 7, "fill_x": 40, "fill_y": 40, "unit_x": 8, "unit_y": 9,
         "spawn_answer": 0x9590},                       # an answer that is neither 0 nor 1 still goes on
        {**base, "id": 4, "answer": 1, "fill_x": 0, "fill_y": 50, "unit_x": 10, "unit_y": 20,
         "spawn_answer": 0x7370},                       # a zero in the target's x half
        {**base, "id": 4, "answer": 1, "fill_x": 30, "fill_y": 0, "unit_x": 10, "unit_y": 20,
         "spawn_answer": 0x7371},                       # and in its y half
        {**base, "id": 8, "answer": 1, "fill_x": 100, "fill_y": 80, "unit_x": 20, "unit_y": 20,
         "spawn_answer": 0xA1B2},                       # exactly 0x2710 squared: the check is strict
        {**base, "id": 9, "answer": 1, "fill_x": 101, "fill_y": 1, "unit_x": 1, "unit_y": 100,
         "spawn_answer": 0xCDEF},                       # the pair these two getters answer, out of range
        {**base, "id": 5, "answer": 1, "fill_x": 400, "fill_y": 300, "unit_x": 1, "unit_y": 2,
         "spawn_answer": 0x1234},                       # well out of range
    ]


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} cast_to_target_in_range "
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