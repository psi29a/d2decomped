# SPDX-License-Identifier: GPL-3.0-or-later
"""The LRU sprite/tile cache sizing from physical memory on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python gfx_cache_sizing_start.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00457300

FUN_00457300 (`0x457300..0x457419`, ECX a pointer argument, EDX the flag, plain RET;
its caller in a boot run is FUN_0044e200, which passes [0x7a0488] — zero by then — and 1)
starts the graphics subsystems sized from physical memory. In order:

- `ptr_74d88c_if_set` (FUN_00407360): &DAT_0074d88c when it is nonzero, else 0. A zero
  answer takes the internal-error path of line 0x30 (runtime-support.md): FUN_00408090(0x30)
  hands back the call site, FUN_00408a60(&"" at 0x6cc837, that address), then FUN_00681e09(-1);
  the path does not return.
- `v` = [+0xc] of that struct, the physical memory in bytes. An unsigned v below 0x167d000 is
  fatal: log_printf (FUN_00410610) takes 0x6d65b0 "This machine doesn't have enough physical
  memory (> %.2f MB) for minimal performance!" and the value as a double — FILD loads v into
  the x87 exactly (plus the float 2^32 at 0x6cccb8 when the int32 is negative, unreachable
  under this gate), times the double 9.5367431640625e-07 at 0x6cccb0 (bytes to MB) — then
  exit(-1).
- total = v - 0xb00000 (mod 2^32); tenth = ((total * 10 mod 2^32) * 0x51eb851f) >> 37, one
  tenth of what is left, clamped to [0x300000, 0x500000]. set_7bc9cc (FUN_00481840) stores it
  in DAT_007bc9cc.
- remaining = total - tenth; when the flag is nonzero lru_cache_start (FUN_005fe120, ret 8)
  takes the pointer argument and 0x600000, and remaining loses a further 0x600000. Then
  remaining always loses 0x200000.
- third = ((remaining * 0xaaaaaaab) >> 32) >> 1, remaining in thirds, clamped to [0x1800000,
  0x4000000]. The graphics pass FUN_005ffd40 (ret 0x10) takes ECX = tenth and the stack words
  (the pointer argument, third, 0x7d000, total); gfx_init FUN_00470200 then runs with ECX
  0x200000 and its answer becomes this function's EAX.

## The oracle

Each callee is hooked at its entry except the two that run for real — `ptr_74d88c_if_set`
and `set_7bc9cc`, whose effects are the preset DAT_0074d88c word and DAT_007bc9cc (preset
dirty, so a store that does not fire shows up as residue). The hooks record the registers
they were given and the stack words pushed for them; log_printf's hook reads the double it
is handed as raw bits. Fixed cases cover both sides of the memory gate, the 32-bit wrap in
the tenth computation, each clamp at both ends, the flag off, missing memory info and a
mid-range third; random cases re-roll all of it. The observables are the ordered call log
with its arguments, that double's bits, DAT_007bc9cc, the returned EAX and the stack pointer
at return.

`--mutation-check` plants defects in the model: `tenth_wrap_dropped`,
`tenth_floor_dropped`, `tenth_ceil_widened`, `lru_flag_gate_dropped`,
`third_magic_div4`, `third_floor_dropped`, `threshold_off_by_one` and `mb_scale_wrong`.

d2d has no counterpart of this sizing (replaced.tsv: its sprites, COFs and tiles live in
its own maps; not compared).
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x457300                # the sizing start itself; ECX an argument, EDX the flag
MEM_WORD = 0x74D88C            # DAT_0074d88c; ptr_74d88c_if_set answers it when nonzero
MEM_SIZE_AT = MEM_WORD + 0xC   # the physical-memory bytes field the function reads
ASSERT = 0x408090              # the caller-address assert (the line word on the stack)
REPORT = 0x408A60              # the internal-error report
FATAL = 0x681E09               # exit; does not return
LOG_PRINTF = 0x410610          # log_printf(format, ...): records the double it is handed
LRU_START = 0x5FE120           # lru_cache_start, ret 8: (the pointer argument, 0x600000)
GFX_PASS = 0x5FFD40            # the graphics pass, ret 0x10
GFX_INIT = 0x470200            # gfx_init; its answer becomes this function's EAX
G7BC9CC = 0x7BC9CC             # where set_7bc9cc (real here) stores the tenth
EMPTY_STRING = 0x6CC837
MEMORY_MSG = 0x6D65B0          # "This machine doesn't have enough physical memory (> %.2f MB) ..."
MB_SCALE = 9.5367431640625e-07         # the double at 0x6cccb0: bytes to megabytes
NEG_FIXUP = float(2 ** 32)             # the float at 0x6cccb8, added to a negative value
ASSERT_RET = 0xCAFEBABE                # what the assert hook hands back as the call site
DIRTY = 0xDEADBEEF                     # DAT_007bc9cc before each run
MEM_THRESHOLD = 0x167D000
M32 = 0xFFFFFFFF
CALL_LIMIT = 200_000


def _u32(value):
    return value & M32


class FatalStop(Exception):
    """Raised out of the exit hook: game.exe's exit does not return."""


class Rig:
    """Runs FUN_00457300 on game.exe with each callee hooked and recorded;
    ptr_74d88c_if_set and set_7bc9cc run for real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case
        self.gfx_ret = 0           # what FUN_00470200 answers this run
        m = self.machine
        m.hook(ASSERT, self.on_assert, 0)
        m.hook(REPORT, self.on_report, 0)
        m.hook(FATAL, self.on_fatal, 1)
        m.hook(LOG_PRINTF, self.on_log_printf, 0)
        m.hook(LRU_START, self.on_lru_start, 2)
        m.hook(GFX_PASS, self.on_gfx_pass, 4)
        m.hook(GFX_INIT, self.on_gfx_init, 0)

    def on_assert(self, e):
        self.events.append(("assert", e.arg(0)))
        return ASSERT_RET

    def on_report(self, e):
        self.events.append(("report", e.arg(0), e.arg(1)))
        return 0

    def on_fatal(self, e):
        self.events.append(("fatal", e.arg(0)))
        raise FatalStop()

    def on_log_printf(self, e):
        sp = e.mu.reg_read(UC_X86_REG_ESP)
        bits = struct.unpack("<Q", bytes(e.mu.mem_read(sp + 8, 8)))[0]
        self.events.append(("log_printf", e.arg(0), bits))
        return 0

    def on_lru_start(self, e):
        self.events.append(("lru_cache_start", e.arg(0), e.arg(1)))
        return 0

    def on_gfx_pass(self, e):
        record = ["gfx_pass", _u32(e.mu.reg_read(UC_X86_REG_ECX))]
        record += [e.arg(i) for i in range(4)]
        self.events.append(tuple(record))
        return 0

    def on_gfx_init(self, e):
        self.events.append(("gfx_init", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
        return self.gfx_ret

    def run(self, case):
        """Preset the memory word and the flag, call, and report what was seen."""
        m = self.machine
        self.events = []
        self.gfx_ret = case["gfx_ret"]
        m.w32(MEM_WORD, 1 if case["mem_present"] else 0)
        m.w32(MEM_SIZE_AT, case["phys"])
        m.w32(G7BC9CC, DIRTY)
        try:
            eax = m.call(FUNC, ecx=case["ecx_arg"], edx=case["flag"], limit=CALL_LIMIT)
        except FatalStop:
            return list(self.events), ("fatal", M32), _u32(m.r32(G7BC9CC))
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        sp = m.mu.reg_read(UC_X86_REG_ESP)
        want_sp = emu.STACK + emu.STACK_SIZE - 0x1000
        if sp != want_sp:
            raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{sp:#x}, want 0x{want_sp:#x}")
        return list(self.events), ("eax", _u32(eax)), _u32(m.r32(G7BC9CC))


def message_bits(phys, mutation=None):
    """The double log_printf is handed: v as FILD loads it exactly into the x87 (plus the
    2^32 fixup when the int32 is negative, unreachable under the gate) times the
    bytes-to-MB scale; both steps are exact in a double."""
    signed = phys - 0x100000000 if phys >= 0x80000000 else phys
    value = float(signed)
    if signed < 0:
        value += NEG_FIXUP
    scale = MB_SCALE / 1024 if mutation == "mb_scale_wrong" else MB_SCALE
    return struct.unpack("<Q", struct.pack("<d", value * scale))[0]


def model(case, mutation=None):
    """The expected (events, outcome, DAT_007bc9cc) for one case."""
    if not case["mem_present"]:
        return ([("assert", 0x30), ("report", EMPTY_STRING, ASSERT_RET), ("fatal", M32)],
                ("fatal", M32), DIRTY)
    phys = case["phys"]
    fatal_gate = phys <= MEM_THRESHOLD if mutation == "threshold_off_by_one" else phys < MEM_THRESHOLD
    if fatal_gate:
        return ([("log_printf", MEMORY_MSG, message_bits(phys, mutation)), ("fatal", M32)],
                ("fatal", M32), DIRTY)

    total = _u32(phys - 0xB00000)                    # LEA with 0xff500000
    if mutation == "tenth_wrap_dropped":             # the *10 no longer wraps at 2^32
        tenth = (total * 10 * 0x51EB851F) >> 37
    else:
        tenth = ((_u32(_u32(total * 5) * 2)) * 0x51EB851F) >> 37
    if mutation != "tenth_floor_dropped" and tenth <= 0x300000:
        tenth = 0x300000
    ceiling = 0x600000 if mutation == "tenth_ceil_widened" else 0x500000
    if tenth >= ceiling:
        tenth = ceiling

    remaining = _u32(total - tenth)
    events = []
    flag_on = case["flag"] != 0 or mutation == "lru_flag_gate_dropped"
    if flag_on:
        events.append(("lru_cache_start", _u32(case["ecx_arg"]), 0x600000))
        remaining = _u32(remaining - 0x600000)
    remaining = _u32(remaining - 0x200000)

    if mutation == "third_magic_div4":               # a quarter instead of a third
        third = remaining // 4
    else:
        third = ((remaining * 0xAAAAAAAB) >> 32) >> 1
    if mutation != "third_floor_dropped" and third <= 0x1800000:
        third = 0x1800000
    if third >= 0x4000000:
        third = 0x4000000

    events += [("gfx_pass", tenth, _u32(case["ecx_arg"]), third, 0x7D000, total),
               ("gfx_init", 0x200000)]
    return (events, ("eax", _u32(case["gfx_ret"])), tenth)


def fixed_cases():
    """One case per part of the function and per mutant: the threshold itself (both floors),
    a total*10 whose remainder after the wrap still lands under the floor, both clamps with
    the flag off, missing memory info, the boundary-low message, a high dword, a third
    strictly between its clamps and the zero message."""
    return [
        {"mem_present": True, "phys": 0x167D000, "flag": 1,          # v at the gate: both floors bite
         "ecx_arg": 0, "gfx_ret": 0x51515151},
        {"mem_present": True, "phys": 0x1AB00000, "flag": 1,         # total*10 wraps and lands low
         "ecx_arg": 0x11223344, "gfx_ret": 7},
        {"mem_present": True, "phys": 0xF0000000, "flag": 1,         # a wrapped high dword
         "ecx_arg": 0x44556677, "gfx_ret": 3},
        {"mem_present": True, "phys": 0x40000000, "flag": 0,         # both max clamps; no lru call
         "ecx_arg": 0x0BADF00D, "gfx_ret": 0x22222222},
        {"mem_present": False, "phys": 0x12345678, "flag": 1,        # ptr_74d88c_if_set answers 0
         "ecx_arg": 5, "gfx_ret": 9},
        {"mem_present": True, "phys": 0x167CFFF, "flag": 1,          # one below the gate: the message
         "ecx_arg": 3, "gfx_ret": 13},
        {"mem_present": True, "phys": 0xFFFFFFFF, "flag": 1,         # a high dword throughout
         "ecx_arg": 0x77, "gfx_ret": 0x33333333},
        {"mem_present": True, "phys": 0x6B00000, "flag": 1,          # third between the clamps
         "ecx_arg": 0x55, "gfx_ret": 11},
        {"mem_present": True, "phys": 0, "flag": 0,                  # the zero message, flag off
         "ecx_arg": 0, "gfx_ret": 17},
    ]


def random_case(rng):
    if rng.getrandbits(3) == 0:                   # one case in eight has no memory info at all
        return {"mem_present": False, "phys": rng.randrange(0x100000000),
                "flag": rng.choice((0, 1)), "ecx_arg": rng.randrange(0x100000000),
                "gfx_ret": rng.randrange(1, 0x7FFFFFFF)}
    phys = rng.choice((
        rng.randrange(MEM_THRESHOLD - 0x2000, MEM_THRESHOLD + 0x2000),   # around the gate
        rng.randrange(0x2900000, 0x40000000),                            # mid sizes
        rng.randrange(0x80000000, 0x100000000),                          # high dwords: the wrap
        rng.randrange(0, 0x100000000),                                   # anything
    ))
    flag = rng.choice((0, 1)) if rng.getrandbits(2) else rng.randrange(0x100000000)
    return {"mem_present": True, "phys": phys, "flag": flag,
            "ecx_arg": rng.randrange(0x100000000),
            "gfx_ret": rng.randrange(1, 0x7FFFFFFF)}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = fixed[number] if number < len(fixed) else random_case(rng)
        want_events, want_outcome, want_store = model(case, mutation)
        got_events, got_outcome, got_store = rig.run(case)
        if got_events != want_events:
            return f"case {number}: calls {got_events} != expected {want_events}"
        if got_outcome != want_outcome:
            return f"case {number}: outcome {got_outcome} != expected {want_outcome}"
        if got_store != want_store:
            return (f"case {number}: DAT_007bc9cc = {got_store:#x} "
                    f"!= expected {want_store:#x}")
    return None


MUTATIONS = [
    "tenth_wrap_dropped",         # the total*10 no longer wraps at 2^32 before the magic
    "tenth_floor_dropped",        # a tenth below 0x300000 is kept as computed
    "tenth_ceil_widened",         # the upper clamp is 0x600000 instead of 0x500000
    "lru_flag_gate_dropped",      # lru_cache_start runs and 0x600000 goes whatever the flag
    "third_magic_div4",           # remaining in quarters instead of thirds
    "third_floor_dropped",        # a third below 0x1800000 is kept as computed
    "threshold_off_by_one",       # v equal to 0x167d000 takes the message path
    "mb_scale_wrong",             # the megabyte scale is no longer 2^-20
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total_runs = max(args.count, len(fixed_cases()))
    print(f"ok: {total_runs} cases for FUN_{FUNC:08x} gfx_cache_sizing_start")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()