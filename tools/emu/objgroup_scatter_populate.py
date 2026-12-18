# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00551c00 (objgroup_scatter_populate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python objgroup_scatter_populate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00551c00

FUN_00551c00 (`0x551c00..0x551feb`) is PopulateFn 5 of the table at 0x731d00 that
objects.md:609 tabulates. It takes ECX and EDX in registers plus three stack words
(`ret 0xc`): a param byte, the objects.txt row index and a probability word. The
call shape is the one object_row_populate.py records for FUN_00552840: ECX and EDX
as they came in, then the objgroup entry's param byte, the row index and the
probability (0x64 from FUN_00552840).

What the function does, read from its disassembly on 2026-12-14:

- objects_row (0x640e90) turns the row index into the record; a param byte above
  0x80 takes internal error 0x9d7.
- The object seed's block comes from FUN_00546fa0(ECX, EDX); the first inline step
  of that LCG (low * 0x6ac690c5 + high, seed_rand_below's own step) modulo 100 has
  to land at or under the probability word, or the answer is 0.
- FUN_00619730(room in EDX, a local rect on the stack) writes the room's four
  words: x start, y start, width, height. The tries are
  `(((height * width) >> 7) * param) >> 8`, the round count twice that and the step
  budget four times it; a count at or below 0 answers 0.
- Each round takes a spot `rect + (rand(width), rand(height))` and asks
  FUN_005502f0 (the fits check objgroups.cpp:282 ports) about it with the record's
  words at +0xd0 and +0xd4 as its two sizes. A round whose check is not 1 lowers
  the round count only.
- A row index other than 46 first draws an entry of the table at 0x731d64
  (count dword at 0x731d90) inline before the spot and the fit check. After a
  successful fit, the current id is compared with 46: any id other than 46 draws
  a second table entry through seed_rand_below (0x45c3e0). Row index 46 keeps
  the literal id 46 and skips both draws.
- FUN_00555230 (the maker, type 2 for an object) is called at the spot with
  x, y, the incoming ECX, the room, 1, 0, 0; its first answer is dropped.
- Then a chain: while `rand(chain >> 1)` is 0 the spot walks up to
  `max(budget, 4)` steps of `(byte record+0x162) * dir[step & 7]` on x and the same
  on y through 0x731b9c, stopping on a spot the fits check takes; a non-zero
  make there updates the result, and eight successful walk makes end the call
  (the initial make does not count toward the cap).

The oracle hooks the six callees, seeds the table at 0x731d64, its count at
0x731d90 and the two direction tables at 0x731b7c / 0x731b9c, and compares the
answer, the ordered log of the six callees with their arguments and the two seed
words left behind. `--mutation-check` plants defects in the model and requires
each to be caught.
"""
import argparse
import hashlib
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x551C00

ROW_FN = 0x640E90            # objects_row(index): stdcall, the callee pops the index
SEED_FN = 0x546FA0           # (ECX, EDX) -> the object seed's {low, high} block
RECT_FN = 0x619730           # (stack room, &rect): four words, the callee pops
FITS_FN = 0x5502F0           # (stack room, size_x, size_y; EAX &rect, ESI &{x, y})
MAKE_FN = 0x555230           # (ECX type, EDX id; stack x, y, param, room, 1, 0, 0)
RAND_FN = 0x45C3E0           # seed_rand_below(ECX seed, EDX n)

TABLE = 0x731D64             # the object ids this function scatters
COUNT = 0x731D90             # how many of them are in play
DIR_X = 0x731B7C             # eight x steps, one per direction
DIR_Y = 0x731B9C             # the matching eight y steps

ROW_SIZE = 0x1C0
OFF_SIZE_X = 0xD0
OFF_SIZE_Y = 0xD4
OFF_STEP_X = 0x162
OFF_STEP_Y = 0x163
TABLE_WORDS = 16
TABLE_COUNT_INDEX = (COUNT - TABLE) // 4   # COUNT overlaps the twelfth table word
MULT = 0x6AC690C5
M32 = 0xFFFF_FFFF
KEEP64 = 0xFFFF_FFFF_FFFF_FFFF
SAME_ID = 0x2E               # the row index whose id is kept instead of drawn
MAX_PARAM = 0x80             # the param byte's bound (internal error 0x9d7 above it)
MADE_CAP = 8
WALK_FLOOR = 4
DIR_MASK = 7
CALL_LIMIT = 4_000_000
MUTANT_CASES = 400

CLAIMS = (
    "gate_dropped",
    "gate_compare_reversed",
    "gate_word_not_masked",
    "rect_words_swapped",
    "spot_base_dropped",
    "count_product_wrong",
    "count_param_dropped",
    "walk_count_wrong",
    "budget_wrong",
    "table_lookup_dropped",
    "table_index_off",
    "table_count_off_by_one",
    "same_id_looks_up",
    "second_lookup_inline",
    "fits_answer_dropped",
    "fits_failure_walks",
    "make_args_swapped",
    "make_type_wrong",
    "first_make_kept",
    "retry_bound_wrong",
    "retry_stop_dropped",
    "walk_limit_extra",
    "dir_mask_wrong",
    "walk_axes_swapped",
    "walk_steps_swapped",
    "made_cap_off",
    "made_cap_off_by_one",
    "chain_step_wrong",
    "tail_budget_kept",
    "tail_walk_kept",
)


class CaseFailure(Exception):
    """One case disagrees with the model."""


def s32(value):
    """The signed reading of a 32-bit word."""
    value &= M32
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


def u32(value):
    """The 32-bit word a register or a memory slot holds."""
    return value & M32


class Model:
    """The function as a model: the seed's two words, the callee log, the answer."""

    def __init__(self, cfg, claim=None):
        self.cfg = cfg
        self.claim = claim
        self.log = []
        self.counters = {"fits": 0, "make": 0, "rand": 0}
        self.low, self.high = cfg["seed"]

    def draw(self):
        """One step of the object seed's LCG; the new low word."""
        new = (self.low * MULT + self.high) & KEEP64
        self.low = new & M32
        self.high = (new >> 32) & M32
        return self.low

    def below(self, raw):
        """seed_rand_below's inline shape: 0 for n <= 0, a mask on a power of two."""
        count = s32(raw)
        if count <= 0:
            return 0
        count &= M32
        if count & (count - 1) == 0:
            return self.draw() & (count - 1)
        return self.draw() % count

    def answer(self, key):
        answers = self.cfg[key]
        value = answers[min(self.counters[key], len(answers) - 1)]
        self.counters[key] += 1
        return value

    def fits(self, x, y):
        cfg = self.cfg
        self.log.append(("fits", cfg["room"], cfg["size_x"], cfg["size_y"], u32(x), u32(y)))
        return self.answer("fits")

    def make(self, object_id, x, y):
        cfg = self.cfg
        kind = 3 if self.claim == "make_type_wrong" else 2
        if self.claim == "make_args_swapped":
            x, y = y, x
        self.log.append(("make", kind, u32(object_id), u32(x), u32(y), cfg["ecx"], cfg["room"], 1, 0, 0))
        return self.answer("make")

    def table_id(self, index):
        entries = list(self.cfg["entries"])
        entries[TABLE_COUNT_INDEX] = self.cfg["count"]
        if self.claim == "table_index_off":
            index = (index + 1) % len(entries)
        return entries[index]

    def run(self):
        cfg = self.cfg
        claim = self.claim
        self.log.append(("row", cfg["row_index"]))
        self.log.append(("seed", cfg["ecx"], cfg["room"]))
        prob = cfg["prob"] & (M32 if claim == "gate_word_not_masked" else 0xFFFF)
        roll = self.draw() % 100
        if claim == "gate_compare_reversed":
            stopped = roll >= prob
        elif claim == "gate_dropped":
            stopped = False
        else:
            stopped = roll > prob
        if stopped:
            return 0
        self.log.append(("rect", cfg["room"]))
        if claim == "rect_words_swapped":
            x_start, y_start, width, height = cfg["rect"][1], cfg["rect"][0], cfg["rect"][2], cfg["rect"][3]
        else:
            x_start, y_start, width, height = cfg["rect"]
        product = width * width if claim == "count_product_wrong" else height * width
        param = 0 if claim == "count_param_dropped" else cfg["param"]
        tries = s32(((s32(product) >> 7) * param) >> 8)
        walk = tries if claim == "walk_count_wrong" else tries * 2
        budget = tries if claim == "budget_wrong" else tries * 4
        if tries <= 0:
            return 0
        rounds = u32(walk)
        left = budget
        result = 0
        made = 0
        while True:
            if s32(rounds) <= 0:
                break
            object_id = cfg["row_index"]
            if object_id != SAME_ID or claim == "same_id_looks_up":
                if claim == "table_lookup_dropped":
                    pass
                else:
                    bound = u32(s32(cfg["count"]) - 1) if claim == "table_count_off_by_one" else cfg["count"]
                    index = self.below(bound)
                    object_id = self.table_id(index)
            spread_x = self.below(width) if s32(width) > 0 else 0
            spread_y = self.below(height) if s32(height) > 0 else 0
            spot_x = u32(spread_x if claim == "spot_base_dropped" else x_start + spread_x)
            spot_y = u32(y_start + spread_y)
            taken = self.fits(spot_x, spot_y)
            if taken != 1 and claim != "fits_answer_dropped":
                if claim == "fits_failure_walks":
                    left = u32(s32(left) - 4)
                rounds = u32(s32(rounds) - 1)
                if s32(tries) > 0:
                    continue
                break
            if object_id != SAME_ID or claim == "same_id_looks_up":
                if claim == "table_lookup_dropped":
                    pass
                elif claim == "second_lookup_inline":
                    object_id = self.table_id(self.below(cfg["count"]))
                else:
                    self.log.append(("rand", cfg["seed_block"], cfg["count"]))
                    self.draw()
                    object_id = self.table_id(self.answer("rand"))
            first = self.make(object_id, spot_x, spot_y)
            result = first if claim == "first_make_kept" else 0
            chain = 1
            step = 1
            spot = (spot_x, spot_y)
            while True:
                bound = (s32(chain) + 1) >> 1 if claim == "retry_bound_wrong" else s32(chain) >> 1
                if bound > 0 and self.below(bound) != 0 and claim != "retry_stop_dropped":
                    break
                if step == 0:
                    break
                step = 0
                done = 0
                floor = WALK_FLOOR + (WALK_FLOOR if claim == "walk_limit_extra" else 0)
                limit = max(s32(left), floor)
                while done < limit:
                    direction = self.draw() & (3 if claim == "dir_mask_wrong" else DIR_MASK)
                    if claim == "walk_axes_swapped":
                        first_step, second_step = cfg["dir_y"][direction], cfg["dir_x"][direction]
                    else:
                        first_step, second_step = cfg["dir_x"][direction], cfg["dir_y"][direction]
                    if claim == "walk_steps_swapped":
                        step_x, step_y = cfg["step_y"], cfg["step_x"]
                    else:
                        step_x, step_y = cfg["step_x"], cfg["step_y"]
                    spot = (u32(spot[0] + u32(step_x * first_step)), u32(spot[1] + u32(step_y * second_step)))
                    step = self.fits(spot[0], spot[1])
                    done = u32(done + 1)
                    if step != 0:
                        break
                if step == 0:
                    continue
                result = self.make(object_id, spot[0], spot[1])
                if result != 0:
                    cap = MADE_CAP + 1 if claim == "made_cap_off_by_one" else MADE_CAP
                    if claim != "made_cap_off":
                        made = u32(s32(made) + 1)
                        if s32(made) >= cap:
                            return result
                chain = u32(s32(chain) + 2) if claim == "chain_step_wrong" else u32(s32(chain) + 1)
            if claim != "tail_budget_kept":
                left = u32(s32(left) - 4)
            if claim != "tail_walk_kept":
                tries = u32(s32(tries) - 1)
            rounds = u32(s32(rounds) - 1)
            if s32(tries) > 0:
                continue
            break
        return u32(result)


class Rig:
    """One emulator per case; the six callees record what reached them."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.counters = {"fits": 0, "make": 0, "rand": 0}
        self.cfg = None
        self.machine.hook(ROW_FN, self.on_row, 1)
        self.machine.hook(SEED_FN, self.on_seed, 0)
        self.machine.hook(RECT_FN, self.on_rect, 2)
        self.machine.hook(FITS_FN, self.on_fits, 3)
        self.machine.hook(MAKE_FN, self.on_make, 7)
        self.machine.hook(RAND_FN, self.on_rand, 0)

    def reg(self, name):
        return self.machine.mu.reg_read(getattr(U, "UC_X86_REG_" + name)) & M32

    def answer(self, key):
        answers = self.cfg[key]
        value = answers[min(self.counters[key], len(answers) - 1)]
        self.counters[key] += 1
        return value

    def on_row(self, machine):
        self.log.append(("row", machine.arg(0)))
        return self.cfg["row_block"]

    def on_seed(self, machine):
        self.log.append(("seed", self.reg("ECX"), self.reg("EDX")))
        return self.cfg["seed_block"]

    def on_rect(self, machine):
        out = machine.arg(1)
        for offset, value in enumerate(self.cfg["rect"]):
            machine.w32(out + 4 * offset, value)
        self.log.append(("rect", machine.arg(0)))
        return 0

    def on_fits(self, machine):
        spot = self.reg("ESI")
        self.log.append(("fits", machine.arg(0), machine.arg(1), machine.arg(2),
                         machine.r32(spot), machine.r32(spot + 4)))
        return self.answer("fits")

    def on_make(self, machine):
        self.log.append(("make", self.reg("ECX"), self.reg("EDX"),
                         *(machine.arg(index) for index in range(7))))
        return self.answer("make")

    def on_rand(self, machine):
        block = self.reg("ECX")
        new = (machine.r32(block) * MULT + machine.r32(block + 4)) & KEEP64
        machine.w32(block, new & M32)
        machine.w32(block + 4, (new >> 32) & M32)
        self.log.append(("rand", block, self.reg("EDX")))
        return self.answer("rand")


def make_case(machine, rng):
    """One case's inputs: the three words, the seed, the rect, the tables, the answers."""
    cfg = {}
    cfg["ecx"] = rng.getrandbits(32)
    cfg["room"] = rng.choice((machine.alloc(0x20), 0x0041_0000, 0xDEAD_BEEF, 0x1234_5678))
    cfg["param"] = rng.randrange(MAX_PARAM + 1) if rng.random() < 0.25 else rng.choice((100, 128, 120, 64))
    cfg["row_index"] = rng.choice((0, 1, 3, 46, 46, 369, rng.randrange(0x400)))
    cfg["prob"] = rng.randrange(99, 1 << 32) if rng.random() < 0.75 else rng.choice((0, 1, 50, 99, 0xFFFF))
    if cfg["prob"] == 0xFFFF:
        cfg["prob"] = 0x10000   # high word set, low word zero: catches the 16-bit gate mask
    cfg["seed"] = (rng.getrandbits(32), rng.getrandbits(32))
    def side():
        return rng.choice((-4, 0, 1, 20, 20, 40, 40, 64, 96)) if rng.random() < 0.8 else rng.randrange(-4, 97)

    cfg["rect"] = (rng.choice((-64, -1, 0, 8, 120, 250)), rng.choice((-64, -1, 0, 8, 120, 250)), side(), side())
    cfg["entries"] = [rng.randrange(1, 0x200) for _ in range(TABLE_WORDS)]
    cfg["count"] = rng.choice((0, 1, 2, 3, 4, 5, 8, 11, 16, M32))
    cfg["dir_x"] = [rng.choice((0, 1, 2, M32, M32 - 1, 0x10)) for _ in range(8)]
    cfg["dir_y"] = [rng.choice((0, 1, 2, M32, M32 - 1, 0x10)) for _ in range(8)]
    cfg["size_x"] = rng.choice((0, 1, 2, 3, 5, 0x40))
    cfg["size_y"] = rng.choice((0, 1, 2, 3, 5, 0x40))
    cfg["step_x"] = rng.randrange(0x100)
    cfg["step_y"] = rng.randrange(0x100)
    cfg["fits"] = [rng.choice((0, 0, 1, 1, 2)) for _ in range(rng.randrange(4, 60))]
    cfg["make"] = [rng.choice((0, 0, 1, 1, 2, M32)) for _ in range(rng.randrange(2, 40))]
    span = cfg["count"] if 0 < cfg["count"] <= TABLE_WORDS else 1
    cfg["rand"] = [rng.randrange(0, span) for _ in range(rng.randrange(1, 30))]
    cfg["row_block"] = machine.alloc(ROW_SIZE)
    cfg["seed_block"] = machine.alloc(8)
    return cfg


def seed_memory(machine, cfg):
    """Write the case's tables, record and seed into the machine."""
    for index, value in enumerate(cfg["entries"]):
        machine.w32(TABLE + 4 * index, value)
    machine.w32(COUNT, cfg["count"])
    for index, value in enumerate(cfg["dir_x"]):
        machine.w32(DIR_X + 4 * index, value)
    for index, value in enumerate(cfg["dir_y"]):
        machine.w32(DIR_Y + 4 * index, value)
    row = cfg["row_block"]
    machine.mu.mem_write(row, bytes(((i * 29 + 7) & 0x7E) | 0x81 for i in range(ROW_SIZE)))
    machine.w32(row + OFF_SIZE_X, cfg["size_x"])
    machine.w32(row + OFF_SIZE_Y, cfg["size_y"])
    machine.mu.mem_write(row + OFF_STEP_X, bytes((cfg["step_x"], cfg["step_y"])))
    machine.w32(cfg["seed_block"], cfg["seed"][0])
    machine.w32(cfg["seed_block"] + 4, cfg["seed"][1])


def verify(rig, cfg, stack_top, claim=None):
    """One case: run the function, then compare the answer, the log and the seed."""
    want = Model(cfg, claim)
    want_log = want.run()
    rig.cfg = cfg
    rig.log = []
    rig.counters = {"fits": 0, "make": 0, "rand": 0}
    seed_memory(rig.machine, cfg)
    got = rig.machine.call(FUNC, cfg["param"], cfg["row_index"], cfg["prob"],
                           ecx=cfg["ecx"], edx=cfg["room"], limit=CALL_LIMIT)
    if rig.machine.mu.reg_read(U.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return within the budget")
    esp = rig.machine.mu.reg_read(U.UC_X86_REG_ESP)
    if esp != stack_top:
        raise CaseFailure(f"ESP is {esp:08x} (want {stack_top:08x})")
    if rig.log != want.log:
        index = next((k for k in range(max(len(rig.log), len(want.log)))
                      if rig.log[k:k + 1] != want.log[k:k + 1]), 0)
        raise CaseFailure(f"the callee log differs at entry {index}:\n"
                          f"  got  {rig.log[index] if index < len(rig.log) else 'nothing'}\n"
                          f"  want {want.log[index] if index < len(want.log) else 'nothing'}")
    if got != want_log:
        raise CaseFailure(f"the answer is {got:08x} (want {want_log:08x})")
    seed = (rig.machine.r32(cfg["seed_block"]), rig.machine.r32(cfg["seed_block"] + 4))
    if seed != (want.low, want.high):
        raise CaseFailure(f"the seed is ({seed[0]:08x}, {seed[1]:08x}) "
                          f"(want ({want.low:08x}, {want.high:08x}))")
    return None


def sweep(rig, seed, count, claim=None):
    stack_top = emu.STACK + emu.STACK_SIZE - 0x1000
    for number in range(count):
        cfg = make_case(rig.machine, random.Random(seed + number))
        try:
            verify(rig, cfg, stack_top, claim)
        except CaseFailure as error:
            return f"case {number} (seed {seed + number}): {error}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=64)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = sweep(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases of the object scatter populate FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = sweep(rig, args.seed + 9000, MUTANT_CASES, claim)
            if not caught:
                raise SystemExit(f"mutant FUN_{FUNC:08x}.{claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()