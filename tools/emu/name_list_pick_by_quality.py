# SPDX-License-Identifier: GPL-3.0-or-later
"""The name-list pick by item quality, against a model from game.exe 1.14d's
disassembly.

Run: cd tools/emu && .venv/bin/python name_list_pick_by_quality.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005c1bc0

`FUN_005c1bc0` (37 bytes, RET at 0x5c1be4 and 0x5c1bdd) takes ECX an item
pointer and EDX a name-list selector, and forwards to three callees:

    005c1bc0  PUSH ESI / PUSH EDI / MOV ESI,ECX / PUSH ESI / MOV EDI,EDX
    005c1bc7  CALL d2d_item_data_30          ; the item pointer on the stack
    005c1bcc  CMP AX,0x1
    005c1bd0  PUSH ESI                       ; the item pointer again
    005c1bd1  MOV ECX,EDI                    ; the selector from EDX into ECX
    005c1bd3  JC 0x005c1bdd                  ; unsigned AX < 1, i.e. AX == 0
      zero:   CALL FUN_005c19a0              ; the zero-quality name-list selector
      else:   CALL FUN_005c1ab0              ; the other one

`d2d_item_data_30` is the getter names.tsv describes as "item data word +0x30";
drops.md's rare roll reads it on items and names.tsv calls a zero at that word
low quality (005c2fb0). `FUN_005c1ab0`/`FUN_005c19a0` are the two name-list
selectors drops.md reads around the rare roll: FUN_005c1bf0 calls ab0 with ECX 1
then 0 over the RarePrefix and RareSuffix rows, so the pair takes the same
selector value that arrives here in EDX. Both bodies share one shape (a 0x1008
stack frame, then FUN_00634250 with the selector) and every RET they hold is
`RET 4`, like d2d_item_data_30: each takes the pushed item pointer as its stack
argument and pops it. The callers confirm the reading — XrefsTo shows two, both
naming one item twice with EDX 1 then 0 and testing each returned row for zero:
FUN_00565ab0 at 0x565ec7/0x565ed3 behind a `[item+6] == 9` type gate, and
FUN_00557450 at 0x55782e/0x55783a (the item factory drops.md documents).

The function writes nothing of its own; it returns the selector's answer in EAX
untouched.

tools/emu/name_list_pick_by_quality.py runs game.exe's code and stubs the three
callees at their first instruction with UC_HOOK_CODE: each callback logs the call
kind, the pointer or selector it received, pushes a per-case answer into EAX, and
hands control back to its caller with ESP advanced by four — the shape the
callees' `RET 4` gives against the item pointer the function pushed for them.
Patching function bodies instead leaves stale translated code behind on later
runs of one emulator (see run_start_state_reset.py), so nothing under test is
rewritten after the start. Each case varies the quality answer, the selector and
both selectors' answers; the observables are the ordered events (the pointer
d2d_item_data_30 saw, then each callee with the selector it got) and the returned
EAX. The first fixed case fires each of the six model-only mutants
(`data30_call_dropped`, `quality_branch_swapped`, `selector_value_inverted`,
`item_arg_forwarded_wrong`, `result_answer_hardcoded`, `data30_called_twice`), so
a single-case run covers the set.

Trace date: 2026-12-13.
"""
import argparse
import hashlib
import os
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5C1BC0              # the pick itself; thiscall, RET with no pop
DATA30 = 0x62A670            # d2d_item_data_30: item data word +0x30 (the quality)
SELECT_RARE = 0x5C1AB0       # FUN_005c1ab0, the nonzero-quality selector
SELECT_ZERO = 0x5C19A0       # FUN_005c19a0, the zero-quality selector

CASES = [                    # (quality answer, selector, rare answer, zero answer)
    (0, 1, 7, 3),            # first fires each mutant on its own
    (5, 0, 4, 9),
    (1, 1, 2, 8),
    (0, 0, 6, 5),
]

MUTATIONS = ("data30_call_dropped", "quality_branch_swapped", "selector_value_inverted",
             "item_arg_forwarded_wrong", "result_answer_hardcoded", "data30_called_twice")


class Rig:
    """One emulator per case with entry hooks over the three callees."""

    def __init__(self, exe):
        self.exe = str(exe)
        self.events = []
        self.quality = 0
        self.answers = {SELECT_RARE: 0, SELECT_ZERO: 0}
        e = emu.Emu(exe)
        for address in (DATA30, SELECT_RARE, SELECT_ZERO):
            e.mu.hook_add(UC_HOOK_CODE, self._stub_callee, begin=address, end=address)
        self.e = e

    def _stub_callee(self, mu, address, size, user):
        if address == DATA30:
            item = self.e.arg(0)              # the pushed pointer at entry
            self.events.append(("data30", item))
            value = self.quality & 0xFFFF     # the real body returns a word in AX
        else:
            selector = mu.reg_read(UC_X86_REG_ECX)
            self.events.append(("select", (address, selector)))
            value = self.answers[address]
        mu.reg_write(UC_X86_REG_EAX, value & 0xFFFFFFFF)
        esp = mu.reg_read(UC_X86_REG_ESP)     # [ESP] is the caller's address here
        ret = self.e.r32(esp)
        mu.reg_write(UC_X86_REG_ESP, esp + 8)   # RET 4 shape: return address plus the pushed item
        mu.reg_write(UC_X86_REG_EIP, ret)

    def run(self, quality, selector, rare_answer, zero_answer):
        self.quality = quality
        self.answers = {SELECT_RARE: rare_answer, SELECT_ZERO: zero_answer}
        self.events = []
        item = self.e.alloc(0x60)             # a synthetic item buffer; the bodies never run
        eax = self.e.call(FUNC, ecx=item, edx=selector, limit=10_000)
        return eax, list(self.events), item


# ---- the model ----------------------------------------------------------------


def model_case(case, mutation=None, item=0):
    """The ordered events and the EAX a port with this mutant would leave."""
    quality, selector, rare_answer, zero_answer = case
    if mutation == "data30_call_dropped":
        side, events = 1, []                  # pretend the getter always said nonzero
    else:
        side = (0 if quality == 0 else 1) ^ int(mutation == "quality_branch_swapped")
        arg = selector if mutation == "item_arg_forwarded_wrong" else item
        events = [("data30", arg)]
        if mutation == "data30_called_twice":
            events.append(("data30", arg))
    kind = SELECT_RARE if side else SELECT_ZERO
    sel_passed = (selector ^ 1) & 0xFF if mutation == "selector_value_inverted" else selector
    events.append(("select", (kind, sel_passed)))
    answer = rare_answer if side else zero_answer
    eax = 1 if mutation == "result_answer_hardcoded" else answer
    return tuple(events), (kind, sel_passed), eax


def observed_key(event):
    """The comparison shape: the getter's pointer, then (callee, selector) for a pick."""
    return event if event[0] == "data30" else ("select", event[1])


def check(rig, count, mutation=None):
    """Run the fixed cases in rotation; return a message on the first
    difference between the run and the model, else None."""
    rig.cases_run = count
    for number in range(count):
        case = CASES[number % len(CASES)]
        eax, events, item = rig.run(*case)
        want_events, (want_kind, want_sel), want_eax = model_case(case, mutation, item)
        got_events = tuple(observed_key(e) for e in events)
        if got_events != want_events:
            return f"case {number} FUN_{FUNC:08x}: events got={got_events} want={want_events}"
        if got_events and got_events[-1] != ("select", (want_kind, want_sel)):
            return f"case {number} FUN_{FUNC:08x}: select got={got_events[-1]} want={(want_kind, want_sel)}"
        if eax != want_eax:
            return f"case {number} FUN_{FUNC:08x}: eax got={eax:#x} want={want_eax:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    data = exe.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()