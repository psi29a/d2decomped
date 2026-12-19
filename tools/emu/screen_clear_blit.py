# SPDX-License-Identifier: GPL-3.0-or-later
r"""screen_clear_blit against game.exe (FUN_00512ed0).

    cd tools/emu && .venv/bin/python screen_clear_blit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00512ed0

FUN_00512ed0 is the "Blit (screen clear) failed!" path of the driver setup code
(the string sits at 0x6de1f0 and d2d_ddraw_error_log prints it): the ECX argument
says whether a partial clear applies, and the draw-surface interface pointer lives
at [0x881280] (trace: /tmp/t550_main.txt). It builds a self-describing local
struct on its frame - a word holding 0x64 followed by 0x60 bytes it memsets to
zero - then runs virtual slot +0x14 of [[obj]] through six stack words:
(obj, 0, 0, 0, 0x400, &struct), the stand-in popping all six.

What follows depends on the answer code and the argument:

- a null interface pointer clears nothing;
- code 0 finishes without touching the draw buffer (width/height/base globals
  at 0x7c9138 / 0x7c913c / 0x7c9154, as gdi-driver.md documents them);
- DDERR_SURFACEBUSY (0x887601ae) makes it memset the buffer itself: a non-null
  argument clears (height - 0x2f) * width bytes from the base, a null one the
  full height * width;
- any other code hands ("Blit (screen clear) failed!", the code) to
  d2d_ddraw_error_log at 0x5103b0 and leaves the buffer alone.

Every branch ends through MOV ESP,EBP, so a stub's stack cleanup is invisible.

## Oracle

The rig allocates a fake interface object whose vtable slot +0x14 points at a
recording hook: it captures every call argument plus the struct word and whether
the 0x60 payload bytes are zero (the frame stack below the entry ESP is poisoned
first, so an uncleared payload shows as poison there), and d2d_ddraw_error_log is
hooked to record its context pointer and code. DAT_00994c88 is forced to 0 so
_memset takes the scalar STOSD path (a non-zero value jumps to __VEC_memzero at
0x68a797 instead). The model replays the three answer paths from
the case spec and compares the recorded events, every buffer word against the
predicted cleared/untouched split, ESP after return and the kept ESI. Five fixed
cases cover busy with a non-null argument, busy with a null one, a null interface,
an answer of 0 and an unrelated code; random cases re-roll those three inputs.
Nine planted defects - `reduced_off_by_one`, `size_paths_swapped`,
`no_clear_on_busy`, `struct_header_zero`, `payload_not_cleared`,
`clear_when_obj_null`, `clears_also_on_error_hr`, `error_log_context_wrong` and
`no_error_log` - diverge on a fixed case (the self-check proves it), so each is
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x512ED0           # screen_clear_blit: ECX the partial flag, plain RET
IFACE_G = 0x881280        # draw-surface interface pointer
VT_SLOT = 0x14            # the virtual slot that performs the blit
BUSY = 0x887601AE         # DDERR_SURFACEBUSY, the code that clears by hand
LOG_FN = 0x5103B0         # d2d_ddraw_error_log: ctx in ECX, code in EDX, no stack words
CTX_STR = 0x6DE1F0        # "Blit (screen clear) failed!"
WIDTH_G = 0x7C9138        # draw-buffer width
HEIGHT_G = 0x7C913C       # draw-buffer height
BASE_G = 0x7C9154         # draw-buffer base
MEMSET_FLAG_G = 0x994C88  # the CRT memset vector-path selector; 0 keeps it scalar
W, H = 640, 96            # canvas for the fixed and random cases
REDUCE_BY = 0x2F          # the height reduction when the argument is non-null
FULL_SIZE = W * H
REDUCED_SIZE = (H - REDUCE_BY) * W
POISON = 0xE8             # stack poison below the entry ESP
LIMIT_INSTR = 100_000     # the CRT memset's STOSD.REP counts one instruction per word
ESI_KEEP = 0xE51E51E5


class CaseFailure(Exception):
    pass


CLAIMS = ("reduced_off_by_one", "size_paths_swapped", "no_clear_on_busy",
          "struct_header_zero", "payload_not_cleared", "clear_when_obj_null",
          "clears_also_on_error_hr", "error_log_context_wrong", "no_error_log")

# Fixed scenarios: one per answer path; the two busy cases differ only in the ECX
# argument, so a swapped pair of clear sizes shows up between them.
FIXED = [
    ("busy_with_partial_flag", dict(obj=1, hr=BUSY, flag=1),
     "a surface-busy answer with a non-null argument clears the reduced canvas"),
    ("busy_with_null_flag", dict(obj=1, hr=BUSY, flag=0),
     "a surface-busy answer with a null argument clears the full canvas"),
    ("null_interface", dict(obj=0, hr=BUSY, flag=1),
     "a null interface pointer runs no virtual call at all"),
    ("busy_answer_success_code", dict(obj=1, hr=0, flag=1),
     "an answer of 0 finishes without clearing anything"),
    ("unrelated_error_code", dict(obj=1, hr=0x887601AB, flag=1),
     "another code goes to the error logger with the context string"),
]


def predict(spec, claim=None):
    """The model: returns (events, cleared_bytes) for one case.

    Events carry ("vcall", obj_placeholder, arg1, arg2, arg3, size, struct_word,
    payload_zero) and ("log", ctx, code); the object pointer is compared separately
    because it is a heap address known only at build time.
    """
    if spec["obj"] == 0:
        if claim == "clear_when_obj_null":
            return ([("vcall", None, 0, 0, 0, 0x400, 0x64, True)], FULL_SIZE)
        return ([], 0)
    events = [("vcall", None, 0, 0, 0, 0x400,
               0 if claim == "struct_header_zero" else 0x64,
               not (claim == "payload_not_cleared"))]
    hr = spec["hr"]
    if hr == BUSY:
        flag = 1 - spec["flag"] if claim == "size_paths_swapped" else spec["flag"]
        reduce_by = 0x30 if claim == "reduced_off_by_one" else REDUCE_BY
        size = (H - reduce_by) * W if flag else FULL_SIZE
        if claim == "no_clear_on_busy":
            size = 0
        return (events, size)
    if hr == 0:
        return (events, 0)
    if claim == "clears_also_on_error_hr":
        events.append(("log", CTX_STR, hr))
        return (events, FULL_SIZE)
    if claim == "no_error_log":
        return (events, 0)
    ctx = 0x6DE1F4 if claim == "error_log_context_wrong" else CTX_STR
    return (events + [("log", ctx, hr)], 0)


def _self_check():
    """Every claim must diverge from the baseline model on a fixed case."""
    caught = set()
    for _name, spec, _label in FIXED:
        base = predict(spec)
        for claim in CLAIMS:
            if predict(spec, claim=claim) != base:
                caught.add(claim)
    return caught


_missing = [c for c in CLAIMS if c not in _self_check()]
if _missing:
    raise AssertionError(f"the fixed cases do not catch {_missing}")


def random_case(rng):
    hr = rng.choice((BUSY, 0, 0x887601AB, rng.randrange(0, 1 << 32)))
    return dict(obj=rng.choice((0, 1)), hr=hr, flag=rng.choice((0, 1)))


def fill_word(off):
    """The nonzero pattern each untouched buffer word keeps."""
    return ((off // 4) * 2654435761 & 0xFFFFFFFF) | 1


class Rig:
    """One emulator with the recording hooks; hr is set per case before the call."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.hr = BUSY
        machine.hook(LOG_FN, self._log, 0)
        slot = machine.alloc(16)

        def on_vcall(e):
            # the caller pushes six words: obj, 0, 0, 0, 0x400 and &struct;
            # arg(5) is the struct, and the stand-in pops all six like a wrapper
            struct_ptr = e.arg(5)
            payload = e.mu.mem_read(struct_ptr + 4, 0x60)
            # mem_read raises on a short buffer, so the four bytes exist before parsing
            word = int.from_bytes(e.mu.mem_read(struct_ptr, 4), "little")
            self.events.append(("vcall", e.arg(0), e.arg(1), e.arg(2), e.arg(3),
                                e.arg(4), word, all(b == 0 for b in payload)))
            return self.hr

        machine.hook(slot, on_vcall, 6)
        self.slot = slot

    def _log(self, e):
        self.events.append(("log", e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX)))
        return 0


def build(rig, spec):
    """Script one case: poisoned frame stack, the canvas and the fake interface.

    Returns (base, obj_or_0): the object pointer of this case, which the event
    comparison checks against the recorded first argument.
    """
    machine = rig.machine
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4   # RET_MAGIC sits here
    machine.mu.mem_write(entry_sp - 0x180, bytes([POISON]) * 0x170)

    base = machine.alloc(FULL_SIZE + 64)
    for off in range(0, FULL_SIZE, 4):
        machine.w32(base + off, fill_word(off))
    machine.w32(WIDTH_G, W)
    machine.w32(HEIGHT_G, H)
    machine.w32(BASE_G, base)
    machine.w32(MEMSET_FLAG_G, 0)

    rig.hr = spec["hr"]
    obj = 0
    if spec["obj"]:
        vt = machine.alloc(64)
        obj = machine.alloc(16)
        machine.w32(obj, vt)
        machine.w32(vt + VT_SLOT, rig.slot)
    machine.w32(IFACE_G, obj)
    return base, obj


def check(rig, spec, claim=None):
    rig.events.clear()
    base, obj = build(rig, spec)
    want_events, cleared = predict(spec, claim=claim)
    machine = rig.machine
    machine.call(FUNC, ecx=spec["flag"], limit=LIMIT_INSTR, regs={"esi": ESI_KEEP})

    diffs = []
    got = [tuple(e) for e in rig.events]
    if len(got) != len(want_events):
        diffs.append(f"events: got {got}, model says {want_events}")
    else:
        for i, (g, w) in enumerate(zip(got, want_events)):
            same_shape = g[0] == w[0] and all(a == b for a, b in
                                              zip(g[2:6], w[2:6])) if g[0] == "vcall" else g[0] == w[0]
            if not same_shape:
                diffs.append(f"event {i}: got {g}, model says {w}")
            elif g[0] == "vcall":
                stable = (g[2], g[3], g[4], g[5], g[6], g[7])  # args 1-4, word, payload
                model_stable = w[2:8]
                if stable != model_stable or g[1] != obj:
                    diffs.append(f"event {i}: got {g}, model says {w} with obj {obj:#x}")
            elif g != w:
                diffs.append(f"event {i}: got {g}, model says {w}")

    for off in range(0, FULL_SIZE, 4):
        expected = 0 if off < cleared else fill_word(off)
        val = machine.r32(base + off)
        if val != expected:
            diffs.append(f"buffer word at +{off:#x}: got {val:#010x}, model says {expected:#010x}")
            break

    base_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base_sp:
        diffs.append(f"stack pointer after return: got "
                     f"{machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base_sp:#010x}")
    if machine.mu.reg_read(UC_X86_REG_ESI) & 0xFFFFFFFF != ESI_KEEP:
        diffs.append(f"ESI not kept: got {machine.mu.reg_read(UC_X86_REG_ESI):#010x}, "
                     f"want {ESI_KEEP:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(rig, spec, label, claim=None):
    try:
        check(rig, spec, claim=claim)
    except CaseFailure as e:
        return f"case ({label}): {e}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261218)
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
    rig = Rig(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                label = f"random obj={spec['obj']} hr={spec['hr']:#x} flag={spec['flag']}"
            failed = run_case(rig, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x} screen_clear_blit")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()