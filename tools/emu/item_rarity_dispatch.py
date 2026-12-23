# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00556240 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python item_rarity_dispatch.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00556240

A rarity roll over a seed block decides what one drop level pays out. Five stack
arguments (a game word, the two-word seed block and three pass-through dwords),
the level in EDI, `RET 0x14`. The first call caches item_code_to_class("gld ")
into the dword at 0x8846ec behind a flag byte at 0x8846f0; a cached -1 or 0
reports through assert_caller_address and FUN_00408a60, then enters the no-return
tail PUSH -1 / FUN_00681e09 — this oracle answers that tail with scripted values
so the TEST-after-tail control flow becomes observable. Levels above 65 report
line 0x180 and cycle the two report sites; that path does not return and is
checked as a log prefix plus a run that stops on an exhausted script. Otherwise
seed_roll_base (0x472280) rolls one word of the state block mod 100 — it runs
for real on a planted two-word block whose words are compared afterwards — and
the roll meets level-shaped cuts: below 65-level returns the cached class, below
g = (level>>1)+(65-level)+5 calls FUN_00555e70, below t = g+(level>>1)+10+(level&1)
calls FUN_00555fb0, below 100 calls FUN_005560f0, above that reports line 0x1ba.
The three helpers run as hooks recording their register and stack arguments.
Twelve planted model defects are each caught by that run at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x556240
G_FLAG = 0x8846F0                   # the flag byte guarding the cached class
G_CLASS = 0x8846EC                  # the cached "gld" class itself
INIT_CODE = 0x2064_6C67             # "gld " pushed at item_code_to_class
INTERNER = 0x633680                 # item_code_to_class, hooked: answers the script's value
ASSERT_GET = 0x408090               # assert_caller_address: hands back its caller's address
REPORT = 0x408A60                   # the shared reporter; its answer is not read here
FATAL = 0x681E09                    # the no-return tail, answered here with script values
HELPER_A = 0x555E70                 # roll in [esi, g)
HELPER_B = 0x555FB0                 # roll in [g, t)
HELPER_C = 0x5560F0                 # roll in [t, 100)
REPORT_TEXT = 0x6CC837              # the constant each report pushes beside the answer
CALLER_RET = ADDR + 0x3D            # the address assert_caller_address hands back: 0x55627d
LINE_380, LINE_383, LINE_384, LINE_442 = 0x17C, 0x17F, 0x180, 0x1BA
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ESP_OUT = BASE                      # what RET 0x14 leaves after this five-argument call
CALL_LIMIT = 200_000
SEED_HI = 0x9ABC_DEF1               # the high word each state block carries
SENTINEL = 0xA7                     # the byte pattern planted past the two state words

ARG1 = 0xA1A1_A1B1                  # the game word, arg 1; forwarded to the helpers in ECX
ARG3 = 0xA3A3_A3C3                  # pass-through, forwarded as a stack word
ARG4 = 0xA4A4_A4D4                  # pass-through, forwarded as a stack word
ARG5 = 0xA5A5_A5E5                  # pass-through, forwarded only to FUN_005560f0
NO_RETURN_NOTE = "level 65"         # the one fixed case whose call must not return

MUTATIONS = (
    "init_skipped",                 # the first-call cache is neither read nor written
    "zero_class_gate_dropped",      # a cached 0 walks on as if it were normal
    "minus_one_report_wrong_line",  # the -1 site reports another line number
    "level_limit_off_by_one",       # the >65 gate reads 64 instead of 65
    "threshold_parity_dropped",     # t forgets the odd-level +1
    "gate2_uses_one",               # the g comparison reads 1 instead of g
    "gate1_bound_off_by_one",       # the first band ends one roll early
    "helper_a_args_swapped",        # helper A receives its two stack words exchanged
    "helper_c_arity_lost",          # helper C is called with arg5 dropped
    "fatal_zero_goes_to_dispatch",  # a zero tail answer skips the 0x17f block
    "early_return_answers_roll",    # the first band answers the roll instead of the class
    "rng_hi_dropped",               # the state step forgets to add the high word
)

Case = namedtuple("Case", ("index", "level", "flag", "cls_initial", "init_class",
                           "seed_lo", "helpers", "fatal_script", "note"))


def s32(v):
    v &= 0xFFFF_FFFF
    return v - (1 << 32) if v & 0x8000_0000 else v


def rng_step(lo, hi, use_hi=True):
    """The real seed_roll_base step for bound 100 and base 0: new words plus the roll."""
    product = lo * 0x6AC690C5                       # unsigned 32*32 -> 64 bits
    low_sum = (product & 0xFFFF_FFFF) + (hi if use_hi else 0)   # ADD EAX,EDI after MUL
    new_lo = low_sum & 0xFFFF_FFFF
    carry = 1 if low_sum > 0xFFFF_FFFF else 0       # the flag ADC EDX folds in
    new_hi = ((product >> 32) + carry) & 0xFFFF_FFFF
    return new_lo, new_hi, new_lo % 100


def bands(level):
    """The (esi, g, t) cuts the roll meets, from the address arithmetic at 0x5562a9.

    The AND/JNS/DEC/OR/INC decode lands on exactly `level & 1` for any signed
    input, so the parity term in t is simply that bit.
    """
    half = s32(level) >> 1                          # SAR keeps the sign
    esi = s32(0x41 - level)                         # SUB then a signed CMP
    g = (half + esi + 5) & 0xFFFF_FFFF              # LEA EBX,[EAX+ESI+5]
    t = (g + half + 10 + (level & 1)) & 0xFFFF_FFFF  # ECX then LEA EAX,[EBX+ECX]
    return esi, g, t


def pick_seed(level, want_roll):
    """State words whose first real roll is the wanted one; scans from a fixed base."""
    for lo in range(0x1234_5678, 0x1235_6678):
        _, _, roll = rng_step(lo, SEED_HI)
        if roll == want_roll:
            return lo
    raise SystemExit(f"no seed reaches roll {want_roll} for level {level}")


def fixed_cases():
    """Each shape pins one claim, so `--count 1` proves the same ground."""
    cases = []

    def add(level, flag, cls_initial, init_class, roll, fatal_script, note):
        helpers = {"A": 0x1111_0001, "B": 0x2222_0002, "C": 0x3333_0003}
        cases.append(Case(len(cases), level, flag, cls_initial, init_class,
                          pick_seed(level, roll), helpers, fatal_script, note))

    # the first band answers the cached class; an odd flag byte skips the interner
    add(3, 0x81, 0x2B17, 0x2B17, 5, [7], "warm class, roll below the first band")
    # a fresh call fills the cache from item_code_to_class, then rolls below it too
    add(3, 0xFE, 0xC0C0_C0C0, 0x2B17, 9, [7], "flag byte bit0 clear: one interner call")
    # a cached -1 reports line 380; the tail answering nonzero sends it to dispatch,
    # where a small roll returns — of the -1 class, re-read from the global
    add(2, 0x01, 0xFFFF_FFFF, 0x2B17, 60, [3], "cached -1 reports, then returns it")
    # a zero cache reports line 383 and loops once on a zero tail answer
    add(4, 0x01, 0x0000_0000, 0x2B17, 61, [0, 5], "cached 0: one report, one loop")
    # level 65 still walks (the gate reads 0x41 with JLE): half=32, esi=0, so the
    # roll passes the first band at esi=0 and lands below g=37 in helper A
    add(65, 0x01, 0x2B17, 0x2B17, 12, [7], "the boundary level walks: roll under g")
    # level 66 reports line 384; a zero tail answer cycles the two report sites and
    # only an exhausted script stops it
    add(66, 0x01, 0x2B17, 0x2B17, 12, [0] * 8, NO_RETURN_NOTE)
    # level 7 cuts: half=3 esi=58 g=66 t=80 with the odd-level parity inside t
    add(7, 0x01, 0x2B17, 0x2B17, 64, [7], "roll one below g lands in the A band")
    add(7, 0x01, 0x2B17, 0x2B17, 66, [7], "roll equal to g enters the B band")
    add(7, 0x01, 0x2B17, 0x2B17, 79, [7], "roll one below t lands in the B band")
    add(7, 0x01, 0x2B17, 0x2B17, 80, [7], "roll equal to t enters the C band")
    add(7, 0x01, 0x2B17, 0x2B17, 57, [7], "roll one below esi stays in the first band")
    # a negative level runs the arithmetic shift and the signed compares
    add(-2, 0x01, 0x2B17, 0x2B17, 90, [7], "a negative level in the C band")
    return cases


def random_case(rng, index):
    """A random draw from the same pools."""
    level = rng.choice((rng.randrange(-3, 68), rng.randrange(0, 65)))
    flag = rng.choice((0x81, 0xFE, 0x01, 0x5E))
    cls_initial = rng.choice((0x2B17, 0xFFFF_FFFF, 0x0000_0000, rng.randrange(1 << 30)))
    init_class = rng.choice((0x2B17, rng.randrange(1, 0x7FFF_FFFF)))
    helpers = {tag: rng.randrange(1, 1 << 30) for tag in "ABC"}
    fatal_script = [rng.choice((0, 5, 7, 9)) for _ in range(rng.randrange(1, 5))]
    esi, g, t = bands(level)
    target = rng.choice((max(min(esi - 2, 99), 0), max(min(esi, 99), 0),
                        min(max(g % 100, 0), 99), min(max(t % 100, 0), 99), rng.randrange(100)))
    return Case(index, level, flag, cls_initial, init_class, pick_seed(level, target),
                helpers, fatal_script, "random")


class Rig:
    """The hooks and the per-case scripts."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.script = {}
        # the three reporters leave their stack words to the caller's ADD ESP; only
        # the interner and the helpers clean themselves up
        for addr, nstack, tag in ((INTERNER, 1, "INIT"), (ASSERT_GET, 0, "ASSERT"),
                                  (REPORT, 0, "REPORT"), (FATAL, 0, "FATAL"),
                                  (HELPER_A, 3, "A"), (HELPER_B, 3, "B"), (HELPER_C, 4, "C")):
            machine.hook(addr, lambda e, t=tag: self.record(t, e), nstack)

    def record(self, tag, e):
        if tag == "INIT":
            self.log.append(("INIT", e.arg(0)))
            return self.script["init_class"] & 0xFFFF_FFFF
        if tag == "ASSERT":
            self.log.append(("ASSERT", e.arg(0)))
            return CALLER_RET
        if tag == "REPORT":
            self.log.append(("REPORT", e.arg(0), e.arg(1)))
            return 1
        if tag == "FATAL":
            self.log.append(("FATAL", s32(e.arg(0))))
            left = self.script["fatal"]
            if not left:
                raise SystemExit("the fatal script ran out")
            return left.pop(0) & 0xFFFF_FFFF
        stack = [e.arg(i) for i in range({"A": 3, "B": 3, "C": 4}[tag])]
        self.log.append((tag, e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EDX), *stack))
        return self.script["helpers"][tag] & 0xFFFF_FFFF


def plant(machine, case):
    seed = machine.alloc(32)
    machine.mu.mem_write(seed, struct.pack("<II", case.seed_lo, SEED_HI) + bytes((SENTINEL,)) * 24)
    machine.w32(G_CLASS, case.cls_initial)
    machine.mu.mem_write(G_FLAG, bytes((case.flag, 0, 0, 0)))
    return seed


def simulate(case, seed_addr, mutation, model_log):
    """A transcription of the instructions against a copy of the planted memory."""
    log = model_log
    cls = case.cls_initial                      # what [0x8846ec] currently holds
    state = [case.seed_lo, SEED_HI]
    fatal_script = list(case.fatal_script)

    def do_fatal():
        log.append(("FATAL", -1))
        if not fatal_script:
            raise SystemExit("the model ran out of tail answers")
        return fatal_script.pop(0) & 0xFFFF_FFFF

    def report(line):
        log.append(("ASSERT", line))
        log.append(("REPORT", REPORT_TEXT, CALLER_RET))   # arg0 is the last word pushed
        return do_fatal()

    def helper(tag):
        stack = [case.level & 0xFFFF_FFFF, ARG3, ARG4]
        if tag == "C":
            stack.append(ARG5)
        if mutation == "helper_a_args_swapped" and tag == "A":
            stack[1], stack[2] = stack[2], stack[1]
        if mutation == "helper_c_arity_lost" and tag == "C":
            stack.pop()
        log.append((tag, ARG1, seed_addr & 0xFFFF_FFFF, *stack))
        return case.helpers[tag] & 0xFFFF_FFFF

    if (case.flag & 1) == 0 and mutation != "init_skipped":   # the first call caches "gld"
        log.append(("INIT", INIT_CODE))
        cls = case.init_class & 0xFFFF_FFFF

    eax = cls
    phase, value = None, None
    if s32(eax) == -1:
        r = report(LINE_380 if mutation != "minus_one_report_wrong_line" else 0x17D)
        phase, value = "test", r                              # the TEST at 0x556292
    elif eax == 0 and mutation != "zero_class_gate_dropped":
        r = report(LINE_383)                                  # the fall-through with a zero cache
        phase, value = "test", r
    else:
        phase = "dispatch"

    rounds = 0
    while True:
        rounds += 1
        if rounds > 200:
            raise SystemExit("the model ran more than 200 rounds")
        if phase == "test":
            if value != 0 and mutation != "fatal_zero_goes_to_dispatch":
                phase = "dispatch"
            else:
                r = report(LINE_383)                          # the 0x17f block, again
                phase, value = ("dispatch", None) if mutation == "fatal_zero_goes_to_dispatch" \
                    else ("test", r)
            continue

        level = case.level
        over_level = s32(level) > 65              # CMP EDI,0x41 / JLE: 65 still walks
        if mutation == "level_limit_off_by_one":
            over_level = s32(level) > 64
        if over_level:
            r = report(LINE_384)
            phase, value = "test", r
            continue

        esi, g, t = bands(level)
        if mutation == "gate1_bound_off_by_one":
            esi = s32(esi - 1)
        if mutation == "threshold_parity_dropped":
            t = (t - (level & 1)) & 0xFFFF_FFFF
        state[0], state[1], roll = rng_step(state[0], state[1],
                                            use_hi=mutation != "rng_hi_dropped")
        if roll < esi:
            return {"eax": (roll if mutation == "early_return_answers_roll" else cls),
                    "state": state}

        second = roll >= (1 if mutation == "gate2_uses_one" else g)
        if not second:
            return {"eax": helper("A"), "state": state}
        if roll < t:
            return {"eax": helper("B"), "state": state}
        if roll < 100:
            return {"eax": helper("C"), "state": state}
        r = report(LINE_442)
        phase, value = "test", r


def check(number, machine, rig, case, mutation):
    """Plant, run the real code and demand agreement."""
    seed = plant(machine, case)
    rig.log.clear()
    rig.script = {"init_class": case.init_class, "fatal": list(case.fatal_script),
                  "helpers": case.helpers}

    model_log, want, ran_out_model = [], None, False
    try:
        want = simulate(case, seed, mutation, model_log)
    except SystemExit as err:
        if "ran out" not in str(err):
            raise
        ran_out_model = True

    ran_out_real = False
    try:
        machine.call(ADDR, ARG1, seed, ARG3, ARG4, ARG5,
                     regs={"edi": case.level & 0xFFFF_FFFF}, limit=CALL_LIMIT)
    except SystemExit as err:
        if "fatal script ran out" not in str(err):
            raise SystemExit(f"case {number}: stopped for the wrong reason: {err}") from None
        ran_out_real = True

    if ran_out_real != ran_out_model:
        raise SystemExit(f"case {number}: model ran out={ran_out_model}, run ran out={ran_out_real}")
    for entry, line in zip(model_log, rig.log, strict=False):   # lengths compared below
        want_t = tuple(v & 0xFFFF_FFFF if isinstance(v, int) else v for v in entry)
        got_t = tuple(v & 0xFFFF_FFFF if isinstance(v, int) else v for v in line)
        if want_t != got_t:
            raise SystemExit(f"case {number}: log is {got_t!r}, want {want_t!r}")
    if len(rig.log) != len(model_log):
        raise SystemExit(f"case {number}: {len(rig.log)} logged calls, want {len(model_log)}")
    if not ran_out_real:
        for offset in range(2):
            got = machine.r32(seed + 4 * offset)
            if got != want["state"][offset]:
                raise SystemExit(f"case {number}: seed word {offset} is {got:#x}, "
                                 f"want {want['state'][offset]:#x}")
    for i in range(2, 8):
        if machine.read(seed + 4 * i, 4) != bytes((SENTINEL,)) * 4:
            raise SystemExit(f"case {number}: the sentinel at seed+{4 * i:#x} moved")
    if (machine.r32(G_FLAG) & 1) != 1:
        raise SystemExit(f"case {number}: the flag dword lost bit 0")
    if not ran_out_real:
        got_eax = machine.mu.reg_read(UC_X86_REG_EAX)
        want_eax = want["eax"] & 0xFFFF_FFFF
        if got_eax != want_eax:
            raise SystemExit(f"case {number}: final EAX is {got_eax:#x}, want {want_eax:#x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != ESP_OUT:
            raise SystemExit(f"case {number}: final ESP is {esp:#x}, want {ESP_OUT:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases run regardless)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe), real=(0x472280,))    # seed_roll_base runs for real
    rig = Rig(machine)
    cases = fixed_cases()
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(rng, len(cases)))

    for number, case in enumerate(cases):
        check(number, machine, rig, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (item_rarity_dispatch)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, machine, rig, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()