# SPDX-License-Identifier: GPL-3.0-or-later
"""Wait out the DirectSound tail in 20 ms sleeps, verified on local game.exe 1.14d.

Run: uv run python sound_tail_wait.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00515f50

`FUN_00515f50` (0x515f50..0x515fcc, fastcall: ECX a number of milliseconds)
takes the DirectSound tail wait. It asks `sound_get_881768` (0x513b50) whether
the sound manager is up; with no manager it returns at once and after the
manager check a signed `TEST/JG` on ECX reaches the assert-then-fatal exit
(FUN_00408090 line 0x387, FUN_00408a60 report, FUN_00681e09 -1) for an argument
of zero or less. Otherwise it reads the manager a second time and masks
DAT_0072f9b0 (the remaining tail milliseconds; `sound_flag_72f9b0`, names.tsv)
with that answer's sign, turns ECX into 20 ms chunks with the 0xCCCCCCCD magic
multiply (exact unsigned division by 20), divides the remaining milliseconds by
that chunk count once, and then loops: Sleep(20) through the function pointer
kept at [0x6cc258], subtract the quotient from the remainder or clamp it to
zero, and pump with FUN_00515ce0 (unnamed in names.tsv; the head at 0x515ce0
stores the remainder to DAT_0072f9b0 and walks the sample chain at [0x881808])
until the remainder reaches zero. Three call sites exist (game-calls.tsv):
the EXIT menu arm of 0x431c30 passes 0xb4 in ECX at 0x431c3f
(frontend-menu-table.md:171), plus FUN_0044efa0 and FUN_0044f360.

Three edges are pinned here and are original behaviour, not harness artefacts:
the signed argument gate above (a huge ECX reads as negative); a chunk count of
zero — any ECX below 20 with the sound up — divides by zero at 0x515fa1; and a
remainder below one chunk leaves the quotient at zero, so nothing is subtracted
and the loop never ends.

Calling shape used here: ECX per case through the recorded stand-ins (the
pattern item_prop_line_format.py uses); the manager answers come from a hook on
0x513b50, Sleep from the address planted at [0x6cc258], and the pump is hooked
whole. The stand-ins copy nothing, so DAT_0072f9b0 must survive planted. Checks
game.exe only; the function is unnamed in names.tsv, so this doc names it
`sound_tail_wait` for what it does. Mutants are planted in the model.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x515F50

MGR_GETTER = 0x513B50              # sound_get_881768: the manager object or 0 (src-frontier.md)
PUMP = 0x515CE0                    # the tail pump: ECX the remainder, plain ret
SLEEP_PTR = 0x6CC258               # the Sleep function pointer the loop calls through
REMAINING_ADDR = 0x72F9B0          # DAT_0072f9b0, the remaining tail milliseconds
REPORT_TEXT = 0x6CC837             # the report's source-string global both arms push
LINE_BAD_ARG = 0x387               # UI source line through FUN_00408090 (D2SoundSmp.cpp)
DIV_AT = 0x515FA1                  # the single `div ecx` a zero chunk count faults on

CHUNK_MS = 20                      # the Sleep(0x14) step and the magic-multiply divisor
BUDGET = 4_000_000                 # instructions for finite runs; stalls get less below


def s32(x):
    return x & 0xFFFFFFFF


def signed(x):
    x &= 0xFFFFFFFF
    return x - 0x1_0000_0000 if x >= 0x8000_0000 else x


def pack(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


SHAPES = ["finite", "clamp_edge", "quiet", "bad_arg", "tiny_arg", "stalled", "dead_manager"]


class Case:
    """One case's planted values; the process plant and the model read this object."""

    def __init__(self):
        self.arg = 200             # ECX: milliseconds the caller asks to wait
        self.mgr_first = 0x881800  # what the first manager answer is (0: sound down)
        self.mgr_second = 0x881800 # and the second; they may differ
        self.remaining = 400       # DAT_0072f9b0's planted milliseconds
        self.budget = BUDGET       # a stalled case runs its whole budget


def make_case(rng, shape=None):
    """One case per shape; every shape leaves its gates where it must.

    `finite` keeps the remainder above three chunks so several pumps run,
    `clamp_edge` forces chunk == 1 (ECX 20..39) so the clamp branch ends the
    loop on the first step, `stalled` puts the remainder below one chunk so the
    quotient is zero and the loop cannot end.
    """
    if shape is None:
        shape = rng.choice(SHAPES)
    case = Case()

    def manager():
        return rng.randrange(1, 0x7FFF_FFFE)

    if shape == "finite":
        case.arg = 20 * rng.randrange(2, 21)
        chunk = case.arg // CHUNK_MS
        case.remaining = max(rng.randrange(300, 2500), 4 * chunk + 1)
        case.mgr_first = case.mgr_second = manager()
    elif shape == "clamp_edge":
        case.arg = rng.randrange(CHUNK_MS, 2 * CHUNK_MS)   # chunk == 1
        case.remaining = rng.randrange(1, 65)
        case.mgr_first = case.mgr_second = manager()
    elif shape == "quiet":                                 # no manager: nothing runs
        case.mgr_first = 0
        case.arg = CHUNK_MS * rng.randrange(1, 10)
        case.remaining = rng.randrange(1, 500)
    elif shape == "bad_arg":                               # signed gate: trio at line 0x387
        case.arg = s32(-rng.randrange(1, 6))
        case.mgr_first = case.mgr_second = manager()
        case.remaining = rng.randrange(1, 500)
    elif shape == "tiny_arg":                              # chunk == 0: divides by zero
        case.arg = rng.randrange(1, CHUNK_MS)
        case.mgr_first = case.mgr_second = manager()
        case.remaining = rng.randrange(1, 500)
    elif shape == "stalled":                               # remainder below one chunk
        case.remaining = rng.randrange(1, 10)
        case.arg = CHUNK_MS * (case.remaining + 1) + rng.randrange(0, CHUNK_MS)
        case.mgr_first = case.mgr_second = manager()
        case.budget = 300_000
    elif shape == "dead_manager":                          # second answer zero: masked to 0
        case.arg = CHUNK_MS * rng.randrange(2, 10)
        case.remaining = rng.randrange(1, 500)
        case.mgr_first = manager()
        case.mgr_second = 0
    return case


class Model:
    """FUN_00515f50's own logic; each branch below cites the disassembly it comes from."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case):
        m = self.m
        tr = [("mgr",)]                                    # 0x515f53: first manager answer
        if case.mgr_first == 0 and m != "manager_first_check_dropped":   # TEST/JE at 0x515f58
            return tr, "ret"

        arg = s32(case.arg)
        gate_ok = (arg >= 1) if m == "arg_gate_signed_dropped" else signed(arg) > 0
        if not gate_ok:                                    # TEST/JG at 0x515f5c: ECX <= 0 exits
            line = 0x386 if m == "assert_line_wrong" else LINE_BAD_ARG
            return tr + [("assert", s32(line)), ("report", REPORT_TEXT, s32(line)),
                         ("fatal", s32(-1))], "fatal"

        mgr2 = case.mgr_first if m == "manager_reread_skipped" else case.mgr_second
        if m != "manager_reread_skipped":                  # 0x515f80: the second answer
            tr.append(("mgr",))
        # neg/sbb/and at 0x515f87..0x515f8b mask DAT_0072f9b0 by the sign of that answer
        rem = s32(case.remaining) if (mgr2 != 0 or m == "mask_dropped") else 0

        chunk = arg // CHUNK_MS                            # the 0xCCCCCCCD magic multiply
        if m == "chunk_divisor_wrong":
            chunk = arg
        if chunk == 0:                                     # `div ecx` at 0x515fa1 with ECX == 0
            if m == "zero_div_guard_added":                # a port that guards would return
                return tr, "ret"
            return tr, "fault"
        quotient = rem // chunk                            # one unsigned division, then fixed
        if m == "quotient_never_clamped" and quotient == 0:
            quotient = 1

        if rem == 0:                                       # TEST/JE at 0x515fa3: no loop
            return tr, "ret"
        if quotient == 0 and m != "quotient_never_clamped":
            return tr, "stalled"                           # subtracts zero forever

        sleep_ms = 0xC8 if m == "sleep_step_wrong" else CHUNK_MS
        stale = m == "pump_arg_stale"
        inverted = m == "loop_condition_wrong"
        guard = 0
        while True:                                        # the loop head is 0x515fb0
            guard += 1
            if guard > 100_000:
                raise CaseFailure("model loop did not converge")
            tr.append(("sleep", sleep_ms))                 # call [0x6cc258] with 0x14 pushed
            before = rem
            if inverted:
                if rem <= quotient:                         # the bent condition never enters
                    break
            # cmp esi,edi / jbe at 0x515fb4: subtract while above, clamp to zero at or below
            rem = rem - quotient if rem > quotient else 0
            tr.append(("pump", s32(before if stale else rem)))   # mov ecx,esi / call 0x515ce0
            if not inverted and rem == 0:                   # TEST/JNE at 0x515fc5
                break
        return tr, "ret"


class Rig:
    """Runs one case on game.exe with the manager, pump, trio and Sleep hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        for hook, handler in ((MGR_GETTER, self.on_mgr), (PUMP, self.on_pump),
                              (0x408090, self.on_assert_line), (0x408A60, self.on_report),
                              (0x681E09, self.on_fatal)):
            self.machine.hook(hook, handler, 0)
        # the loop calls Sleep through [0x6cc258]; plant a recording stub's address there
        self.sleep_addr = self.machine.alloc(16)
        self.machine.hook(self.sleep_addr, self.on_sleep, 1)
        # libunicorn stops delivering CPU exceptions after two per process, so the
        # `div ecx` at DIV_AT is caught by hook: ECX == 0 stops the run before it faults
        self.cpu_exception = False
        self.mu.hook_add(UC_HOOK_CODE, self.on_div_zero, begin=DIV_AT, end=DIV_AT + 2)
        self.case = None
        self.trace = []
        self.mgr_calls = 0
        self.kind = "ret"
        self.fault_text = ""

    def on_div_zero(self, *_args):                        # the `div ecx` with ECX == 0 stops here
        if s32(self.mu.reg_read(UC_X86_REG_ECX)) == 0:
            self.cpu_exception = True
            self.mu.emu_stop()

    # --- stand-ins: each records what FUN_00515f50 hands over and answers per case
    def on_mgr(self, e):
        self.mgr_calls += 1
        self.trace.append(("mgr",))
        return s32(self.case.mgr_first if self.mgr_calls == 1 else self.case.mgr_second)

    def on_pump(self, e):
        ecx = s32(self.mu.reg_read(UC_X86_REG_ECX))
        self.trace.append(("pump", ecx))
        return 0

    def on_sleep(self, e):                               # the pointer at [0x6cc258], ECX-free
        ms = s32(self.machine.arg(0))
        self.trace.append(("sleep", ms))
        return 0

    def on_assert_line(self, e):                         # FUN_00408090: record the line number
        line = s32(self.machine.arg(0))
        self.trace.append(("assert", line))
        return line                                     # that answer is what the report takes

    def on_report(self, e):                              # FUN_00408a60: swallow the report call
        self.trace.append(("report", s32(self.machine.arg(0)), s32(self.machine.arg(1))))
        return 0

    def on_fatal(self, e):                               # FUN_00681e09: never returns here
        value = s32(self.machine.arg(0))
        self.trace.append(("fatal", value))
        raise Fatal(value)

    # --- plumbing
    def plant(self):
        mu = self.mu
        mu.mem_write(REMAINING_ADDR, pack(s32(self.case.remaining)))
        mu.mem_write(SLEEP_PTR, pack(self.sleep_addr))

    def run(self, case):
        self.case = case
        self.trace = []
        self.mgr_calls = 0
        self.kind = "ret"
        self.fault_text = ""
        self.cpu_exception = False
        self.plant()
        try:
            self.machine.call(FUNC, ecx=case.arg, limit=case.budget)
        except Fatal:                                     # the fatal arm's events are traced
            self.kind = "fatal"
        except RuntimeError as err:                       # an exception some other address raised
            self.cpu_exception = True
            self.fault_text = str(err)
        mu = self.mu
        if self.cpu_exception:
            self.kind = "fault"
            self.fault_text = self.fault_text or f"cpu exception at {mu.reg_read(UC_X86_REG_EIP):08x}"
        elif self.kind == "ret":
            if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                self.kind = "limit"                       # the budget ran out inside the loop
            elif mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
                raise CaseFailure(f"stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        # the stand-ins copy nothing: both planted globals must survive untouched
        if mu.mem_read(REMAINING_ADDR, 4) != pack(s32(case.remaining)):
            raise CaseFailure("the stand-ins copy nothing; DAT_0072f9b0 changed")
        if mu.mem_read(SLEEP_PTR, 4) != pack(self.sleep_addr):
            raise CaseFailure("the Sleep pointer word changed")
        return list(self.trace), self.kind


class Fatal(Exception):
    def __init__(self, value):
        super().__init__(value)
        self.value = value


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None):
    got, kind = rig.run(case)
    want, want_kind = Model(mutation).expected(case)
    if want_kind == "stalled":                           # budget-limited: compare structure
        if kind != "limit":
            raise CaseFailure(f"the stalled case ended as {kind}, not the budget running out")
        pumps = [entry[1] for entry in got if entry[0] == "pump"]
        if len(pumps) < 2 or any(value != pumps[0] for value in pumps):
            raise CaseFailure(f"stalled pumps are not one repeated value: {pumps[:4]}")
        mgrs = [entry for entry in got if entry[0] == "mgr"]
        if mgrs != [("mgr",), ("mgr",)]:
            raise CaseFailure(f"stalled manager events: {got[:3]}")
        return
    if kind != want_kind:
        raise CaseFailure(f"arg {case.arg:#x}: ended as {kind}, expected {want_kind}\n  got  {got}")
    if want_kind == "fault" and f"{DIV_AT:08x}" not in rig.fault_text:
        raise CaseFailure(f"the fault was not at the division: {rig.fault_text[:160]}")
    if got != want:
        raise CaseFailure(f"arg {case.arg:#x}: trace mismatch\n  got  {got}\n  want {want}")


SHAPE_FOR_MUTATION = {
    "arg_gate_signed_dropped": "bad_arg",
    "assert_line_wrong": "bad_arg",
    "manager_first_check_dropped": "quiet",
    "manager_reread_skipped": "finite",
    "mask_dropped": "dead_manager",
    "chunk_divisor_wrong": "finite",
    "sleep_step_wrong": "finite",
    "loop_condition_wrong": "clamp_edge",
    "pump_arg_stale": "finite",
    "quotient_never_clamped": "stalled",
    "zero_div_guard_added": "tiny_arg",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)

    made = 0
    while made < args.count:                              # every shape appears at least once
        if made < len(SHAPES):
            case = make_case(rng, shape=SHAPES[made])
        else:
            case = make_case(rng)
        check_case(rig, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} sound_tail_wait")

    if args.mutation_check:
        mutants = [
            ("takes the argument gate as unsigned, so negatives wait too", "arg_gate_signed_dropped"),
            ("reports a different source line on the bad-argument exit", "assert_line_wrong"),
            ("waits even when no sound manager exists", "manager_first_check_dropped"),
            ("answers the mask from the first manager check, skipping the second", "manager_reread_skipped"),
            ("waits the planted milliseconds whatever the second answer says", "mask_dropped"),
            ("divides by ECX itself instead of its chunk count", "chunk_divisor_wrong"),
            ("sleeps a quarter of a second per step instead of twenty milliseconds", "sleep_step_wrong"),
            ("ends the loop on rem > quotient instead of rem != 0", "loop_condition_wrong"),
            ("pumps with the previous remainder, one step stale", "pump_arg_stale"),
            ("clamps an empty quotient to one chunk so the loop can end", "quotient_never_clamped"),
            ("guards the zero chunk count instead of faulting on it", "zero_div_guard_added"),
        ]
        for name, mutation in mutants:
            case = make_case(rng, shape=SHAPE_FOR_MUTATION[mutation])   # structural forcing
            check_case(rig, case)                # the witness must agree before the mutant runs
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()