# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00509670 of game.exe 1.14d, the Glide open's texture-memory shares, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python video_texture_shares.py --exe <game.exe> [--mutation-check]

# gaps-runs: 00509670

`FUN_00509670` (`0x509670..0x509a68`, 1016 bytes, Src/glCore.cpp; disassembled with
`Disasm 0x509670 0x509a68` and `DecompileAt`, 2026-12-14) takes no argument and
returns 1, or 0 after logging the card's video-memory message.

The body, in order:

  - three texture-cache slot sizes come from the grGet(0x24) alignment `DAT_0087efbc`:
    0x10000, 0x4000 and 0x1000, each replaced by `(alignment - 1 | mask) + 1` when
    that value sets the matching bit 0x10000 / 0x4000 / 0x1000 (0x50967f..0x5096cd);
  - one pass per TMU (`DAT_0087efb4`) stores `grTexMinAddress` at `0x87eaa4[i]` and
    `grTexMaxAddress` at `0x87eae4[i]`, adding each high minus low to a running sum;
  - the sum as a float, with 2^32 added when it is negative, below 3670016.0 logs
    "Doesn't have enough video memory (3.5 MB) to adequately run Diablo II!" and
    returns 0 (0x50971b..0x509748);
  - with `DAT_0087efe8` clear, and only at 800x600, `FUN_0050dfe0` answers the video
    area above the first TMU's low address and three caches follow: 50 % and 75 % of
    what is left plus the top address (0x5099c9, one TMU) or 50 %, the top and then
    TMU 1 (0x50994a, two or more);
  - with `DAT_0087efe8` set, `FUN_0050b860` answers the free space, the floor cache
    `FUN_0050f320` takes three quarters of the rest with a floor of 0x1ccccc (two or
    more TMUs) or half with a 3 MB ceiling (one), the subtile cache `FUN_0050ed90`
    takes a quarter with a 1 MB ceiling, then the three caches at 25 % (0x19/0x64),
    65 % and the top of the selected TMU (0x50985e);
  - each cache call chains: EDX carries the previous call's answer, and the stats
    record at `0x7c90c8` reads the cache's own size field after the call;
  - `FUN_0050b7b0`, then `FUN_00604a30` with the callback `0x50fcb0`, and 1.

The claim, per case: the return value, the five stats dwords the function writes
(`0x7c90c8`, `+0xc`, `+0x18..+0x20`), the four per-TMU address pairs it leaves behind
and the ordered log of the hooked callees with the registers and stack arguments they
are handed. `--mutation-check` plants one defect at a time in the model and requires
each to fail.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x509670
TMU = 0x87EFB4                   # the grGet(0x13) TMU count
ALIGN = 0x87EFBC                 # the grGet(0x24) texture alignment
MULTI = 0x87EFE8                 # set for the 640x480 modes
WIDTH = 0x7C9138
HEIGHT = 0x7C913C
LOW = 0x87EAA4                   # the four per-TMU low addresses
HIGH = 0x87EAE4                  # the four per-TMU high addresses
MIN_CALL = 0x87EB24              # the pointer slot holding grTexMinAddress
MAX_CALL = 0x87EB44              # the pointer slot holding grTexMaxAddress
FLOOR_OBJ = 0x87EB68
SUBTILE_OBJ = 0x87EB48
CACHE_OBJ = (0x87F068, 0x87F088, 0x87F0A8)
CACHE_SIZE = (0x87F06C, 0x87F08C, 0x87F0AC)   # each cache's own size field
VIDEO_AREA = 0x50DFE0            # ECX the low address: the video area above it
FREE_SPACE = 0x50B860            # ECX the low address: the free space above it
CREATE_FLOOR = 0x50F320          # (parent, slot size, top)
CREATE_SUBTILE = 0x50ED90        # (parent, slot size, top)
CREATE_CACHE = 0x50E890          # (parent, slot size, top)
VIDEO_DONE = 0x50B7B0
REGISTER = 0x604A30              # ECX-less: the callback it runs at shutdown
CALLBACK = 0x50FCB0
STATS = (0x7C90C8, 0x7C90D4, 0x7C90E0, 0x7C90E4, 0x7C90E8)
MESSAGE = "\t\tDoesn't have enough video memory (3.5 MB) to adequately run Diablo II!\n"
MAGIC = 0x51EB851F               # the compiler's divide by 100
PRESET = 0x5A5A5A5A              # what the address pairs and the stats hold before
TMU_SLOTS = 4
CALL_LIMIT = 400_000


class CaseFailure(Exception):
    pass


def reg(machine, name):
    return machine.mu.reg_read(name) & 0xFFFFFFFF


def thirds(value):
    """The compiler's `(value * 25) / 100`, as the multiply and shift do it."""
    return ((value & 0xFFFFFFFF) * MAGIC >> 37) & 0xFFFFFFFF


def model(cfg, claim=None):
    """(return value, the five stats dwords, the ordered callee log)."""
    log = []
    stats = list(cfg["stats"])
    low, high = list(cfg["low"]), list(cfg["high"])
    x = (cfg["align"] - 1) & 0xFFFFFFFF
    slot = [0x10000, 0x4000, 0x1000]
    for bit, index in ((0x10000, 0), (0x4000, 1), (0x1000, 2)):
        if x & bit and claim != "slot_bit_ignored":
            slot[index] = (x | bit) if claim == "slot_plus_one_dropped" else (x | bit) + 1
    total = 0
    for index in range(max(cfg["tmu"], 0)):
        if index >= TMU_SLOTS:
            break
        if claim == "sum_first_tmu" and index:
            break
        low[index] = cfg["min_answers"][index]
        high[index] = (low[index] + cfg["span"]) & 0xFFFFFFFF
        log.append(("min", index))
        log.append(("max", index))
        total = (total + high[index] - low[index]) & 0xFFFFFFFF
    signed = total - 4294967296 if total & 0x80000000 else total
    memory = float(signed)
    if signed < 0 and claim != "wrap_dropped":
        memory += 4294967296.0
    limit = 3670017.0 if claim == "threshold_off_by_one" else 3670016.0
    if memory < limit:
        log.append(("log", MESSAGE))
        return (1 if claim == "log_returns_one" else 0), stats, log, low, high

    step = {"cache": 0, "floor": 0, "subtile": 0}

    def cache(which, parent, size, top):
        """One FUN_0050e890: the log entry, the answer, and the size field it leaves."""
        log.append(("cache", CACHE_OBJ[which], parent, top, size))
        index = step["cache"]
        step["cache"] += 1
        return cfg["cache_answers"][index % len(cfg["cache_answers"])], cfg["fields"][index % len(cfg["fields"])]

    def floor_cache(parent, size, top):
        log.append(("floor", FLOOR_OBJ, parent, top, size))
        index = step["floor"]
        step["floor"] += 1
        return cfg["floor_answers"][index % len(cfg["floor_answers"])]

    def subtile_cache(parent, size, top):
        log.append(("subtile", SUBTILE_OBJ, parent, top, size))
        index = step["subtile"]
        step["subtile"] += 1
        return cfg["subtile_answers"][index % len(cfg["subtile_answers"])]

    multi = cfg["multi"]
    if claim == "multi_inverted":
        multi = 0 if multi else 1
    if multi == 0:
        if cfg["mode"] == (800, 600) or claim == "size_check_dropped":
            base = low[0]
            log.append(("area", base))
            base = (base + cfg["area_answer"]) & 0xFFFFFFFF
            left = (high[0] - base) & 0xFFFFFFFF
            if cfg["tmu"] > 1:
                end = (thirds(left * 50) + base) & 0xFFFFFFFF
                second, field = cache(1, base, slot[1], end)
                stats[3] = (field * slot[1]) & 0xFFFFFFFF
                _, field = cache(2, second, slot[2], high[0])
                stats[4] = (field * slot[2]) & 0xFFFFFFFF
                first, field = cache(0, low[1], slot[0], high[1])
                stats[2] = (field * slot[0]) & 0xFFFFFFFF
            else:
                end = (thirds(left * 50) + base) & 0xFFFFFFFF
                first, field = cache(0, base, slot[0], end)
                stats[2] = (field * slot[0]) & 0xFFFFFFFF
                end = (thirds(left * 75) + base) & 0xFFFFFFFF
                second, field = cache(1, first, slot[1], end)
                stats[3] = (field * slot[1]) & 0xFFFFFFFF
                _, field = cache(2, second, slot[2], high[0])
                stats[4] = (field * slot[2]) & 0xFFFFFFFF
    else:
        y = (cfg["align"] - 1) & 0xFFFFFFFF
        small = 0x400
        big = 0x8000
        if y & 0x400:
            small = (y | 0x400) + 1
        if y & 0x8000:
            big = (y | 0x8000) + 1
        base = low[0]
        log.append(("space", base))
        base = (base + cfg["space_answer"]) & 0xFFFFFFFF
        left = (high[0] - base) & 0xFFFFFFFF
        if cfg["tmu"] > 1:
            share = ((left * 3) & 0xFFFFFFFF) >> 2
            if share < 0x1CCCCC and claim != "floor_clamp_min_dropped":
                share = 0x1CCCCC
            stats[0] = share
            end = (share + base) & 0xFFFFFFFF
            parent = floor_cache(base, big, end)
            stats[1] = (high[0] - parent) & 0xFFFFFFFF
            parent = subtile_cache(parent, small, high[0])
        else:
            half = left >> 1
            if half >= 0x300000 and claim != "floor_clamp_max_dropped":
                half = 0x300000
            quarter = left >> 2
            if quarter >= 0x100000 and claim != "subtile_clamp_dropped":
                quarter = 0x100000
            stats[0] = half
            end = (half + base) & 0xFFFFFFFF
            parent = floor_cache(base, big, end)
            stats[1] = quarter
            parent = subtile_cache(parent, small, (quarter + parent) & 0xFFFFFFFF)
        index = 1 if cfg["tmu"] > 1 else 0
        if claim == "tmu_index_zero":
            index = 0
        if cfg["tmu"] > 1 and claim != "tail_parent_always_subtile":
            parent = low[1]
        top = high[index]
        left = (top - parent) & 0xFFFFFFFF
        end = (thirds(left * 25) + parent) & 0xFFFFFFFF
        first, field = cache(0, parent, slot[0], end)
        stats[2] = (field * slot[0]) & 0xFFFFFFFF
        end = (thirds((left << 6) + left) + parent) & 0xFFFFFFFF
        second, field = cache(1, first, slot[1], end)
        stats[3] = (field * slot[1]) & 0xFFFFFFFF
        _, field = cache(2, second, slot[2], top)
        stats[4] = (field * slot[2]) & 0xFFFFFFFF
    if claim == "stats_before_call":
        stats[2], stats[3], stats[4] = ((PRESET * value) & 0xFFFFFFFF for value in slot)
    if claim != "done_dropped":
        log.append(("done",))
    if claim != "register_dropped":
        log.append(("register", CALLBACK))
    return 1, stats, log, low, high


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.min_answers = []
        self.max_answers = []
        self.area_answer = 0
        self.space_answer = 0
        self.floor_answers = []
        self.subtile_answers = []
        self.cache_answers = []
        self.fields = []
        self.min_step = 0
        self.max_step = 0
        self.floor_step = 0
        self.subtile_step = 0
        self.cache_step = 0

    def install(self):
        m = self.machine

        def on_min(e):
            self.events.append(("min", e.arg(0)))
            answer = self.min_answers[self.min_step % len(self.min_answers)] if self.min_answers else PRESET
            self.min_step += 1
            return answer, 1

        def on_max(e):
            self.events.append(("max", e.arg(0)))
            answer = self.max_answers[self.max_step % len(self.max_answers)] if self.max_answers else PRESET
            self.max_step += 1
            return answer, 1

        def on_area(e):
            self.events.append(("area", reg(m, UC_X86_REG_ECX)))
            return self.area_answer

        def on_space(e):
            self.events.append(("space", reg(m, UC_X86_REG_ECX)))
            return self.space_answer

        def on_floor(e):
            self.events.append(("floor", reg(m, UC_X86_REG_ECX), reg(m, UC_X86_REG_EDX), e.arg(0), e.arg(1)))
            answer = self.floor_answers[self.floor_step % len(self.floor_answers)]
            self.floor_step += 1
            return answer

        def on_subtile(e):
            self.events.append(("subtile", reg(m, UC_X86_REG_ECX), reg(m, UC_X86_REG_EDX), e.arg(0), e.arg(1)))
            answer = self.subtile_answers[self.subtile_step % len(self.subtile_answers)]
            self.subtile_step += 1
            return answer

        def on_cache(e):
            ecx = reg(m, UC_X86_REG_ECX)
            which = CACHE_OBJ.index(ecx)
            self.events.append(("cache", ecx, reg(m, UC_X86_REG_EDX), e.arg(0), e.arg(1)))
            answer = self.cache_answers[self.cache_step % len(self.cache_answers)]
            field = self.fields[self.cache_step % len(self.fields)]
            self.cache_step += 1
            m.w32(CACHE_SIZE[which], field)
            return answer

        def on_done(e):
            self.events.append(("done",))
            return 0

        def on_register(e):
            self.events.append(("register", e.arg(0)))
            return 0

        def on_log(e):
            self.events.append(("log", m.cstr(e.arg(0))))
            return 0

        for addr in (MIN_CALL, MAX_CALL):
            a = emu.STUB + 16 * (len(m.slots) + 1)
            m.slots[a] = (f"video_{addr:x}", on_min if addr == MIN_CALL else on_max)
            m.w32(addr, a)
        m.hook(VIDEO_AREA, on_area, 0)
        m.hook(FREE_SPACE, on_space, 0)
        m.hook(CREATE_FLOOR, on_floor, 2)
        m.hook(CREATE_SUBTILE, on_subtile, 2)
        m.hook(CREATE_CACHE, on_cache, 2)
        m.hook(VIDEO_DONE, on_done, 0)
        m.hook(REGISTER, on_register, 1)
        m.hook(0x410610, on_log, 0)


def make_case(machine, seed):
    """One card: the TMU count, the alignment, the mode and the answers to hand out."""
    rng = random.Random(seed)
    tmu = rng.choice((0, 1, 1, 1, 2, 2, 3, -1))
    span = rng.choice((0, 1, 0x100000, 0x37FFFF, 0x380000, 0x380000, 0x400000, 0x800000,
                       0x1000000, -1, -0x100000, rng.randrange(-0x200000, 0x200000)))
    return dict(tmu=tmu,
                align=rng.choice((0x1000, 0x1000, 0x10000, 0x11000, 0x4000, 0x4400, 0x8000,
                                  0x8800, 0x400, 0x14400, rng.randrange(1, 1 << 17))),
                multi=rng.choice((0, 0, 0, 1, 2, -1)),
                mode=(800, 600) if rng.random() < 0.7 else rng.choice(((640, 480), (1024, 768), (800, 480))),
                low=[rng.randrange(0, 1 << 20) for _ in range(TMU_SLOTS)],
                high=[rng.randrange(0, 1 << 20) for _ in range(TMU_SLOTS)],
                min_answers=[rng.randrange(0, 1 << 20) for _ in range(TMU_SLOTS)],
                area_answer=rng.choice((0, 0x1000, 0x40000, rng.randrange(1 << 20), -1)),
                space_answer=rng.choice((0, 0x1000, 0x40000, rng.randrange(1 << 20), -1)),
                floor_answers=[rng.randrange(1 << 24) for _ in range(3)],
                subtile_answers=[rng.randrange(1 << 24) for _ in range(3)],
                cache_answers=[rng.randrange(1 << 24) for _ in range(4)],
                fields=[rng.randrange(1 << 20) for _ in range(6)],
                stats=[rng.randrange(1 << 24) for _ in range(len(STATS))],
                span=span)


def build(machine, rig, cfg):
    """The globals the function reads, the stats sentinel and the answers to hand out."""
    machine.w32(TMU, cfg["tmu"])
    machine.w32(ALIGN, cfg["align"])
    machine.w32(MULTI, cfg["multi"])
    machine.w32(WIDTH, cfg["mode"][0])
    machine.w32(HEIGHT, cfg["mode"][1])
    for index in range(TMU_SLOTS):
        machine.w32(LOW + 4 * index, cfg["low"][index])
        machine.w32(HIGH + 4 * index, cfg["high"][index])
    for index, address in enumerate(STATS):
        machine.w32(address, cfg["stats"][index])
    for address in CACHE_SIZE:
        machine.w32(address, PRESET)
    rig.min_answers = list(cfg["min_answers"])
    rig.max_answers = [(cfg["min_answers"][index] + cfg["span"]) & 0xFFFFFFFF for index in range(TMU_SLOTS)]
    rig.area_answer = cfg["area_answer"]
    rig.space_answer = cfg["space_answer"]
    rig.floor_answers = list(cfg["floor_answers"])
    rig.subtile_answers = list(cfg["subtile_answers"])
    rig.cache_answers = list(cfg["cache_answers"])
    rig.fields = list(cfg["fields"])
    rig.min_step = rig.max_step = 0
    rig.floor_step = rig.subtile_step = rig.cache_step = 0
    rig.events = []


def verify(machine, rig, cfg, stack_top, claim=None):
    build(machine, rig, cfg)
    want_ret, want_stats, want_log, want_low, want_high = model(cfg, claim)
    got = machine.call(FUNC, limit=CALL_LIMIT)
    after = reg(machine, UC_X86_REG_ESP)
    if got & 0xFFFFFFFF != want_ret & 0xFFFFFFFF:
        raise CaseFailure(f"return {got & 0xFFFFFFFF:#x} want {want_ret & 0xFFFFFFFF:#x}")
    if after != stack_top:
        raise CaseFailure(f"the RET left ESP {after - stack_top:+#x} off the stack top")
    if rig.events != want_log:
        for index, (g, w) in enumerate(zip(rig.events, want_log, strict=False)):
            if g != w:
                raise CaseFailure(f"event {index}: got {g} want {w}")
        raise CaseFailure(f"{len(rig.events)} events want {len(want_log)}: "
                          f"first extra {rig.events[len(want_log):][:2]}")
    for index, address in enumerate(STATS):
        got_value = machine.r32(address)
        if got_value != want_stats[index] & 0xFFFFFFFF:
            raise CaseFailure(f"stats {index} ({address:#x}): got {got_value:#x} "
                              f"want {want_stats[index] & 0xFFFFFFFF:#x}")
    for index in range(TMU_SLOTS):
        for base, values, name in ((LOW, want_low, "min"), (HIGH, want_high, "max")):
            got_value = machine.r32(base + 4 * index)
            if got_value != values[index] & 0xFFFFFFFF:
                raise CaseFailure(f"{name} {index}: got {got_value:#x} want {values[index] & 0xFFFFFFFF:#x}")


CLAIMS = (
    "slot_bit_ignored",
    "slot_plus_one_dropped",
    "wrap_dropped",
    "threshold_off_by_one",
    "log_returns_one",
    "multi_inverted",
    "size_check_dropped",
    "tmu_index_zero",
    "tail_parent_always_subtile",
    "floor_clamp_min_dropped",
    "floor_clamp_max_dropped",
    "subtile_clamp_dropped",
    "stats_before_call",
    "sum_first_tmu",
    "done_dropped",
    "register_dropped",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=64)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()
    machine.call(VIDEO_DONE, limit=8)       # a stub call leaves ESP where call() set it up
    stack_top = reg(machine, UC_X86_REG_ESP)
    rig.events.clear()

    for index in range(args.count):
        cfg = make_case(machine, args.seed + index)
        try:
            verify(machine, rig, cfg, stack_top)
        except CaseFailure as err:
            raise SystemExit(f"base case {index} (seed {args.seed + index}) failed: {err}") from None
    print(f"ok: {args.count} cases for FUN_00509670 video_texture_shares")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, stack_top, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00509670.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    raise SystemExit(main())