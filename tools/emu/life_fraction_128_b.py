# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a5650 (the packet life-fraction byte, second copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python life_fraction_128_b.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a5650

FUN_005a5650 is the fastcall life fraction the unit packets send (net-packets.md:150,
the +0xb "life / 128" byte of the move broadcast; it has the same instructions
as FUN_005805d0 life_fraction_128 apart from the two calls' displacements,
and its own callers - the S->C 0x67 handler's a5 and three senders). With the
unit in ECX: a null unit answers 0x80 without touching the helpers; otherwise
it reads stat 6 through FUN_00625480 (three stack words, flag 0) and the max
life through FUN_00625d10, both signed-shifted right by 8, and answers 0x80 -
with the max-life answer's upper bytes kept - when that max is below 1 or the
life reaches it, else the signed quotient (life>>8)<<7 / (max>>8). EDI and ESI
are saved across the walk. crush.py hooks it to zero inside its own checks; no
shipped oracle executes this body, so this harness does: it runs the real
function with both helpers hooked and logged and checks the ordered helper
calls with their arguments, the full answer, EDI / ESI restored to their
incoming sentinels and the stack back where it started.

Mutants, each on the model side only: the stat's flag word expected 1; the
max-life call expected first; a null unit expected to ask the stat helper
anyway; the quotient expected (life>>8)<<8 / (max>>8); the capped answers
expected exactly 0x80 with the max answer's upper bytes cleared; EDI expected
clobbered. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x5A5650
STAT_G = 0x625480                   # unit stat value (ECX-free: three stack words), hooked
MAX_LIFE_G = 0x625D10               # unit max life (one stack word), hooked

STAT_ID = 6                         # the life stat
CAP = 0x80                          # what a null, a max under 1 or a full unit answers
M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine and the log of ordered helper calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.life = 0
        self.max_life = 0
        machine.hook(STAT_G, self.stat, 3)
        machine.hook(MAX_LIFE_G, self.max_life_, 1)

    def stat(self, machine):
        self.log.append(("stat", machine.arg(0) & M32, machine.arg(1) & M32, machine.arg(2) & M32))
        return self.life

    def max_life_(self, machine):
        self.log.append(("max_life", machine.arg(0) & M32))
        return self.max_life


def expected_log(case, claim):
    if case["unit"] == 0:
        return [] if claim != "null_unit_asks_stat" else [("stat", 0, STAT_ID, 1 if claim == "stat_flag_one" else 0)]
    entries = [("stat", case["unit"], STAT_ID, 1 if claim == "stat_flag_one" else 0),
               ("max_life", case["unit"])]
    return list(reversed(entries)) if claim == "max_call_first" else entries


def expected_answer(case, claim):
    if case["unit"] == 0:
        return CAP
    life = s32(case["life"]) >> 8
    maximum = s32(case["max_life"]) >> 8
    if maximum < 1 or life >= maximum:
        answer = case["max_life"] & ~0xFF | CAP if claim != "cap_clears_upper_bytes" else CAP
        return answer & M32
    shift = 8 if claim == "quotient_shift_eight" else 7
    numerator = (life << shift) & M32
    numerator = s32(numerator)
    quotient = abs(numerator) // maximum
    return (-quotient if numerator < 0 else quotient) & M32


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    rig.life = case["life"] & M32
    rig.max_life = case["max_life"] & M32
    machine.call(FUNC, ecx=case["unit"], limit=50_000, regs={"EDI": case["edi"], "ESI": case["esi"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want = expected_answer(case, claim)
    got = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
    if got != want:
        problems.append(f"EAX {s32(got):#x}, want {s32(want):#x}")
    for register, key in ((emu.UC_X86_REG_EDI, "edi"), (emu.UC_X86_REG_ESI, "esi")):
        restored = 0 if (claim == "saved_registers_not_restored" and key == "edi") else case[key]
        if (machine.mu.reg_read(register) & M32) != (restored & M32):
            problems.append(f"{key} {s32(machine.mu.reg_read(register)):#x}, want {s32(restored):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(case, claim)
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    return problems


def fixed_cases():
    def case(unit=0x1000, life=256 * 129, max_life=0x20000, edi=0xDEADBEEF, esi=0xABCD1234):
        return {"unit": unit & M32, "life": life & M32, "max_life": max_life & M32,
                "edi": edi & M32, "esi": esi & M32}

    return [
        case(unit=0),                                             # a null unit: 0x80, no helper calls
        case(),                                                   # a hurt unit: the signed fraction
        case(life=256 * 600),                                     # at the max: capped with the max's upper bytes
        case(max_life=0),                                         # a zero max: capped the same way
        case(life=-256 * 5),                                      # negative life: the quotient truncates toward zero
        case(life=0, max_life=0x1FF, edi=M32, esi=M32),           # a zero life against the smallest positive max, all-ones sentinels
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        unit = rng.choice((0, 0, rng.randrange(1, 0x40000000) | 1))
        maximum = rng.choice((0, 1, rng.randrange(-4096, 0x20000)))
        life = rng.choice((rng.randrange(-4096, maximum + 1), rng.randrange(0, 0x40000000)))
        cases.append({
            "unit": unit,
            "life": life & M32,
            "max_life": maximum & M32,
            "edi": (rng.randrange(M32 + 1) | 1),
            "esi": (rng.randrange(M32 + 1) | 1),
        })
    return cases


CLAIMS = ("stat_flag_one", "max_call_first", "null_unit_asks_stat", "quotient_shift_eight",
          "cap_clears_upper_bytes", "saved_registers_not_restored")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} life_fraction_128_b")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()