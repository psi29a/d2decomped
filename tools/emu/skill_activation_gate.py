# SPDX-License-Identifier: GPL-3.0-or-later
r"""skill_activation_gate against game.exe (FUN_0056cc60).

    cd tools/emu && .venv/bin/python skill_activation_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0056cc60

FUN_0056cc60 (0x56cc60..0x56cd43, two stack arguments and the row index in
EAX, RET 8) is the eligibility gate `FUN_0056faf0` runs mid-activation
(skills-frontier.md:42; the single call site is 0x56fb29, XrefsTo
2026-12-27). It first asks FUN_00553540 (the target derivation,
RET 8) for the target of its two stack units before any bounds check; a
null answer returns 1 with nothing else done. Then it range-checks the row
index signed against the Skills.txt count at `[0x744304]+0xba0`, forms the
record pointer `[+0xb98] + index * 0x23c` and fails (return 0) on a negative
index, an index past the count or a null record. With bit 0x10 of record +6
(the mask at 0x6ce278) set it asks FUN_00554200 hostile (missiles.md:55),
then FUN_005542c0 TargetPet (skills.md:2002) and FUN_00554d20 (the owner-match
gate), each on the same units plus the target (and the index for the last two);
all three zero returns 0, any nonzero answer passes. On the pass path the
unit's target is dropped through FUN_00620c10(unit, 0). It is kept only when
bit 1 of target +0xc4 is set and record +7 bit 0 (the mask at 0x6ce268) agrees
with the target's shape: set for a target with type 1 and +0x10 == 0xc, clear
for any other. Every exit restores EBX, ESI and EDI from the frame and answers 0 only on the two fail paths.

## Oracle

The stock code runs with its five callees hooked as scripted black boxes; each
hook logs its registers and stack words and answers a planned value. The skill
table (`[0x744304] -> {+0xb98 rows, +0xba0 count}`, 0x23c-byte records), the
target record and the mask bytes' effects are planted per case. A pure Python
model recomputes the event log, EAX, the register sentinels and ESP; fixed
cases cover the no-target early return, both bounds failures, the null record,
the gate passing through each of the three helpers and failing on all-zero,
and all four bit-1/record-shape/mask combinations of the clear decision; nine
model-only mutants diverge on those fixed cases, so each is caught at
`--mutation-check`'s default count and at `--count 1`.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x56CC60              # skill_activation_gate: two stack words, the row index in EAX, RET 8
TARGET_F = 0x553540          # FUN_00553540: the target derivation, RET 8
HOSTILE_F = 0x554200         # FUN_00554200: hostile (missiles.md:55), one stack word
PET_F = 0x5542C0             # FUN_005542c0: TargetPet gate (skills.md:2002), RET 8
ALLY_F = 0x554D20            # FUN_00554d20: the owner-match gate, RET 8
CLEAR_F = 0x620C10           # FUN_00620c10: clears a unit's target (player-frontier.md), RET 8
SKILLS_GLOBAL = 0x744304     # the Skills.txt table pointer global
ROWS_TABLE_SIZE = 0xBA4      # rows pointer at +0xb98, count at +0xba0 (skills_frontier.py)
ROW_STRIDE = 0x23C           # one skill record
GATE_MASK = 0x10             # record +6 bit (the byte at 0x6ce278)
SHAPE_MASK = 0x01            # record +7 bit (the byte at 0x6ce268)
D_ESI, D_EBX, D_EDI = 0xC1E51DE5, 0xB3E8C0DE, 0xD1DA24D0
CALL_LIMIT = 200


class Rig:
    """One emulator running the gate with its five callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.plan = None       # the current case's scripted answers and pointers
        self.table = machine.alloc(ROWS_TABLE_SIZE)
        self.rows = machine.alloc(8 * ROW_STRIDE)
        self.target = machine.alloc(0x100)
        machine.hook(TARGET_F, self.on_target, 2)
        machine.hook(HOSTILE_F, self.on_hostile, 1)
        machine.hook(PET_F, self.on_pet, 2)
        machine.hook(ALLY_F, self.on_ally, 2)
        machine.hook(CLEAR_F, self.on_clear, 2)

    def prepare(self, case):
        """Plant this case's table, rows and target; the blocks are reused across runs."""
        machine = self.machine
        machine.w32(self.table + 0xB98, self.rows if case["rows_set"] else 0)
        machine.w32(self.table + 0xBA0, case["count"])
        for index, row in enumerate(case["row_bits"]):
            machine.mu.mem_write(self.rows + index * ROW_STRIDE + 6, bytes((row[0], 0)))
            machine.mu.mem_write(self.rows + index * ROW_STRIDE + 7, bytes((row[1], 0)))
        machine.w32(self.target, case["target_type"])
        machine.w32(self.target + 0x10, case["target_shape"])
        machine.w32(self.target + 0xC4, case["target_flags"])
        machine.w32(SKILLS_GLOBAL, self.table)

    def run_case(self, prepared):
        """Call once on the planted state and read the post-run facts."""
        machine = self.machine
        self.events = []
        self.plan = prepared
        answer = machine.call(FUNC, prepared["unit_a"], prepared["unit_b"], limit=CALL_LIMIT,
                              regs={"eax": prepared["index"], "esi": D_ESI,
                                    "ebx": D_EBX, "edi": D_EDI})
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return {"events": tuple(self.events), "eax": answer,
                "esi": machine.mu.reg_read(UC_X86_REG_ESI),
                "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
                "edi": machine.mu.reg_read(UC_X86_REG_EDI),
                "esp": machine.mu.reg_read(emu.UC_X86_REG_ESP)}

    def on_target(self, current):
        """FUN_00553540: the two units it derives the target from."""
        self.events.append(("target", current.arg(0), current.arg(1)))
        return 0 if self.plan["no_target"] else self.target

    def on_hostile(self, current):
        """FUN_00554200: ECX/EDX the units, the stack word the target."""
        self.events.append(("hostile", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)))
        return self.plan["hostile_answer"]

    def on_pet(self, current):
        """FUN_005542c0: ECX/EDX the units, then the target and the row index."""
        self.events.append(("pet", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX), current.arg(0), current.arg(1)))
        return self.plan["pet_answer"]

    def on_ally(self, current):
        """FUN_00554d20: ECX/EDX the units, then the target and the row index."""
        self.events.append(("ally", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX), current.arg(0), current.arg(1)))
        return self.plan["ally_answer"]

    def on_clear(self, current):
        """FUN_00620c10: the unit and its constant 0."""
        self.events.append(("clear", current.arg(0), current.arg(1)))
        return 0


def signed32(value):
    """The word as a signed int, the way x86 compares it."""
    return value - (1 << 32) if value >= (1 << 31) else value


def row_at(case, index):
    """The planted gate and shape bytes of one record; unwritten rows read zero."""
    if 0 <= index < len(case["row_bits"]):
        return case["row_bits"][index]
    return (0, 0)


def model(case, mutation=None):
    """What the real function must do on this case's planted inputs (or a mutant's wrong logic)."""
    events = [("target", case["unit_a"], case["unit_b"])]
    if case["no_target"]:
        return {"events": tuple(events), "eax": 0 if mutation == "no_target_zero" else 1}

    index = signed32(case["index"])
    count = signed32(case["count"])
    past_count = index > count if mutation == "bounds_strict" else index >= count
    if index < 0 or past_count:
        return {"events": tuple(events), "eax": 0}
    if not case["rows_set"]:
        return {"events": tuple(events), "eax": 0}

    gate_bits, shape_bits = row_at(case, signed32(case["index"]))
    if gate_bits & GATE_MASK:
        answers = {"hostile": case["hostile_answer"], "pet": case["pet_answer"],
                   "ally": case["ally_answer"]}
        order = ("ally", "hostile", "pet") if mutation == "triplet_order" else ("hostile", "pet", "ally")
        passed = False
        for name in order:
            stack_args = (case["unit_a"], case["unit_b"], case["target"]) if name == "hostile" \
                else (case["unit_a"], case["unit_b"], case["target"], case["index"])
            events.append((name, *stack_args))
            if answers[name]:
                passed = True
                break
        if not passed:
            return {"events": tuple(events), "eax": 0}

    bit_one = case["target_flags"] & 1 if mutation == "bit_zero_wrong" \
        else (case["target_flags"] >> 1) & 1
    type_ok = (case["target_type"] == 1 and case["target_shape"] == 0xC) or \
        mutation == "type_check_dropped" or \
        (mutation == "shape_not_checked" and case["target_type"] == 1)
    mask_wide = SHAPE_MASK | 0x02 if mutation == "shape_mask_wide" else SHAPE_MASK
    mask_set = bool(shape_bits & mask_wide)
    if not bit_one:
        calls_clear = True
    elif type_ok:
        calls_clear = not mask_set
    else:
        calls_clear = mask_set
    if mutation == "clear_never" and bit_one:
        calls_clear = False
    if calls_clear:
        events.append(("clear", case["unit_b"], 1 if mutation == "clear_arg_wrong" else 0))
    return {"events": tuple(events), "eax": 1}


def fixed_cases():
    def case(name, **over):
        base = dict(name=name, index=0, count=4, rows_set=True, unit_a=0x11000001,
                    unit_b=0x22000002, target=0x33000003, no_target=False,
                    target_type=0, target_shape=0, target_flags=0,
                    row_bits=((0, 0),) * 4, hostile_answer=0, pet_answer=0, ally_answer=0)
        base.update(over)
        return base

    return [
        case("no_target", no_target=True, index=-1),
        case("index_negative", index=0xFFFFFFFF, target_type=1, target_shape=0xC),
        case("index_past_count", index=4),
        case("null_record", rows_set=False),
        case("gate_pass_hostile", row_bits=((GATE_MASK, 0),) * 4, hostile_answer=7),
        case("gate_pass_pet", row_bits=((GATE_MASK, 0),) * 4, hostile_answer=0, pet_answer=9),
        case("gate_pass_ally", row_bits=((GATE_MASK, 0),) * 4, ally_answer=3),
        case("gate_fail_all_zero", row_bits=((GATE_MASK, 0),) * 4),
        case("gate_off_bit_clear", target_flags=0x10000),
        case("shape_ok_mask_set", row_bits=((0, SHAPE_MASK),) * 4,
             target_type=1, target_shape=0xC, target_flags=2),
        case("shape_ok_mask_clear", row_bits=((0, 0),) * 4,
             target_type=1, target_shape=0xC, target_flags=2),
        case("shape_bad_mask_set", row_bits=((0, SHAPE_MASK),) * 4,
             target_type=3, target_shape=0xC, target_flags=2),
        case("shape_bad_mask_clear", row_bits=((0, 0),) * 4,
             target_type=3, target_shape=0xC, target_flags=2),
        case("shape_field_mismatch", row_bits=((0, SHAPE_MASK),) * 4,
             target_type=1, target_shape=0x10, target_flags=2),
        case("shape_bit_two_only", row_bits=((0, 0x02),) * 4,
             target_type=1, target_shape=0xC, target_flags=2),
    ]


def random_case(rng):
    rows_set = rng.random() < 0.9
    index = rng.choice((-2, -1, 0, 0, 1, 2, 3, 4, 5, 0x7FFFFFFF, rng.randrange(1 << 32)))
    if not rows_set:
        index = 0       # the null check is on base + index * 0x23c: a higher index reads through it
    return dict(name="random", index=index,
                count=rng.choice((0, 1, 2, 4, 4, 8)), rows_set=rows_set,
                unit_a=rng.randrange(1 << 32), unit_b=rng.randrange(1 << 32), target=rng.randrange(1 << 32),
                no_target=rng.random() < 0.15,
                target_type=rng.choice((0, 0, 1, 1, 3)), target_shape=rng.choice((0, 0xC, 0xC, rng.randrange(1 << 16))),
                target_flags=rng.choice((0, 2, 0x10000, rng.getrandbits(32) & ~1, rng.getrandbits(32))),
                row_bits=tuple((rng.choice((0, GATE_MASK, rng.randrange(256))),
                                rng.choice((0, SHAPE_MASK, rng.randrange(256)))) for _ in range(8)),
                hostile_answer=rng.choice((0, 0, 1, rng.randrange(1 << 32))),
                pet_answer=rng.choice((0, 0, 1, rng.randrange(1 << 32))),
                ally_answer=rng.choice((0, 0, 1, rng.randrange(1 << 32))))


MUTATIONS = [
    "no_target_zero",          # a null target is expected to answer 0 instead of 1
    "bounds_strict",           # the index gate uses > so an index equal to the count passes
    "triplet_order",           # the ally gate runs before the hostile and pet gates
    "bit_zero_wrong",          # bit 0 of target +0xc4 is checked instead of bit 1
    "type_check_dropped",      # the record shape check always passes on the model
    "shape_not_checked",       # the +0x10 == 0xc half of the shape check is skipped
    "clear_never",             # the unit's target is never dropped when bit 1 is set
    "clear_arg_wrong",         # FUN_00620c10 is expected to take 1 instead of 0
    "shape_mask_wide",         # record +7 is masked 0x03 instead of 0x01 on the model
]

FRAME = emu.STACK + emu.STACK_SIZE - 0x1000


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases; returns the first difference or None."""
    rng = random.Random(seed)
    cases = list(FIXED)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        prepared = dict(case, target=rig.target)   # the hook hands out the planted block's address
        rig.prepare(prepared)
        want_model = model(prepared, mutation)
        got = rig.run_case(prepared)
        if got["events"] != want_model["events"]:
            return (f"case {number} ({case['name']}): events\n"
                    f"  got      {got['events']!r}\n  expected {want_model['events']!r}")
        if got["eax"] != want_model["eax"]:
            return (f"case {number} ({case['name']}): EAX {got['eax']:#x}, "
                    f"expected {want_model['eax']:#x}")
        for name, sentinel in (("esi", D_ESI), ("ebx", D_EBX), ("edi", D_EDI)):
            if got[name] != sentinel:
                return (f"case {number} ({case['name']}): {name.upper()} came back "
                        f"{got[name]:#x}, expected {sentinel:#x}")
        if got["esp"] != FRAME:
            return f"case {number}: ESP {got['esp']:#x}, expected {FRAME:#x}"
    return None


FIXED = fixed_cases()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, default=None,
                        help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()