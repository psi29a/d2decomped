# SPDX-License-Identifier: GPL-3.0-or-later
"""The TSHashTableReuse destructor `FUN_00450760` under Unicorn, against game.exe.

net-join.md's reuse table (TSHashTableReuse<SGAMEDATA,HASHKEY_NONE,0>): ECX the
object. Its vtable word goes back to 0x6d5e70; the chunk list at +0x38 is freed
(FUN_00450580), the reuse list at +0x28 (FUN_0044fc60), the list headed by the
word at +0x3c and the one at +0x2c are drained (FUN_0044f930 / FUN_0044f8e0)
and each linked head is then unlinked inline: with A the link word and B the
value beside it, a non-negative B stores A at B + (&A - [A+4]), a negative one
at ~B, then [A+4] takes B and the two words are zeroed. The function ends in a
tail jump to the TSHashTable destructor (FUN_00450210).

The oracle presets an object with markers at its vtable word and at every head
target slot, hooks the five callees with recorded calls, and checks the call
trace, the restored vtable word, both unlinked heads' writes ([A+4] = B and
the target holding A), the zeroed link words and EAX (the destructor's answer).
`--mutation-check` plants model defects and requires each to be caught.

Run:
    cd tools/emu && .venv/bin/python hash_table_reuse_destroy.py --exe /path/to/game.exe
    cd tools/emu && .venv/bin/python hash_table_reuse_destroy.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_ESI,
                               UC_X86_REG_EDI)

import emu

# gaps-runs: 00450760
FUNC = 0x450760
NAME = "hash_table_reuse_destroy"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
CHUNKS = 0x450580                # frees the chunk list at +0x38
REUSE_LIST = 0x44FC60            # frees the reuse list at +0x28
DRAIN_HI = 0x44F930              # drains the list headed by the word at +0x3c
DRAIN_LO = 0x44F8E0              # drains the one headed by the word at +0x2c
DTOR = 0x450210                  # the TSHashTable destructor, tail-jumped to
VTABLE = 0x6D5E70                # the reuse table's vtable
VT_MARK = 0xDEADBEEF             # the marker planted over it before the run
HEAD_MARK = 0x5A5C5E60           # the markers in every target slot
DTOR_RET = 0x3C3C3C3C            # what the destructor hook answers
HI_SLOT = 0x3C                   # the hi list's link word, inside the object
LO_SLOT = 0x2C                   # the lo list's link word
EBX_KEEP = 0x5A5A5A5A
ESI_KEEP = 0xA5A5A5A5
EDI_KEEP = 0xD0D0D0D0
LIMIT = 200_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def u32(value):
    return value & M32


class Rig:
    """The emulated game with the five callees hooked; memory stays scripted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.s = {}
        machine = self.machine
        machine.hook(CHUNKS, self.on_call("chunks"), 0)
        machine.hook(REUSE_LIST, self.on_call("reuse_list"), 0)
        machine.hook(DRAIN_HI, self.on_call("drain_hi"), 0)
        machine.hook(DRAIN_LO, self.on_call("drain_lo"), 0)
        machine.hook(DTOR, self.on_dtor, 0)

    def on_call(self, label):
        def hook(machine):
            control = u32(machine.mu.reg_read(UC_X86_REG_ECX))
            self.s["events"].append((label, control))
            return 0x41414141                    # no caller keeps an answer from these
        return hook

    def on_dtor(self, machine):
        control = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        self.s["events"].append(("dtor", control))
        return DTOR_RET

    def run(self, case):
        """Build the object with its two lists, call the destructor, read back."""
        machine = self.machine
        obj = machine.alloc(0x60, zero=True)
        machine.w32(obj, VT_MARK)

        self.s = {"events": [], "obj": obj}
        for side, slot_off in (("hi", HI_SLOT), ("lo", LO_SLOT)):
            state = {"present": bool(case.get(side)), "neg": case.get("neg_" + side, False)}
            if state["present"]:
                a_blk = machine.alloc(0x20, zero=True)
                link = u32(case.get("link_" + side, 0x11110000))
                machine.w32(a_blk + 4, link)
                target = machine.alloc(8, zero=True)
                machine.w32(target, HEAD_MARK)
                slot = u32(obj + slot_off)        # &A, the address the code subtracts from
                if state["neg"]:
                    value = (~u32(target)) & M32  # the negative branch ignores the link
                else:
                    value = (u32(target) - ((slot - link) & M32)) & M32
                    if value >= 0x8000_0000:
                        value = (~u32(target)) & M32   # a wrapped B falls back to the other arm
                state["neg"] = value >= 0x8000_0000   # the branch the code takes on this B
                machine.w32(slot, u32(a_blk))
                machine.w32(slot + 4, value)
                state.update(a_blk=u32(a_blk), target=u32(target), value=value, link=link,
                             slot=slot)
            self.s[side] = state

        result = machine.call(FUNC, ecx=obj, limit=LIMIT,
                              regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
        got = {"result": u32(result), "events": [tuple(entry) for entry in self.s["events"]],
               "vtable_left": machine.r32(obj)}
        for side in ("hi", "lo"):
            state = self.s[side]
            got[side] = {
                "slot": machine.r32(obj + (HI_SLOT if side == "hi" else LO_SLOT)),
                "beside": machine.r32(obj + (HI_SLOT if side == "hi" else LO_SLOT) + 4),
                "link_word": machine.r32(state["a_blk"] + 4) if state["present"] else None,
                "target": machine.r32(state["target"]) if state["present"] else HEAD_MARK,
            }
        regs = {}
        for reg, name, keep in ((UC_X86_REG_EBX, "ebx", EBX_KEEP),
                                (UC_X86_REG_ESI, "esi", ESI_KEEP),
                                (UC_X86_REG_EDI, "edi", EDI_KEEP)):
            left = u32(machine.mu.reg_read(reg))
            regs[name] = (left, keep)
        got["regs"] = regs
        return got


def parse(case, ctx):
    """The model: the call trace and every word the run leaves behind."""
    mutation = case.get("mutation") or ""
    obj = u32(ctx["obj"])

    chunks_row = ("chunks", u32(obj + 0x38))
    reuse_row = ("reuse_list", u32(obj + 0x28))
    if mutation == "reuse_order_swapped":
        events = [reuse_row, chunks_row]
    else:
        events = [] if mutation == "chunks_skipped" else [chunks_row]
        events.append(reuse_row)
    hi_target = u32(obj + 0x2C) if mutation == "drain_targets_swapped" else u32(obj + 0x38)
    lo_target = u32(obj + 0x38) if mutation == "drain_targets_swapped" else u32(obj + 0x28)
    events += [("drain_hi", hi_target), ("drain_lo", lo_target)]
    dtor_arg = (obj + 4) & M32 if mutation == "dtor_arg_wrong" else obj
    if not mutation == "tail_call_dropped":
        events.append(("dtor", dtor_arg))

    vtable_left = VT_MARK if mutation == "vtable_not_restored" else VTABLE
    sides = {}
    for side in ("hi", "lo"):
        state = ctx[side]
        if not state["present"]:
            sides[side] = {"slot": 0, "beside": 0, "link_word": None, "target": HEAD_MARK}
            continue
        target = HEAD_MARK if mutation == "unlink_store_dropped" else u32(state["a_blk"])
        link_word = (state["link"] if mutation == "link_field_not_overwritten"
                     else state["value"])                    # the unlink writes B into it
        slot_value = 0 if mutation != "zeroed_words_not_cleared" else u32(state["a_blk"])
        beside_value = 0 if mutation != "zeroed_words_not_cleared" else state["value"]
        if mutation == "negative_branch_ignored" and state["neg"]:
            # the defect runs the positive formula, so A misses its target slot;
            # the unlink still writes B into [A+4] as usual
            target = HEAD_MARK
        sides[side] = {"slot": slot_value, "beside": beside_value,
                       "link_word": link_word, "target": target}
    return {"events": events, "vtable_left": vtable_left, **sides}


def compare(got, want):
    """The first difference between the run and the model, or None."""
    if got["result"] != DTOR_RET:
        return f"result: EAX {got['result']:#x}, the destructor answers {DTOR_RET:#x}"
    if got["vtable_left"] != u32(want["vtable_left"]):
        return (f"the vtable word is {got['vtable_left']:#x}, "
                f"want {u32(want['vtable_left']):#x}")
    if got["events"] != want["events"]:
        return (f"events:\n  got ={got['events']}\n  want={want['events']}")[:500]
    for side in ("hi", "lo"):
        got_side, want_side = got[side], want[side]
        if got_side["target"] != u32(want_side["target"]):
            return (f"the {side} target holds {got_side['target']:#x}, "
                    f"want {u32(want_side['target']):#x}")
        if got_side["link_word"] != (None if want_side["link_word"] is None
                                     else u32(want_side["link_word"])):
            return (f"the {side} link's +4 is {got_side['link_word']!r}, "
                    f"want {want_side['link_word']!r}")
        if got_side["slot"] != u32(want_side["slot"]):
            return (f"the {side} slot holds {got_side['slot']:#x}, "
                    f"want {u32(want_side['slot']):#x}")
        if got_side["beside"] != u32(want_side["beside"]):
            return (f"the {side}'s second word is {got_side['beside']:#x}, "
                    f"want {u32(want_side['beside']):#x}")
    for name, (left, keep) in got["regs"].items():
        if left != keep:
            return f"the call left {name.upper()} at {left:#x}, want {keep:#x}"
    return None


def fixed_cases():
    """One deterministic case per gate and branch."""
    return [
        {"hi": True, "lo": True},                                       # 0: both lists unlink
        {"hi": True},                                                   # 1: only the hi list
        {"lo": True},                                                   # 2: only the lo list
        {},                                                             # 3: both heads empty
        {"hi": True, "neg_hi": True},                                   # 4: the negative branch
        {"hi": True, "lo": True, "neg_hi": True, "neg_lo": True},       # 5: both negative
        {"hi": True, "lo": True, "link_hi": 0x22220000,                 # 6: other link values
         "link_lo": 8},
        {"hi": True, "lo": True, "neg_lo": True,                        # 7: a zero link, B solving it
         "link_hi": 0},
    ]


def random_case(rng):
    """Randomised presence, branch sign and link values."""
    case = {"hi": rng.random() < 0.85, "lo": rng.random() < 0.85,
            "neg_hi": rng.random() < 0.4, "neg_lo": rng.random() < 0.4}
    if case["hi"]:
        case["link_hi"] = rng.choice([rng.randrange(M32 + 1), 0, 0x11110000])
    if case["lo"]:
        case["link_lo"] = rng.choice([rng.randrange(M32 + 1), 0, 8])
    return case


MUTATIONS = [
    "vtable_not_restored",       # the vtable word keeps its old value
    "chunks_skipped",            # nothing of the chunk list is recorded
    "reuse_order_swapped",       # the reuse list runs before the chunks
    "drain_targets_swapped",     # the two drains take the other lists
    "unlink_store_dropped",      # A never lands in its target slot
    "negative_branch_ignored",   # a negative B goes through the positive formula
    "link_field_not_overwritten",  # [A+4] keeps its old link value
    "zeroed_words_not_cleared",  # the unlinked head's two words stay set
    "tail_call_dropped",         # the table destructor never runs
    "dtor_arg_wrong",            # the destructor is handed the wrong object
]


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    rng = random.Random(seed)
    bases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, base in enumerate(bases):
        case = dict(base, mutation=mutation or "")
        got = rig.run(case)
        want = parse(case, {key: rig.s[key] for key in ("obj", "hi", "lo")})
        difference = compare(got, want)
        if difference:
            return (f"case {index} hi={base.get('hi')} lo={base.get('lo')} "
                    f"neg_hi={base.get('neg_hi')} neg_lo={base.get('neg_lo')} {difference}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()

    exe = Path(options.exe).resolve()
    require(exe.name.lower() == "game.exe", "--exe must name game.exe")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    require(digest == SHA256, f"sha256 {digest} != {SHA256}")

    rig = Rig(exe)
    note = check(rig, options.seed, options.count)
    require(note is None, f"FAIL {note}")
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_00450760 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_00450760.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_00450760")


if __name__ == "__main__":
    main()