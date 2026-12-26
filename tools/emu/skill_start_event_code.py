# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's skill-start event-code picker (FUN_004c5710).

Run: cd tools/emu && .venv/bin/python skill_start_event_code.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004c5710

FUN_004c5710 (EDI the unit, no stack words, plain RET, 156 bytes
0x4c5710..0x4c57ab; its single call site is FUN_004c6140's skill start at
0x4c63ed) answers one of two codes, 7 or 8:

    004c571f  CALL 0x4648f0                 ; unit_target_checked(ECX the unit)
              CMP [target], 1               ; only a type-1 (monster) target's
    004c572f  CALL 0x451fe0                 ; MonStats2 row ([target+4]) is read
              byte +0xb: == 2 -> code 8 and the gate drops, == 1 -> gate only
    004c5749  PUSH EDI; CALL 0x64f460       ; a bow or crossbow class (ret 4):
              != 0 -> code back to 7, gate drops
    004c576a  CALL 0x63c9b0                 ; the hand item of unit +0x60 into
              three out slots (four stack words, callee pops 0x10); 0 -> answer 7 at once
    otherwise the unit's random pair at +0x20/+0x24 advances by one full
    64-bit step (lo * 0x6ac690c5 + hi, carried), and when its new low byte
    masked with 0x3f is below 0x20 the answer becomes 8.

The code starts at 7; only a type-1 target's MonStats2 byte +0xb == 2 lifts
it to 8 before the weapon reset can pull it back down, and the random gate
never runs once anything has dropped it (the pair then stays untouched).
skill_start_sound.py registers this address but only hooks it in FUN_004c6140's
flow, so its body never runs there.  Every callee is hooked; no MPQs are read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

FUNC = 0x4C5710
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
TARGET, MON2, WEAPON_CLASS, HAND = 0x4648F0, 0x451FE0, 0x64F460, 0x63C9B0
RAND_MULT = 0x6AC690C5          # the unit random counter's multiplier
RANDOM_THRESHOLD = 0x20         # low byte & 0x3f below this lifts the code to 8
UNIT_SIZE = 0x80                # the fake unit block
LCG_LO, LCG_HI, INV_WORD = 0x20, 0x24, 0x60
MON2_CLASS = 0x99               # the class id a type-1 target carries at +4
CALL_LIMIT = 100_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: the monster-type gate before MonStats2, each of the two byte values
    (2 lifts the code and drops the gate, 1 only drops it), the weapon reset,
    the zero hand stop, the random threshold boundary and the carried high
    word of the counter step."""
    return [
        # No target at all: the pair steps from 3 * multiplier + 0x1234 (low
        # byte 0x83, masked 0x03 below the threshold) and lifts the code to 8.
        {"lo": 3, "hi": 0x1234, "inv": 0x4141, "target": None, "weapon": 0, "hand": 1},
        # A type-0 target: MonStats2 is never read; the pair steps from
        # 5 * multiplier + 0x10047 to a low byte whose masked value sits
        # exactly on the threshold (stays 7).
        {"lo": 5, "hi": 0x10047, "inv": 0x4142, "target_type": 0, "mon2_byte": None,
         "weapon": 0, "hand": 1},
        # A monster target whose MonStats2 byte is 2: the code is 8 and the
        # gate drops, so the pair never steps.
        {"lo": 9, "hi": 8, "inv": 0x4143, "target_type": 1, "mon2_byte": 2,
         "weapon": 0, "hand": 1},
        # Byte 1 drops the gate only: the pair would have stepped but stays.
        {"lo": 7, "hi": 0x11, "inv": 0x4144, "target_type": 1, "mon2_byte": 1,
         "weapon": 0, "hand": 1},
        # Byte 2 lifted the code to 8; a bow class pulls it back to 7 and the
        # gate drops with it.
        {"lo": 6, "hi": 0x22, "inv": 0x4145, "target_type": 1, "mon2_byte": 2,
         "weapon": 0xDEAD0001, "hand": 1},
        # No hand item: answer 7 at once even though the gate is on; with a
        # stop the pair would step from 4 * multiplier + 0x65 to low byte
        # 0x79, which masks to 0x39 and would not have lifted it anyway.
        {"lo": 4, "hi": 0x65, "inv": 0x4146, "target": None, "weapon": 0, "hand": 0},
    ]


def random_case(rng):
    """A random pair, inventory word, target (usually none or a monster),
    MonStats2 byte (rarely one of the two that matter) and the two answers."""
    case = {"lo": rng.getrandbits(32), "hi": rng.getrandbits(32), "inv": rng.getrandbits(32)}
    roll = rng.random()
    if roll < 0.4:
        case["target"] = None
    else:
        case["target_type"] = rng.choice([0, 1, 1, rng.randrange(2, 8)])
        case["mon2_byte"] = rng.choice([0, 1, 2, 2, rng.randrange(3, 256)])
    case["weapon"] = 0 if rng.random() < 0.7 else rng.getrandbits(32) | 1
    case["hand"] = 1 if rng.random() < 0.8 else 0
    return case


class Rig:
    """One emulator; each case builds the unit and target blocks, then calls
    FUN_004c5710 with the unit in EDI.  The four callees log and answer from
    the case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.target_answer = 0
        self.mon2_answer = 0
        self.weapon_answer = 0
        self.hand_answer = 1

        def target_checked(current):
            """FUN_004648f0: ECX the unit, plain RET."""
            self.events.append(("target", current.mu.reg_read(UC_X86_REG_ECX)))
            return self.target_answer

        def mon2_lookup(current):
            """FUN_00451fe0: fastcall ECX a class id, plain RET."""
            self.events.append(("mon2", current.mu.reg_read(UC_X86_REG_ECX)))
            return self.mon2_answer

        def weapon_class(current):
            """FUN_0064f460: the unit pushed as its stack word (ret 4)."""
            self.events.append(("wclass", current.arg(0)))
            return self.weapon_answer

        def hand_lookup(current):
            """FUN_0063c9b0(inventory, &item, &body location, &selected),
            cleaned by the callee (ret 0x10)."""
            self.events.append(("hand", current.arg(0)))
            current.w32(current.arg(1), 0x77)
            current.w32(current.arg(2), 4)
            current.w32(current.arg(3), 1)
            return self.hand_answer

        machine.hook(TARGET, target_checked, 0)
        machine.hook(MON2, mon2_lookup, 0)
        machine.hook(WEAPON_CLASS, weapon_class, 1)
        machine.hook(HAND, hand_lookup, 4)

    def run(self, case):
        machine = self.machine
        require("lo" in case and "hi" in case, "a case needs a random pair")
        del self.events[:]
        unit = machine.put(b"\0" * UNIT_SIZE)
        case["_unit_addr"] = unit
        machine.w32(unit + LCG_LO, case["lo"])
        machine.w32(unit + LCG_HI, case["hi"])
        machine.w32(unit + INV_WORD, case["inv"])
        self.target_answer = 0
        if "target_type" in case:
            target = machine.alloc(8)
            machine.mu.mem_write(target, b"\0" * 8)
            machine.w32(target, case["target_type"])
            machine.w32(target + 4, MON2_CLASS)          # the class id handed to MonStats2
            self.target_answer = target
        if "target_type" in case and case["target_type"] == 1:
            record = machine.alloc(0x20)
            machine.mu.mem_write(record, b"\0" * 0x20)
            machine.w32(record + 0xb, case["mon2_byte"])   # the byte lives at record + 0xb
            self.mon2_answer = record
        self.weapon_answer = case.get("weapon") or 0
        self.hand_answer = case.get("hand", 1)
        ret = machine.call(FUNC, regs={"edi": unit}, limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        return {"events": list(self.events), "eip": eip, "ret": ret & 0xFFFFFFFF,
                "lo": machine.r32(unit + LCG_LO), "hi": machine.r32(unit + LCG_HI)}


def model(case, mutation=None):
    """The events, the answer and the stepped pair game.exe should produce.
    Mutants bend one detail each."""
    lo, hi = case["lo"], case["hi"]
    unit = case["_unit_addr"]
    events = [("target", unit)]
    code, gate = 7, True
    if "target_type" in case:
        read_mon2 = case["target_type"] == 1 or mutation == "mon2_skipped"
        if read_mon2:
            events.append(("mon2", MON2_CLASS))
            byte = case["mon2_byte"]
            if byte == 2 and mutation != "byte_two_no_code_eight":
                code, gate = 8, False
            elif byte == 1 and mutation != "gate_kept_on_byte_one":
                gate = False
    weapon = case.get("weapon") or 0
    events.append(("wclass", unit))
    if weapon != 0 and mutation != "weapon_reset_ignored":
        code, gate = 7, False
    events.append(("hand", case.get("inv") & 0xFFFFFFFF))
    hand_ok = case.get("hand", 1) != 0
    if not hand_ok and mutation != "hand_zero_advances":
        return {"events": events, "code": 7, "lo": lo, "hi": hi}     # the early out answers literal 7
    if gate:
        stepped = lo * RAND_MULT + hi
        if mutation == "high_word_dropped":
            stepped = (lo * RAND_MULT) & 0xFFFFFFFFFFFFFFFF
        threshold = 0x21 if mutation == "threshold_0x21" else RANDOM_THRESHOLD
        new_lo, new_hi = stepped & 0xFFFFFFFF, (stepped >> 32) & 0xFFFFFFFF
        if (new_lo & 0xFF) & 0x3F < threshold:
            code = 8
        if mutation != "counter_not_stored":
            lo, hi = new_lo, new_hi
    return {"events": events, "code": code, "lo": lo, "hi": hi}


MUTATIONS = ("mon2_skipped", "byte_two_no_code_eight", "gate_kept_on_byte_one",
             "weapon_reset_ignored", "hand_zero_advances", "threshold_0x21",
             "high_word_dropped")


def describe(got, want):
    """A short line naming the first difference."""
    for index in range(max(len(got), len(want))):
        left = got[index] if index < len(got) else None
        right = want[index] if index < len(want) else None
        if left != right:
            return f"first difference at event {index}: got={left!r} want={right!r}"
    return ""


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        message = describe(got["events"], want["events"])
        if message:
            return f"case {number} FUN_{FUNC:08x}: {message}"
        for field in ("code", "lo", "hi"):
            got_value = got["ret"] if field == "code" else got[field]
            if got_value != want[field]:
                return (f"case {number} FUN_{FUNC:08x}: {field} got=0x{got_value:x} "
                        f"want=0x{want[field]:x}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} skill_start_event_code ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()