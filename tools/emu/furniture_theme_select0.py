# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005523c0 (a room theme selector that forwards to the furniture engine with choice 0) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python furniture_theme_select0.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005523c0

`FUN_005523c0` (`0x5523c0..0x5523d9`, 25 bytes) takes ECX and EDX in registers plus one stack dword (`ret 4`). It
forwards the three arguments to `FUN_00552200`, the shared room-theme furniture engine, with EAX =
0 as its choice value, and it answers 1 whatever that engine returns:

    push [ebp+8]          ; the stack argument (a room record buffer from the caller)
    push edx / push ecx   ; so the engine sees ECX first, then EDX, then the buffer at [ebp+0x10]
    xor eax,eax           ; choice 0: the engine indexes DAT_0x731ea0 by parity + 0*2 (objects 104/105)
    call FUN_00552200     ; ret 0xc, so it pops those three dwords itself
    mov eax,1 / pop ebp / ret 4

`FUN_00552200` steps the object seed and picks one of the four objects at DAT_0x731ea0 (objects.txt 104..107, the two
ArmorStand rows A3/A4 and the two WeaponRack rows W1/W2); choice 0 keeps it on the pair's first half. The engine is
hooked here with per-case values so this oracle checks only what this function itself does: which words reach the
engine, in which stack slots, the choice value in EAX, and the answer it leaves behind.

The room-theme table at 0x731e68 points at this code through its entry for theme index 5 (flag 1 then the pointer,
stride 8), read by the picker FUN_00552400; per bugs.md #37 that dispatch does not pass its check with the stock
Levels.txt masks, so nothing in a plain 1.14d game reaches this function (XrefsTo found no code reference, and a scan
of the initialized data sections for absolute dwords found only the table slot at 0x731e94; measured 2026-12-09).

`machine.call` here leaves EAX at CALLER_EAX so a model where the `xor eax,eax` never runs shows: the engine would
then see that word as its choice instead of 0.

```sh
cd tools/emu
.venv/bin/python furniture_theme_select0.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5523C0

ENGINE = 0x552200                  # ret 0xc: three stack dwords (ECX, EDX and the caller's buffer)
ENGINE_RET_TAIL = 3

CALLER_EAX = 0xDEAD_BEEF           # what EAX would carry into a model where the choice word is not zeroed
WATCH_BYTES = 16                   # a block watched for writes; nothing here should touch memory


def caller_sp():
    """The ESP machine.call starts from, before it pushes the return magic and the argument."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def engine_entry_sp():
    """Where ESP stands at engine entry: the frame, the three pushed dwords and the return address."""
    return caller_sp() - 8 - 4 - 12 - 4


def pattern(seed):
    """The watched block and the argument buffer: words with no zero in them, so a written 0 shows anywhere."""
    return bytes((((i * 13 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(WATCH_BYTES))


class Rig:
    """One emulator per case; the engine records what reached it and answers with the case's value."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.watch = self.machine.alloc(WATCH_BYTES)
        self.buf = self.machine.alloc(WATCH_BYTES * 2)
        self.calls = {}
        self.events = []
        self.machine.hook(ENGINE, self.on_engine, ENGINE_RET_TAIL)

    def on_engine(self, e):
        words = tuple(e.arg(index) & 0xFFFFFFFF for index in range(ENGINE_RET_TAIL))
        self.events.append(("engine", e.mu.reg_read(U.UC_X86_REG_EAX) & 0xFFFFFFFF, e.mu.reg_read(U.UC_X86_REG_ESP) & 0xFFFF_FFFF, words))
        return self.calls["engine_result"] & 0xFFFFFFFF

    def run(self, case):
        (ecx_in, edx_in, buf_word, engine_result, seed) = case
        machine = self.machine
        machine.mu.mem_write(self.watch, pattern(seed))
        machine.mu.mem_write(self.buf, pattern(seed + 7) * 2)
        self.calls = {"engine_result": engine_result & 0xFFFFFFFF}
        self.events = []
        eax = machine.call(FUNC, buf_word, ecx=ecx_in & 0xFFFFFFFF, edx=edx_in & 0xFFFFFFFF,
                           regs={"EAX": CALLER_EAX}, limit=1000)
        return {"events": tuple(self.events), "eax": eax & 0xFFFFFFFF,
                "watch": bytes(machine.mu.mem_read(self.watch, WATCH_BYTES)),
                "buf": bytes(machine.mu.mem_read(self.buf, WATCH_BYTES * 2)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP), "ebp": machine.mu.reg_read(U.UC_X86_REG_EBP)}


def want_return(case):
    """The answer this function leaves: always 1, whatever the engine gave back."""
    return 1


def expected_events(case):
    """One engine call carrying ECX, EDX and the stack argument; nothing else runs."""
    (ecx_in, edx_in, buf_word) = case[:3]
    return (("engine", 0, engine_entry_sp(), (ecx_in & 0xFFFFFFFF, edx_in & 0xFFFFFFFF, buf_word & 0xFFFFFFFF)),)


MUTATIONS = ("choice_keeps_the_callers_eax", "register_words_swapped", "buffer_slot_dropped", "engine_call_dropped")


def cases(count, seed):
    """Inputs whose registers and buffer all differ from each other, so any mix-up shows."""
    rng = random.Random(seed)
    fixed = [(0x1234_5678, 0x9ABC_DEF0, 0x7000_1234, 0, 1), (0xFFFF_FFFF, 0x8000_0000, 1, -1, 2),
             (0, 1, 0x7000_5678, 7, 3)]
    extra = [(rng.getrandbits(32), rng.getrandbits(32), rng.choice([0, 1, 0x7000_1234]),
              rng.choice([0, -1, 0x5A5A_5A5A, rng.getrandbits(32)]), rng.getrandbits(6)) for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = caller_sp()                                       # ret 4 over the frame and its argument
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        problems = []

        if mutation == "choice_keeps_the_callers_eax":               # a model where the XOR never runs
            expected = (("engine", CALLER_EAX, engine_entry_sp(), (case[0] & 0xFFFFFFFF, case[1] & 0xFFFFFFFF, case[2] & 0xFFFFFFFF)),)
        elif mutation == "register_words_swapped":                   # a model where EDX and ECX trade places
            ecx_in, edx_in, buf_word = case[:3]
            expected = (("engine", 0, engine_entry_sp(), (edx_in & 0xFFFFFFFF, ecx_in & 0xFFFFFFFF, buf_word & 0xFFFFFFFF)),)
        elif mutation == "buffer_slot_dropped":                      # a model where the stack argument is never pushed
            expected = (("engine", 0, engine_entry_sp(), (case[0] & 0xFFFFFFFF, case[1] & 0xFFFFFFFF, 0)),)
        elif mutation == "engine_call_dropped":                      # a model where the engine is never called
            expected = ()
        else:
            expected = expected_events(case)

        if got["events"] != expected:
            for index in range(max(len(got["events"]), len(expected))):
                left = got["events"][index] if index < len(got["events"]) else None
                right = expected[index] if index < len(expected) else None
                if left != right:
                    problems.append(f"events[{index}]: got={left!r} want={right!r}")
                    break

        want_eax = want_return(case)
        if got["eax"] != want_eax:
            problems.append(f"eax=0x{got['eax']:08x} want=0x{want_eax:08x}")
        if got["watch"] != pattern(case[4]):                          # this function writes no memory of its own
            problems.append("the watched block changed")
        if got["buf"] != pattern(case[4] + 7) * 2:                    # nor does it touch the buffer it passes on
            problems.append("the argument buffer changed")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if got["ebp"] != 0:                                           # the caller's EBP, restored by pop ebp
            problems.append(f"ebp=0x{got['ebp']:08x} want the caller's (0 here)")
        if problems:
            return (f"case {number} ecx={case[0]:#x} edx={case[1]:#x} buf={case[2]:#x} engine_result={case[3]:#x}: "
                    + "; ".join(problems[:2]))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=1)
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

    sweep = cases(args.count, args.seed)
    difference = check(exe, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} furniture_theme_select0")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()