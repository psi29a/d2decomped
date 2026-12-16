# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00515530 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sample_create.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00515530

`FUN_00515530` (0x515530..0x5155c1, 146 bytes, bare `RET`, two saved
registers), the sound sample constructor (`sample_create`) of
`Src\D2SoundSmp.cpp`:

    PUSH EBX ; PUSH ESI ; MOV EBX,ECX ; MOV ESI,EBX ; AND ESI,0x2
    MOV dword ptr [0x881804],EDX
    JZ no_gate                     ; flags bit 1 clear: no gate
    CALL 0x513b60                  ; DAT_0088176c (sound_get_88176c)
    TEST EAX,EAX ; JZ fail         ; no 3D provider: fail
    TEST ESI,ESI ; JZ go
    TEST BL,0x1 ; JNZ fail         ; bit 0 on top of bit 1: fail
    no_gate:
    PUSH 0x0 ; PUSH 0x1d9 ; MOV EDX,0x6deaec ; MOV ECX,0x60
    CALL 0x40b380                  ; the sample, 0x60 bytes (RET 8)
    PUSH 0x60 ; MOV ESI,EAX ; PUSH 0x0 ; PUSH ESI
    CALL 0x681ef0 ; ADD ESP,0xc    ; (sample, 0, 0x60), cdecl
    PUSH EBX ; MOV EAX,ESI
    CALL 0x5153c0                  ; init the sample (thiscall, flags; RET 4)
    TEST EAX,EAX ; JNZ done
    PUSH EAX ; PUSH 0x1e0 ; MOV EDX,0x6deaec ; MOV ECX,ESI
    CALL 0x40b3c0                  ; free the sample (RET 8)
    fail: POP ESI ; XOR EAX,EAX ; POP EBX ; RET
    done: PUSH 0x88174c ; CALL [0x6cc218]      ; EnterCriticalSection
          MOV EDX,ESI ; MOV ECX,0x881808
          CALL 0x516950                        ; list add at 0x881808
          PUSH 0x88174c ; CALL [0x6cc214]      ; LeaveCriticalSection
          MOV EAX,ESI ; POP ESI ; POP EBX ; RET

So ECX is the flags word and EDX a payload stored unconditionally at
`DAT_00881804`. Flags bit 1 gates the call on `DAT_0088176c` (the 3D
provider, `sound_get_88176c`) being nonzero, and with bit 1 set a bit 0
refuses the call. The sample is a 0x60-byte allocation named with the module
string at 0x6deaec (`.\Src\D2SoundSmp.cpp`) and the line numbers 0x1d9 /
0x1e0; `FUN_005153c0` initialises it (the format fill reads bit 0 of the
flags for its rate choice) and a zero result frees it again. A pass adds the
sample to the list at 0x881808 under the 0x88174c lock and returns the
sample; a fail returns 0. XrefsTo 0x515530 on 2026-12-16 lists three calls:
`d2d_ui_sounds_init` at 0x514dea (the eight UI samples, flags 1 for the
first four and 0 for the rest, payload 0), `FUN_00514780` at 0x51479c
(flags 1, its own argument as the payload) and `FUN_004dfaa0` at 0x4dfb18
(the slot kinds, payload `DAT_007c8a70`).

The hooks stand in for the callees: the allocator hands back a prepared
buffer, the fill and the free record their words, the init returns the case's
controlled result, the list add records (list, sample), and the two
critical-section imports run through the harness stubs. `FUN_00513b60` runs
for real over the `DAT_0088176c` the case primes. Observables: EAX, the
`DAT_00881804` word and the ordered callee log. `--mutation-check` plants
one defect at a time in the model, or in the compared answers.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x515530
MASK = 0xFFFFFFFF
CALL_LIMIT = 20_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ALLOC = 0x40B380
FILL = 0x681EF0
INIT = 0x5153C0
FREE = 0x40B3C0
INSERT = 0x516950
SIZE = 0x60
FILE_STR = 0x6DEAEC
LINE_ALLOC = 0x1D9
LINE_FREE = 0x1E0
G76C = 0x88176C
G804 = 0x881804
LIST = 0x881808
PRESET = 0xDEADBEEF


def model(flags, payload, g76c, init_ret, obj, mutation=None):
    """What the disassembly says the case answers, with one defect planted.
    obj is the buffer the allocator hook hands out."""
    flags &= MASK
    gated = False
    if flags & 2:
        if mutation == "gate76c_ignore":
            gated = False
        elif mutation == "gate76c_ne":
            gated = (g76c & MASK) != 0
        else:
            gated = (g76c & MASK) == 0
        if not gated:
            if mutation == "gate_bit0_swap":
                gated = bool(flags & 2)
            else:
                gated = bool(flags & 1)
    log = []
    eax = 0
    if not gated:
        if mutation != "alloc_skipped":
            log.append(("alloc", SIZE, FILE_STR, LINE_ALLOC, 0))
        log.append(("fill", obj, 0, SIZE))
        log.append(("init", obj, flags))
        ok = (init_ret & MASK) != 0
        if mutation == "init_zero_pass":
            ok = True
        elif mutation == "init_one_only":
            ok = (init_ret & MASK) == 1
        if ok:
            if mutation != "insert_skipped":
                log.append(("insert", LIST, obj))
            eax = obj
        elif mutation != "free_skipped":
            log.append(("free", obj, FILE_STR, LINE_FREE, 0))
    g804 = payload & MASK
    if mutation == "payload_off":
        g804 = (g804 + 1) & MASK
    return {"eax": eax, "g804": g804, "log": log}


class Rig:
    """One emulator; the hooks stay planted and each case primes the globals,
    arms the init result and calls FUN_00515530 with its two registers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.init_ret = 0
        self.obj = 0
        m = self.machine
        m.hook(ALLOC, self._alloc, 2)
        m.hook(FILL, self._fill, 0)
        m.hook(INIT, self._init, 1)
        m.hook(FREE, self._free, 2)
        m.hook(INSERT, self._insert, 0)

    def _alloc(self, e):
        self.log.append(("alloc", e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return self.obj

    def _fill(self, e):
        self.log.append(("fill", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def _init(self, e):
        self.log.append(("init", e.mu.reg_read(UC_X86_REG_EAX), e.arg(0)))
        return self.init_ret

    def _free(self, e):
        self.log.append(("free", e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0

    def _insert(self, e):
        self.log.append(("insert", e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def run(self, case):
        """(flags, payload, g76c, init_ret): call and return EAX, the
        DAT_00881804 word, the ordered callee log and the sample buffer."""
        flags, payload, g76c, init_ret = case
        machine = self.machine
        machine.w32(G804, PRESET)
        machine.w32(G76C, g76c & MASK)
        self.log = []
        self.init_ret = init_ret & MASK
        obj = machine.alloc(SIZE)
        machine.mu.mem_write(obj, b"\x5a" * SIZE)
        self.obj = obj
        answer = machine.call(FUNC, ecx=flags & MASK, edx=payload & MASK,
                              limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return {"eax": answer & MASK, "g804": machine.r32(G804),
                "log": list(self.log), "obj": obj}


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


CHECK_MUTATIONS = ("eax_off", "g804_sentinel", "log_truncated", "log_reversed")

MUTATIONS = (
    "gate76c_ignore",
    "gate76c_ne",
    "gate_bit0_swap",
    "init_zero_pass",
    "init_one_only",
    "free_skipped",
    "insert_skipped",
    "alloc_skipped",
    "payload_off",
    "eax_off",
    "g804_sentinel",
    "log_truncated",
    "log_reversed",
)


def fixed_cases():
    """The twelve hand-picked cases: the gates with a pass and a fail on
    each side, the init refusal, the negative-but-nonzero init result and
    the flag shapes the three callers use."""
    return [
        (0, 0x11112222, 0, 1),             # no gate, pass
        (1, 0x33333333, 0, 1),             # bit 0 only, pass (FUN_00514780)
        (2, 0x44444444, 0, 1),             # bit 1 with no provider: fail
        (2, 0x55555555, 0x55555555, 1),    # gates passed, pass
        (3, 0x66666666, 0x66666666, 1),    # bit 0 on bit 1: fail
        (3, 0x77777777, 0, 1),             # provider gate first: fail
        (1, 0x23232323, 0x77777777, 0),    # init refusal: free, 0
        (0, 0x87654321, 0, 0),             # init refusal
        (2, 0x12121212, 0x99999999, 0),    # gates passed, init refusal
        (1, 0xABCDEF00, 0x77777777, 0x80000000),  # nonzero init: pass
        (4, 0xFFFFFFF0, 0x12345678, 7),    # bit 2 only: no gate, pass
        (6, 0x0000FFFF, 0x1234, 1),        # bits 1 and 2, pass
    ]


def random_case(rng):
    flags = rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0x12, 0x21,
                        rng.randrange(0, 256)])
    payload = rng.randrange(0, 0x100000000)
    g76c = rng.choice([0, rng.randrange(1, 0x100000000)])
    init_ret = rng.choice([0, 1, rng.randrange(1, 0x100000000)])
    return (flags, payload, g76c, init_ret)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        flags, payload, g76c, init_ret = case
        bent = None if mutation in CHECK_MUTATIONS else mutation
        want = model(flags, payload, g76c, init_ret, got["obj"], bent)
        if mutation == "eax_off":
            want["eax"] ^= 1
        elif mutation == "g804_sentinel":
            want["g804"] = PRESET
        elif mutation == "log_truncated":
            want["log"] = want["log"][:-1]
        elif mutation == "log_reversed":
            want["log"] = want["log"][::-1]
        for key in ("eax", "g804", "log"):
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sample_create")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()