# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0052d720 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python frame_rate_sample.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052d720

`FUN_0052d720` (0x52d720..0x52d7a9, 138 bytes, bare `RET`, the game object
in ESI), the per-frame rate sampler inside the one-frame function
`FUN_0052d870` (network.md "One frame"; XrefsTo 0x52d720 on 2026-12-16 lists
the single call at 0x52d8e6, with ESI = the game object ECX):

    PUSH EDI
    CALL dword ptr [0x006cc260]        ; GetTickCount -> EDI = the tick
    MOV ECX,EDI ; SUB ECX,[ESI + 0xb4] ; CMP ECX,0x3e8 ; JC below
                                       ; elapsed = tick - stamp, unsigned
                                       ; below: just count and return
    MOV EAX,[ESI + 0xb0] ; IMUL EAX,EAX,0x3e8 ; XOR EDX,EDX ; DIV ECX
                                       ; rate = (count * 0x3e8, wrapped) / elapsed
    MOV ECX,[ESI + 0x1c] ; PUSH ECX
    MOV dword ptr [ESI + 0xb0],0x0 ; MOV [ESI + 0xb4],EDI ; MOV [ESI + 0xac],EAX
    MOV [0x00731010],EAX               ; the rate, also the global mirror
    CALL 0x0040a040                    ; cdecl, one word the caller cleans
    MOV EDX,EDI ; SUB EDX,[0x00883d68] ; ADD ESP,0x4 ; CMP EDX,0x2710 ; JBE near
      MOV [0x00883d68],EDI             ; past 0x2710: the global stamp ...
      MOV [0x00883d48],EAX             ; ... and the global max take the answer
    below/near: ADD dword ptr [ESI + 0xb0],0x1   ; the count restarts at 1
      CMP EAX,[0x00883d48] ; JBE out ; MOV [0x00883d48],EAX   ; the max grows
    out: POP EDI ; RET

So the game object carries the rate at +0xac, the frame count at +0xb0 and
the last stamp at +0xb4; the argument at +0x1c goes to `FUN_0040a040` (the
protected-dword accessor: the dword at +0x17a8 under the critical section
at +4, of 0x74f104 when the argument is 0 — net-join.md records it for the
orphan `FUN_0052dba0`, which pairs it with `DAT_00883d48`). Below 0x3e8 of
elapsed the function only counts and hands back the tick; at 0x3e8 or above
it stores the rate into +0xac and `DAT_00731010`, restarts the count (which
ends at 1) and the stamp, asks `FUN_0040a040` for its answer and then
updates the globals: when `tick - DAT_00883d68` is past 0x2710 both globals
take the tick and the answer, otherwise the answer only grows
`DAT_00883d48`. The answer reaches EAX and with it the return on the
sampling arm; the count arm returns the tick itself.

The tick comes from `GetTickCount` through the IAT slot 0x6cc260, which the
case points at a `mov eax,[stamp]; ret` stub (the `_clientfn_rig.py`
pattern) whose stamp dword the case sets. `FUN_0040a040` is hooked
(`machine.hook`, nstack 0: a bare RET whose one word the caller cleans with
`ADD ESP,4`); it records its argument and hands back 0x7b. The observables
of a case are those events, `EAX`, the three game-object fields and the
three globals. The fixed cases put the count arm, the 0x3e8 boundary, both
window arms (0x2710 exact and past), a wrapped elapsed (tick below the
stamp), a wrapped count product, a zero count, a zero +0x1c and a max that
keeps. `--mutation-check` plants one defect at a time in the model.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x52D720
TIME_GET_TIME = 0x6CC260                 # the IAT slot of GetTickCount
RATE_GET = 0x40A040                      # FUN_0040a040, the protected dword
RATE_RETURN = 0x7B                       # what the accessor hook hands back
RATE_FIELD = 0xAC                        # the rate, the count, the stamp
COUNT_FIELD = 0xB0
LAST_FIELD = 0xB4
ARG_FIELD = 0x1C
GLOBAL_RATE = 0x731010                   # the rate mirror
GLOBAL_MAX = 0x883D48                    # the growing global answer
GLOBAL_LAST = 0x883D68                   # its stamp
ELAPSED_MIN = 0x3E8                      # 1000 ms
WINDOW = 0x2710                          # 10000 ms
MASK = 0xFFFFFFFF
STRUCT_SIZE = 0x2000
CALL_LIMIT = 100000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class Rig:
    """One emulator; each case writes the tick, the game object and the three
    globals, then calls the function with the game object in ESI."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.stamp = self.machine.alloc(4)
        stub = self.machine.alloc(8)
        self.machine.mu.mem_write(stub, b"\xa1" + self.stamp.to_bytes(4, "little")
                                  + b"\xc3")
        self.machine.w32(TIME_GET_TIME, stub)
        self.machine.hook(RATE_GET, self.on_rate, 0)
        self.struct = self.machine.alloc(STRUCT_SIZE)
        self.events = None

    def on_rate(self, e):
        self.events.append(("rate_call", e.arg(0)))
        return RATE_RETURN

    def run(self, case):
        """(tick, rate_in, count_in, last_in, arg1c, g_rate, g_max, g_last):
        set the case up, call FUN_0052d720 and return what it did."""
        (tick, rate_in, count_in, last_in, arg1c, g_rate, g_max,
         g_last) = case
        machine = self.machine
        machine.w32(self.stamp, tick)
        machine.w32(self.struct + ARG_FIELD, arg1c)
        machine.w32(self.struct + RATE_FIELD, rate_in)
        machine.w32(self.struct + COUNT_FIELD, count_in)
        machine.w32(self.struct + LAST_FIELD, last_in)
        machine.w32(GLOBAL_RATE, g_rate)
        machine.w32(GLOBAL_MAX, g_max)
        machine.w32(GLOBAL_LAST, g_last)
        self.events = []
        answer = machine.call(FUNC, regs={"esi": self.struct}, limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return {
            "eax": answer,
            "events": list(self.events),
            "struct": (machine.r32(self.struct + RATE_FIELD),
                       machine.r32(self.struct + COUNT_FIELD),
                       machine.r32(self.struct + LAST_FIELD)),
            "globals": (machine.r32(GLOBAL_RATE), machine.r32(GLOBAL_MAX),
                        machine.r32(GLOBAL_LAST)),
        }


def model(case, mutation=None):
    """What the disassembly says the case does, with one defect planted."""
    (tick, rate_in, count_in, last_in, arg1c, g_rate, g_max,
     g_last) = case
    elapsed = (tick - last_in) & MASK
    signed = mutation == "signed_elapsed" and elapsed >= 0x80000000
    if elapsed < ELAPSED_MIN or signed:
        count_out = (count_in + 1) & MASK
        eax = 0 if mutation == "path_a_eax_zero" else tick
        return {"eax": eax, "events": [],
                "struct": (rate_in, count_out, last_in),
                "globals": (g_rate, g_max, g_last)}
    total = (count_in * 0x3E8) & MASK
    if mutation == "rate_mult_off":
        total = count_in * 0x3E8                     # the wrap dropped
    rate = total // elapsed
    if mutation == "rate_off_by_one":
        rate += 1
    count_out = (count_in + 1) & MASK if mutation == "count_not_reset" else 1
    last_out = last_in if mutation == "last_not_updated" else tick
    rate_field = rate_in if mutation == "rate_not_stored" else rate
    g_rate_out = g_rate if mutation == "global_rate_not_stored" else rate
    if mutation == "rate_call_dropped":
        events = []
    else:
        events = [("rate_call", 0 if mutation == "rate_arg_zero" else arg1c)]
    answer = tick if mutation == "ret_eax_tick" else RATE_RETURN
    delta = (tick - g_last) & MASK
    if delta > WINDOW or (mutation == "window_off_by_one" and delta == WINDOW):
        g_last_out = tick                            # the far window arm
        g_max_out = answer
    else:
        g_last_out = tick if mutation == "window_always_stores" else g_last
        if mutation == "max_not_updated" or answer <= g_max:
            g_max_out = g_max
        else:
            g_max_out = answer
    return {"eax": answer, "events": events,
            "struct": (rate_field, count_out, last_out),
            "globals": (g_rate_out, g_max_out, g_last_out)}


MUTATIONS = (
    "signed_elapsed",
    "path_a_eax_zero",
    "count_not_reset",
    "last_not_updated",
    "rate_not_stored",
    "global_rate_not_stored",
    "rate_off_by_one",
    "rate_mult_off",
    "rate_call_dropped",
    "rate_arg_zero",
    "ret_eax_tick",
    "window_off_by_one",
    "window_always_stores",
    "max_not_updated",
)

OBSERVABLES = ("eax", "events", "struct", "globals")


def fixed_cases(rig):
    """The twelve hand-picked cases: the count arm, the 0x3e8 boundary, both
    window arms, the wrapped elapsed and the wrapped count product."""
    return [
        (0x1000, 7, 5, 0xE00, 0x5150, 0x11, 0x33, 0x22),        # count arm
        (0x1000, 3, 2, 0xC18, 0x5150, 0, 0x200, 0),             # 0x3e8 exact
        (0x4000, 9, 40, 0x3C18, 0x77, 0xDEADBEEF, 0x10, 0),     # far window
        (0x3000, 0, 25, 0x2C18, 0, 0x55, 0x99, 0x8F0),          # 0x2710 exact
        (0x2000, 0x999, 0, 0x1C18, 0x12345678, 0, 0x10, 0x100), # max grows
        (0x5000, 0, 0x100, 0x4C18, 0x5150, 0x77, 0x200, 0x2710),
        (0x10, 1, 0x12345, 0x80000010, 0x99, 0, 0, 0),          # wrapped elapsed
        (0x10000, 0, 0x04000000, 0xFC18, 0x5150, 0, 0, 0),      # wrapped product
        (0x8000, 0x1234, 0x7FFFFFFF, 0x7C18, 0, 0x99, 0x7B, 0x800),
        (0x900, 0x42, 0, 0x700, 0x2A, 0x77, 0x10, 0x20),        # count arm, 0
        (0x6000, 0x555, 10, 0x5C18, 0x5150, 0xDEAD, 0x7B, 0x5000),  # max keeps
        (0xF0000000, 0, 0x100000, 0xEFFFFC18, 0x5150, 0, 0, 0),
    ]


def random_case(rng, rig):
    tick = rng.randrange(0, 1 << 32)
    rate_in = rng.randrange(0, 1 << 24)
    count_in = rng.randrange(0, 1 << 32)
    last_in = rng.randrange(0, 1 << 32)
    arg1c = rng.choice([0, 0x5150, 0x77, 0x12345678, 0x2A])
    g_rate = rng.randrange(0, 1 << 24)
    g_max = rng.choice([0, RATE_RETURN, rng.randrange(0, 1 << 24)])
    g_last = rng.choice([tick, (tick - rng.randrange(0, 0x3000)) & MASK,
                         rng.randrange(0, 1 << 32)])
    return (tick, rate_in, count_in, last_in, arg1c, g_rate, g_max, g_last)


def describe(key, got, want):
    if key in ("struct", "globals"):
        for i, (left, right) in enumerate(zip(got, want, strict=True)):
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"{key} got={got!r} want={want!r}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"event[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} frame_rate_sample")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()