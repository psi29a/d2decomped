# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00627a40 (stat_list_deactivate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stat_list_deactivate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00627a40

The tracing agent chose the name; weapon-switch.md already cites this function
as one branch of the item-stat toggle FUN_00627910 calls, and stats.md's flag
family (0x80000000 expanded, 0x40000000 switched off) gives the wording below.

FUN_00627a40 takes two stack pointers A at [EBP+8] and B at [EBP+0xc], RET 8,
and returns 0 or 1. L = [B+0x5c] must exist and its +4 (the unit it hangs on)
must be A; otherwise the function re-runs the toggle FUN_00627910(A, B, 0) and
returns 0. On the main path K = [A+0x5c] must exist with flag bit 0x80000000 at
+0x10, and L's flags must not yet carry 0x40000000; both guards return 0. It
sets that bit on L, walks the pair stat_array_of reads for L ({array,
count-short} at +0x48 when expanded, else +0x24 — left running as real code),
and per entry takes key = the dword at the entry, stat id = bits 16..31 of the
key, its ItemStatCost row from FUN_0045c4f0 and, when the row's +4 carries the
mask byte held at 0x6ce270, pushes the negated entry value up K's lists with
FUN_00626920 (list K in ECX, key in EDX, delta −value on the stack, ctx B). It
returns 1 once the walk ran; a negative sign-extended count walks nothing.

Hooks: the toggle callee (nstack 3), item_stat_cost_row (fastcall in ECX,
returns a controlled row or 0) and stat_delta_up_lists (ECX list, EDX key, two
stack words, nstack 2). The mask byte is rewritten into 0x6ce270 before each run
so the case controls it; fixed cases cover the main walk with mixed rows, the
toggle re-hang, every early guard, the plain pair, an out-of-range id, a zero
count and a negative count. --mutation-check plants one defect at a time in the
model and every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x627A40
MASK_ADDR = 0x6CE270          # the global mask byte the loop tests against row +4
FLAG_ON = 0x40000000          # "switched off", per stats.md's flag family
FLAG_EXPANDED = 0x80000000


class CaseFailure(Exception):
    pass


def signed_short(raw):
    raw &= 0xFFFF
    return raw - 0x10000 if raw & 0x8000 else raw


class Rig:
    """Hooks the three callees; records events, returns controlled values."""

    def __init__(self):
        self.case = {}
        self.events = []

    def hook_up(self, machine):
        machine.hook(0x627910, self.toggle, 3)
        machine.hook(0x45C4F0, self.cost_row, 0)
        machine.hook(0x626920, self.delta_up, 2)

    def toggle(self, machine):
        self.events.append(("toggle", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def cost_row(self, machine):
        stat_id = machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFF
        self.events.append(("cost", stat_id))
        return self.case["rows"].get(stat_id, 0)

    def delta_up(self, machine):
        self.events.append(("up", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1)))
        return 0


def simulate(case, mutation=None):
    """Expected (events, eax, expected L flags word or None) from memory alone."""
    machine = case["machine"]
    a, b = case["a"], case["b"]

    l = machine.r32(b + 0x5C)
    if l == 0:
        return [], 0, None
    owner_matches = machine.r32(l + 4) == a
    if mutation == "guard_owner_swapped":
        owner_matches = not owner_matches
    if not owner_matches:
        return [("toggle", a, b, 0)], 0, None

    flags = machine.r32(l + 0x10)
    k = machine.r32(a + 0x5C)
    if k == 0:
        return [], 0, flags
    if mutation != "expand_gate_off" and not (machine.r32(k + 0x10) & FLAG_EXPANDED):
        return [], 0, flags

    if flags & FLAG_ON:
        return [], 0, flags

    events = []
    pair_off = 0x48
    if mutation != "array_pair_always_expanded":
        pair_off = 0x48 if flags & FLAG_EXPANDED else 0x24
    entries = machine.r32(l + pair_off)
    count = signed_short(machine.r32(l + pair_off + 4))
    mask = case["mask"] & 0xFF

    walk = max(count, 0) * (2 if mutation == "loop_double_count" else 1)
    for i in range(walk):
        key = machine.r32(entries + i * 8)
        value = machine.r32(entries + i * 8 + 4)
        if mutation == "id_bits_low":
            stat_id = key & 0xFFFF
        else:
            stat_id = (key >> 16) & 0xFFFF
        events.append(("cost", stat_id))
        row = case["rows"].get(stat_id, 0)
        if row == 0:
            continue
        matched = (machine.r32(row + 4) & mask) != 0
        if mutation == "mask_test_inverted":
            matched = not matched
        if matched:
            pushed = value if mutation == "delta_sign_positive" else (-value) & 0xFFFFFFFF
            events.append(("up", k, key, pushed, b))

    want_flags = flags if mutation == "switch_flag_not_set" else flags | FLAG_ON
    return events, 1, want_flags


def layout(machine, case):
    """Rebuild every field each run: runs must not see the previous run's state."""
    a, b, l, k, ent = case["a"], case["b"], case["l"], case["k"], case["ent"]
    machine.w32(a + 0x5C, 0 if case["a_null"] else k)
    machine.w32(b + 0x5C, l)
    machine.w32(l + 4, a if not case["rehang"] else b + 0x777)
    flags_l = FLAG_EXPANDED if case["expanded_l"] else 0
    if case["already_on"]:
        flags_l |= FLAG_ON
    machine.w32(l + 0x10, flags_l)
    machine.w32(k + 0x10, 0 if case["k_not_expanded"] else FLAG_EXPANDED)
    pair_off = 0x48 if case["expanded_l"] else 0x24
    machine.w32(l + pair_off, ent)
    machine.w32(l + pair_off + 4, case["count_word"] & 0xFFFF)
    for i, (key, value) in enumerate(case["entries"]):
        machine.w32(ent + i * 8, key)
        machine.w32(ent + i * 8 + 4, value & 0xFFFFFFFF)


def run_case(machine, rig, case, mutation=None):
    rig.case = case
    layout(machine, case)
    want_events, want_eax, want_flags = simulate(case, mutation)

    machine.mu.mem_write(MASK_ADDR, bytes([case["mask"] & 0xFF]))   # the global read
    rig.events.clear()
    eax = machine.call(ADDR, case["a"], case["b"], limit=10_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")

    if rig.events != want_events:
        raise CaseFailure(f"events {rig.events}, want {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"EAX = {eax:#x}, want {want_eax:#x}")
    if want_flags is not None:
        got = machine.r32(case["l"] + 0x10)
        if got != want_flags:
            raise CaseFailure(f"L flags = {got:#x}, want {want_flags:#x}")


# Fixed specs: flags of L/K, the entry list and the controlled rows.
FIXED_SPECS = [
    # (name, expanded_l, rehang, a_null, k_not_expanded, already_on,
    #  entries [(key, value)], count_word or None for len(entries), mask, rows)
    ("main", True, False, False, False, False,
     [(0x0001_000A, 7), (0x0002_000B, -3)], None, 0x02, "mixed"),
    ("rehang", True, True, False, False, False, [], None, 0x02, "none"),
    ("a_null", True, False, True, False, False, [], None, 0x02, "none"),
    ("k_not_expanded", True, False, False, True, False, [], None, 0x02, "none"),
    ("already_on", True, False, False, False, True, [], None, 0x02, "none"),
    ("plain", False, False, False, False, False, [(0x0003_000C, 5)], None, 0x02, "hi"),
    ("null_row", True, False, False, False, False, [(0x0004_000D, 9)], None, 0x02, "none"),
    ("zero_count", True, False, False, False, False, [], 0, 0x02, "hi"),
    ("neg_count", True, False, False, False, False, [(0x0005_000E, 1), (0x0006_000F, 2)],
     0xFFFF, 0x02, "hi"),
]


def make_case(machine, spec):
    _, expanded_l, rehang, a_null, k_not_expanded, already_on, entries, cw, mask, rows = spec
    base = machine.alloc(0x2800, zero=True)
    case = {"machine": machine, "a": base, "b": base + 0x60, "l": base + 0xC0,
            "k": base + 0x130, "ent": base + 0x1C0,
            "expanded_l": expanded_l, "rehang": rehang, "a_null": a_null,
            "k_not_expanded": k_not_expanded, "already_on": already_on,
            "entries": entries, "count_word": len(entries) if cw is None else cw,
            "mask": mask, "rows": {}}
    row_hi = machine.alloc(8, zero=True)     # a row whose +4 matches the mask...
    row_lo = machine.alloc(8, zero=True)     # ...and one that does not
    machine.w32(row_hi + 4, mask & 0xFF)
    ids = [(key >> 16) & 0xFFFF for key, _ in entries]
    if rows == "mixed" and len(ids) > 1:
        case["rows"] = {ids[0]: row_hi, ids[1]: row_lo}
    elif rows == "hi" and ids:
        case["rows"] = {ids[0]: row_hi}
    return case


def random_case(machine, rng):
    base = machine.alloc(0x2800, zero=True)
    entries = []
    count = rng.randrange(4)
    for _ in range(count):
        key = (rng.randrange(16) << 16) | rng.randrange(1 << 16)
        entries.append((key, rng.randrange(1 << 20)))
    return {"machine": machine, "a": base, "b": base + 0x60, "l": base + 0xC0,
            "k": base + 0x130, "ent": base + 0x1C0,
            "expanded_l": rng.random() < 0.5, "rehang": rng.random() < 0.15,
            "a_null": rng.random() < 0.1, "k_not_expanded": rng.random() < 0.1,
            "already_on": rng.random() < 0.1,
            "entries": entries, "count_word": len(entries),
            "mask": rng.randrange(256), "rows": {}}


MUTATIONS = [
    "guard_owner_swapped",        # toggle when the list's owner IS A
    "expand_gate_off",            # K need not carry 0x80000000
    "delta_sign_positive",        # the value goes up positively instead of negated
    "id_bits_low",                # stat id from bits 0..15 instead of 16..31
    "mask_test_inverted",         # push up when the mask bit is clear
    "switch_flag_not_set",        # L never gets 0x40000000
    "array_pair_always_expanded", # always read the pair at +0x48
    "loop_double_count",          # walk twice the entry count (slack exists)
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig()
    rig.hook_up(machine)

    cases = []
    for spec in FIXED_SPECS:
        cases.append((spec[0], make_case(machine, spec)))

    rng = random.Random(args.seed)
    n_random = max(0, args.count - len(cases))
    for _ in range(n_random):
        case = random_case(machine, rng)
        for key, _ in case["entries"]:
            if rng.random() < 0.75:
                row = machine.alloc(8, zero=True)
                machine.w32(row + 4, case["mask"] & 0xFF if rng.random() < 0.6 else 0)
                case["rows"][(key >> 16) & 0xFFFF] = row
        cases.append(("random", case))

    failures = 0
    for index, (name, case) in enumerate(cases):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} ({name}): FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(cases)} cases failed")
    print(f"{len(cases)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (_, case) in enumerate(cases):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_SPECS):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()