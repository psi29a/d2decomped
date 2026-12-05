# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00541830 (guarded_id_byte_store) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python guarded_id_byte_store.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00541830

FUN_00541830 is a small void helper with no callers and no pointer references
found (XrefsTo empty plus a byte scan of game.exe for the address, measured
2026-12-05); its purpose stays unconfirmed, sitting in the event-code region.
It takes a pointer in ECX, an id byte in DL and a value byte on the stack (RET
with a 0x4 cleanup) and writes the value only when all of: the pointer is not
null, the dword at +0 equals 1, the id is below sixteen, and the pointer stored
at +0x14 is not null. The write lands at ([p + 0x14] + 4 + id).

The oracle builds a fake structure in the heap with two observable target
buffers (the second doubles as what a wrong pointer slot would touch), runs the
real code against an independent model that mirrors the guard order and the
offsets, re-poisons both buffers before every call, and compares their full
contents afterwards. `--mutation-check` plants one defect in the decision per
run; every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x541830

POISON = 0xA5
TARGET_LEN = 64


class CaseFailure(Exception):
    pass


def decide(scenario, mutation=None):
    """The single write this scenario should produce: (letter of the target
    buffer, slot offset) or None when nothing is stored. `mutation` bends one
    guard or offset; the real code must not match it."""
    type_word, p14_null, p18_null, id_byte, _ = scenario
    if type_word != 1 and mutation != "no_type_check":
        return None
    if id_byte >= 0x10 and mutation not in ("id_ge_16_stores", "id_masked_7f"):
        return None
    letter = "b" if mutation == "pointer_from_p18" else "a"
    null_side = p18_null if letter == "b" else p14_null
    if null_side:
        return None
    index = id_byte & 0x7F if mutation == "id_masked_7f" else id_byte
    slot = index + (0 if mutation == "target_offset_no_plus4" else 4)
    return letter, slot


def expected_state(decision, value_byte):
    """Both target buffers after one call; untouched ones stay poisoned."""
    states = []
    for _ in range(2):
        state = bytearray((POISON,) * TARGET_LEN)
        states.append(state)
    if decision is not None:
        letter, slot = decision
        states[0 if letter == "a" else 1][slot] = value_byte & 0xFF
    return bytes(states[0]), bytes(states[1])


def run_case(machine, env, scenario):
    """Program the fake structure and both targets, run the real
    FUN_00541830 once, and return the two target buffers afterwards."""
    type_word, p14_null, p18_null, id_byte, value_byte = scenario
    p14_value = 0 if p14_null else env["a_ptr"]
    p18_value = 0 if p18_null else env["b_ptr"]
    machine.mu.mem_write(env["p"], (type_word.to_bytes(4, "little") + b"\x00" * 16 +
                                    p14_value.to_bytes(4, "little") + p18_value.to_bytes(4, "little")))
    for key in ("a_buf", "b_buf"):
        machine.mu.mem_write(env[key], bytes((POISON,) * TARGET_LEN))
    machine.call(ADDR, value_byte & 0xFF, ecx=env["p"], edx=id_byte & 0xFF, limit=1_000)
    return bytes(machine.read(env["a_buf"], TARGET_LEN)), bytes(machine.read(env["b_buf"], TARGET_LEN))


def compare(machine, env, scenario, mutation):
    """One scenario through the real code and the decision model."""
    got_a, got_b = run_case(machine, env, scenario)
    want_a, want_b = expected_state(decide(scenario, mutation), scenario[4])
    if (got_a, got_b) != (want_a, want_b):
        raise CaseFailure(f"scenario={scenario}, mutation={mutation}: mismatch\n"
                          f"  a {got_a[:16].hex()} vs {want_a[:16].hex()}\n"
                          f"  b {got_b[:16].hex()} vs {want_b[:16].hex()}")


FIXED_CASES = [
    # (type dword at +0, p14 null?, p18 null?, id, value)
    (1, False, False, 3, 0xAB),       # happy path: type one, valid targets, id below sixteen
    (2, False, False, 3, 0xAB),       # wrong type dword: nothing stored
    (1, False, False, 20, 0xAB),      # id at or above sixteen: nothing stored
    (1, True, False, 3, 0xAB),        # null target slot: nothing stored and no fault
    (1, False, False, 15, 0xCD),      # last in-range id, landing at +4+id = +19
]

MUTATIONS = [
    "no_type_check",              # the +0 == 1 guard dropped
    "id_ge_16_stores",            # ids at or above sixteen stored too
    "target_offset_no_plus4",     # store lands at target + id instead of + 4 + id
    "pointer_from_p18",           # reads the pointer slot at +0x18 instead of +0x14
    "id_masked_7f",               # id masked to seven bits instead of range-checked
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    env = {
        "p": machine.alloc(0x1C),          # fake structure: type, pad, two pointer slots
        "a_ptr": machine.alloc(TARGET_LEN),
        "b_ptr": machine.alloc(TARGET_LEN),
    }
    env["a_buf"], env["b_buf"] = env["a_ptr"], env["b_ptr"]

    cases = []
    while len(cases) < args.count:
        cases.extend(FIXED_CASES)

    for case_index, scenario in enumerate(cases):
        try:
            compare(machine, env, scenario, None)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")
    if not args.mutation_check:
        return

    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for case_index, scenario in enumerate(FIXED_CASES):
            try:
                compare(machine, env, scenario, mutation)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {mutation}: NOT CAUGHT")
            uncaught.append(mutation)
        else:
            print(f"mutant {mutation}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()