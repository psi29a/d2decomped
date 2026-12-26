# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00450110 (gamedata_list_resize), the SGAMEDATA list resize.

    cd tools/emu && .venv/bin/python gamedata_list_resize.py --exe <game.exe> --mutation-check

# gaps-runs: 00450110

thiscall, ECX the object ([+0] its budget, [+4] the count, [+8] the data,
[+0xc] the stride) and one stack word the requested count (net-join.md:
TSExplicitList<SGAMEDATA>; FUN_004506b0 resizes it to four buckets). Growing
past the budget first asks FUN_0044df30 for a step when the stride is zero,
rounds the request up to a multiple of the step and reallocates through
FUN_0044fe10; every slot from the old count to the request is then filled
with 0xDDDDDDDD, a self-link at +4 and its complement at +8. Shrinking runs
each surplus slot through FUN_0044f8e0 and splices it out: the link at +4 is
stored through the target the +8 word names (its complement when negative,
otherwise the link minus the dword behind it), [link+4] takes the +8 word
and both are zeroed. The count always ends at the request; an equal request
calls nothing. Checked against game.exe only.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UcError
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "growth_step_when_block_set",
    "growth_round_down",
    "realloc_size_wrong",
    "realloc_always_on_grow",
    "grow_marker_wrong",
    "grow_self_link_missing",
    "grow_inverse_wrong",
    "grow_init_one_early",
    "drain_index_off_by_one",
    "drain_negative_link_not_complemented",
    "drain_positive_link_offset_wrong",
    "drain_zeroes_link_fields",
)

FUNC = 0x450110                 # thiscall, one stack word, ret 4
NAME = "gamedata_list_resize"
GROWTH_STEP = 0x44DF30          # (ECX object, count), ret 4: the array's growth step
REALLOCATE = 0x44FE10           # (ECX object, size), ret 4: reallocates the data
DRAIN_ENTRY = 0x44F8E0          # (ECX a slot as a list), plain RET
EMPTY_MARK = 0xDDDDDDDD
COUNT_AT = 4                    # [obj+4]: the count
DATA_AT = 8                     # [obj+8]: the data
BLOCK_AT = 0xC                  # [obj+0xc]: the stride; zero asks for a step


def base():
    """The stack top machine.call starts at; the function's ret 4 restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One run: an object's fields and, for a shrink, its slots' link words.

    slot_descs maps an entry index to its link words:
    {"l": offset of the link inside the data (0 = no link), "l4": the dword
    behind it, "neg_at": offset whose complement the +8 word names}.
    """

    def __init__(self, capacity=3, count=1, block=0, request=6, growth_answer=4,
                 slot_descs=None):
        self.capacity = capacity & 0xFFFFFFFF
        self.count = count & 0xFFFFFFFF
        self.block = block & 0xFFFFFFFF
        self.request = request & 0xFFFFFFFF
        self.growth_answer = growth_answer & 0xFFFFFFFF
        self.slot_descs = dict(slot_descs or {})

    def plant(self, machine):
        """The object and its data, with every link word resolved to addresses."""
        self.obj_ptr = machine.alloc(0x20)
        machine.mu.mem_write(self.obj_ptr, bytes(0x20))
        self.data_ptr = machine.alloc(0x1000)
        machine.mu.mem_write(self.data_ptr, b"\x41" * 0x1000)
        machine.w32(self.obj_ptr + 0x0, self.capacity)
        machine.w32(self.obj_ptr + COUNT_AT, self.count)
        machine.w32(self.obj_ptr + DATA_AT, self.data_ptr)
        machine.w32(self.obj_ptr + BLOCK_AT, self.block)
        self.slot_words = {}
        for index, desc in self.slot_descs.items():
            link = self.data_ptr + desc["l"] if desc["l"] else 0
            plus8 = (~((self.data_ptr + desc["neg_at"]) & 0xFFFFFFFF)) & 0xFFFFFFFF \
                if desc.get("neg_at") is not None else (desc.get("plus8", 0) & 0xFFFFFFFF)
            machine.w32(self.data_ptr + index * 12 + 4, link)
            machine.w32(self.data_ptr + index * 12 + 8, plus8)
            if link:
                machine.w32(link + 4, desc.get("l4", 0xC))
            self.slot_words[index] = (link, plus8, desc.get("l4", 0xC))


class Rig:
    """The three helpers recorded; the realloc hook moves the data as real would."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.grow_answer = 4
        machine.hook(GROWTH_STEP, self.on_growth_step, 1)
        machine.hook(REALLOCATE, self.on_reallocate, 1)
        machine.hook(DRAIN_ENTRY, self.on_drain, 0)

    def arm(self, grow_answer):
        self.grow_answer = grow_answer

    def on_growth_step(self, machine):
        self.events.append(("growth_step", machine.mu.reg_read(UC_X86_REG_ECX), machine.arg(0)))
        return self.grow_answer & 0xFFFFFFFF

    def on_reallocate(self, machine):
        obj = machine.mu.reg_read(UC_X86_REG_ECX)
        size = machine.arg(0)
        self.events.append(("realloc", obj, size))
        old_data = machine.r32(obj + DATA_AT)
        new_data = machine.alloc(0x1400)
        machine.mu.mem_write(new_data, bytes(machine.mu.mem_read(old_data, 0x400)))
        machine.w32(obj + DATA_AT, new_data)
        return 0

    def on_drain(self, machine):
        self.events.append(("drain", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0


def plan(case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim."""
    request, count = case.request, case.count
    events = []
    checks = []                                  # (addr-expression keys resolved in verify)

    if request > count:                          # growing
        inside_budget = case.capacity >= request and mutation != "realloc_always_on_grow"
        if inside_budget:                        # the budget covers it: no step, no realloc
            return events, checks
        if case.block == 0 or mutation == "growth_step_when_block_set":
            events.append(("growth_step", case.obj_ptr, request))
            step = case.growth_answer
        else:
            step = case.block
        size = request
        remainder = request % step if step else request
        if remainder and mutation != "growth_round_down":
            size = (step - remainder) + request
        if mutation == "realloc_size_wrong":
            size = request * 12                       # counting slots, not bytes of stride
        events.append(("realloc", case.obj_ptr, size))
        return events, checks

    if request == count:                         # the equal request calls nothing
        return events, checks

    for index in range(request, count):          # shrinking, slot by slot
        slot = case.data_ptr + index * 12
        seen_index = index - 1 if mutation == "drain_index_off_by_one" and index == request \
            else index
        events.append(("drain", case.data_ptr + seen_index * 12))
        link, plus8, l4 = case.slot_words.get(index, (0, 0, 0))
        if not link:
            continue                             # no link: the entry is left alone
        signed = plus8 - (1 << 32) if plus8 & 0x80000000 else plus8
        if signed < 0:
            if mutation == "drain_negative_link_not_complemented":
                target = plus8                   # forgetting the NOT
            else:
                target = (~plus8) & 0xFFFFFFFF   # the complement names the slot to splice into
        else:
            base_word = slot + 8 if mutation == "drain_positive_link_offset_wrong" \
                else slot + 4
            target = (base_word + signed - l4) & 0xFFFFFFFF
        checks.append((target, link))
        checks.append((link + 4, plus8))
        if mutation == "drain_zeroes_link_fields":
            checks.append((slot + 4, link))      # the words keep the planted pair
            checks.append((slot + 8, plus8))
        else:
            checks.append((slot + 4, 0))
            checks.append((slot + 8, 0))
    return events, checks


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join([event[0]] + [word(v) for v in event[1:]]) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.arm(case.growth_answer)
    case.plant(machine)
    want_events, checks = plan(case, claim)
    machine.call(FUNC, case.request, ecx=case.obj_ptr, limit=200000)
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")

    final_state = {}                             # later writes land on earlier ones
    for addr, value in checks:
        final_state[addr] = value & 0xFFFFFFFF
    for addr, want in final_state.items():
        try:
            seen = machine.r32(addr)
        except (UcError, RuntimeError):
            diffs.append(f"[{addr:#x}] is not mapped, the model reads it anyway")
            continue
        if seen != want:
            diffs.append(f"[{addr:#x}] holds {seen:#x}, the model wants {want:#x}")

    request, count = case.request, case.count
    final_data = machine.r32(case.obj_ptr + DATA_AT)
    if request > count:                          # every new slot carries the empty mark
        start = count - 1 if claim == "grow_init_one_early" and count else count
        for index in range(start, request):
            slot = final_data + index * 12
            marker = 0xDEADBEAF if claim == "grow_marker_wrong" else EMPTY_MARK
            self_link = slot + 4 if claim != "grow_self_link_missing" else slot
            inverse = ~((slot + (8 if claim == "grow_inverse_wrong" else 4)) & 0xFFFFFFFF)
            seen0, seen1, seen2 = machine.r32(slot), machine.r32(slot + 4), machine.r32(slot + 8)
            want = (marker & 0xFFFFFFFF, self_link & 0xFFFFFFFF, inverse & 0xFFFFFFFF)
            if (seen0, seen1, seen2) != want:
                diffs.append(f"slot {index} at {slot:#x} holds "
                             f"{seen0:#x},{seen1:#x},{seen2:#x}, wants {want[0]:#x},"
                             f"{want[1]:#x},{want[2]:#x}")

    count_now = machine.r32(case.obj_ptr + COUNT_AT)
    if count_now != (request & 0xFFFFFFFF):
        diffs.append(f"[obj+4] holds {count_now:#x}, the model wants {request & 0xFFFFFFFF:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(capacity=3, count=1, block=0, request=6, growth_answer=4),   # grows and reallocs
        Case(capacity=9, count=2, block=3, request=5),                    # grows within budget
        Case(capacity=3, count=1, block=3, request=6),                    # grows with a stride set
        Case(capacity=8, count=4, block=12, request=2,
             slot_descs={2: {"l": 0x100, "neg_at": 0x800},
                         3: {"l": 0x120, "l4": 0xC, "plus8": 0x77}}),     # one negative, one link
        Case(capacity=8, count=3, block=12, request=3),                   # the equal request
        Case(capacity=8, count=5, block=12, request=4,
             slot_descs={4: {"l": 0, "plus8": 0}}),                       # a linkless surplus
    ]


def random_cases(rng, count):
    """Objects and requests of their own."""
    cases = []
    for _ in range(count):
        request = rng.randrange(1, 8)
        growing = rng.random() < 0.5
        slot_count = rng.randrange(1, 9)
        descs = {}
        for index in range(slot_count):
            desc = {"l": rng.choice([0, 0x100 + 0x20 * index]), "plus8": 0}
            if desc["l"]:
                desc["l4"] = rng.choice([4, 0xC, 0x18])
            if rng.random() < 0.5:
                desc["neg_at"] = 0x800 + 0x20 * index
            descs[index] = desc
        cases.append(Case(
            capacity=rng.randrange(0, 12), count=rng.randrange(1, 9) if not growing else 1,
            block=rng.choice([0, 3, 12]), request=request,
            growth_answer=rng.choice([1, 4, 7]), slot_descs=descs))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"cap {case.capacity:#x}, count {case.count:#x}, block {case.block:#x}, "
            f"request {case.request:#x}, step {case.growth_answer:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()