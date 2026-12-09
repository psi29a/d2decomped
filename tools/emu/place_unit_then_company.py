# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0054e260 (place an object through one factory, then give it its company) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python place_unit_then_company.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0054e260

`FUN_0054e260` (`0x54e260..0x54e298`) takes EAX and EBX in registers plus one stack dword (`ret 4`). It asks the object
factory for a unit, and when that comes back non-zero it hands the unit to the champion-company routine:

    created = FUN_005a43e0(ECX = arg, stack: EBX, EAX, 1, 0, 0, 1)     ; ret 0x18 over six dwords
    if created == 0:  return created         ; the zero it already holds; no other call runs
    FUN_0054e1e0(ESI = created, ECX = arg, stack: EAX, EBX)           ; ret 8 over two dwords
    return 1

`FUN_005a43e0` and `FUN_0054e1e0` are the objgroups pair monsters.md documents (a unique or champion at a spot at :265,
then `rand(3) + 1` more of it at :283); both are hooked here with per-case values. XrefsTo found no reference to this
code (measured 2026-12-09), so what EAX and EBX would have carried in real use is unknown.

```sh
cd tools/emu
.venv/bin/python place_unit_then_company.py --exe /path/to/game.exe --mutation-check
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
FUNC = 0x54E260

FACTORY = 0x5A43E0                   # ret 0x18: six stack dwords, ECX carrying this function's own argument
COMPANY = 0x54E1E0                   # ret 8: two stack dwords, the unit in ESI
FACTORY_TAIL = (1, 0, 0, 1)          # the four constants after EBX and EAX

WATCH_BYTES = 32                     # a block watched for writes; nothing here should touch memory


def pattern(seed):
    """The watched block: words with no zero in them, so a written 0 shows anywhere."""
    return bytes((((i * 13 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(WATCH_BYTES))


class Rig:
    """One emulator per case; each callee records what reached it and answers with the case's value."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.watch = self.machine.alloc(WATCH_BYTES)
        self.calls = {}
        self.events = []
        self.machine.hook(FACTORY, self.on_factory, 6)
        self.machine.hook(COMPANY, self.on_company, 2)

    def on_factory(self, e):
        words = tuple(e.arg(index) & 0xFFFFFFFF for index in range(6))
        self.events.append(("factory", e.mu.reg_read(U.UC_X86_REG_ECX) & 0xFFFFFFFF, words))
        return self.calls["created"] & 0xFFFFFFFF

    def on_company(self, e):
        words = (e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF)
        self.events.append(("company", e.mu.reg_read(U.UC_X86_REG_ESI) & 0xFFFFFFFF,
                            e.mu.reg_read(U.UC_X86_REG_ECX) & 0xFFFFFFFF, words))
        return 0x5A5A_5A5A

    def run(self, case):
        (arg_word, eax_in, ebx_in, created, seed) = case
        machine = self.machine
        machine.mu.mem_write(self.watch, pattern(seed))
        self.calls = {"created": created & 0xFFFFFFFF}
        self.events = []
        eax = machine.call(FUNC, arg_word & 0xFFFFFFFF, regs={"EAX": eax_in & 0xFFFFFFFF, "EBX": ebx_in & 0xFFFFFFFF},
                           limit=1000)
        return {"events": tuple(self.events), "eax": eax & 0xFFFFFFFF,
                "watch": bytes(machine.mu.mem_read(self.watch, WATCH_BYTES)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP)}


def want_return(case, mutation=None):
    """What the function should leave in EAX, from the case alone."""
    created = case[3] & 0xFFFFFFFF
    if mutation == "create_call_dropped":            # the factory never runs, so EAX keeps what the caller gave
        return case[1] & 0xFFFFFFFF
    if mutation == "failure_returns_one":            # the zero path answers 1 as well
        return 1
    if mutation == "success_returns_zero" and created != 0:
        return 0
    return 1 if created != 0 else created            # otherwise: 1 on success, the zero it already holds


def expected_events(case, mutation=None):
    """Which callees run and what they receive; the two argument-shape mutants change one event's contents."""
    (arg_word, eax_in, ebx_in, created) = case[:4]
    if mutation == "create_call_dropped":
        return ()
    events = [("factory", arg_word & 0xFFFFFFFF, ((ebx_in & 0xFFFFFFFF), (eax_in & 0xFFFFFFFF)) + FACTORY_TAIL)]
    if created == 0:
        return tuple(events)
    unit = eax_in & 0xFFFFFFFF if mutation == "company_receives_the_input_eax" else created & 0xFFFFFFFF
    words = ((ebx_in & 0xFFFFFFFF), (eax_in & 0xFFFFFFFF))
    if mutation == "company_stack_words_swapped":
        words = (words[1], words[0])
    events.append(("company", unit, arg_word & 0xFFFFFFFF, words))
    return () if mutation == "company_call_dropped" else tuple(events)


MUTATIONS = ("failure_returns_one", "success_returns_zero", "create_call_dropped", "company_call_dropped",
             "company_receives_the_input_eax", "company_stack_words_swapped")


def cases(count, seed):
    """A zero result beside non-zero ones, and inputs whose two registers differ so a swap shows."""
    rng = random.Random(seed)
    fixed = [(0x7000_0000, 0, 0, 0, 1), (0x7000_0000, 5, 6, 1, 2), (0x7000_0000, 5, 6, 0, 3),
             (0x7000_0000, 9, 8, 2, 4), (1, 0xFFFF_FFFF, 0x8000_0000, 0x1234, 5)]
    extra = [(rng.choice([0, 0x7000_0000, 1]), rng.getrandbits(32), rng.getrandbits(32),
              rng.choice([0, 0, 1, 2, 0x8000_0000]), rng.getrandbits(6)) for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000     # ret 4 over the frame and its argument
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        expected = expected_events(case, mutation)
        problems = []
        if got["events"] != expected:
            for index in range(max(len(got["events"]), len(expected))):
                left = got["events"][index] if index < len(got["events"]) else None
                right = expected[index] if index < len(expected) else None
                if left != right:
                    problems.append(f"events[{index}]: got={left!r} want={right!r}")
                    break
        want_eax = want_return(case, mutation)
        if got["eax"] != want_eax:
            problems.append(f"eax=0x{got['eax']:08x} want=0x{want_eax:08x}")
        if got["watch"] != pattern(case[4]):               # nothing in this function writes memory
            problems.append("the watched block changed")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if problems:
            return (f"case {number} arg={case[0]:#x} eax_in={case[1]:#x} ebx_in={case[2]:#x} created={case[3]:#x}: "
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} place_unit_then_company")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()