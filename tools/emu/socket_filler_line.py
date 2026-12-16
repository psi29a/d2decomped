# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e67d0 (socket_filler_line) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python socket_filler_line.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004e67d0

FUN_004e67d0 takes ECX an item record, EDX its data record and four stack
dwords (RET 0x10): a group code, a wide label buffer, a dword and a string
buffer. It is the socket-filler group line (item-names.md "socket filler"):
the label builder FUN_004e6850 calls it once per gems/runes group with that
group's label. It runs the item's mods through the mod applier FUN_0065fec0
(2, 0, item, data, the group code, 0), builds the properties block with
FUN_004e6410 into the label itself (ECX item, EDX label, stack the dword,
0, the string buffer), finds or creates the item's 0x40 stat list with
FUN_00625790 (item, 0, 0x40) and, when a list comes back, removes it with
FUN_006277e0 (item, list) and frees it with FUN_00626cd0 (list). It then
trims one trailing newline from the label: wide_length gives the unit count
and, when the last unit is 0xa, that word becomes 0. The return leaks the
path: after a trim it is the pre-trim unit count (the trimmed newline still
counted), and without one it is label + 2 * count - 2, the address of the
last unit (the word before the label for an empty one). The twin FUN_004e6720 builds into a local
buffer with kind 5 and appends. Sole caller FUN_004e6850.

The oracle hooks the mod applier, the properties builder and the three stat
list calls (each logs its arguments; the find-or-create answers the case's
list or 0); wide_length runs for real on the label. It compares the five
logs (the remove and free calls also in one ordered trace), the label buffer after the call, the word before the label (an empty
label reads and trims it) and the return value.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4e67d0               # socket_filler_line itself
MOD_APPLY = 0x65fec0          # the item mod applier, a stdcall with RET 0x18 (drops.md)
PROPS_BUILD = 0x4e6410        # the properties block builder, a stdcall with RET 0xc
LIST_FIND = 0x625790          # finds or creates a stat list, a stdcall with RET 0xc
LIST_REMOVE = 0x6277e0        # removes a stat list (combat.md), a stdcall with RET 8
LIST_FREE = 0x626cd0          # frees a stat list (combat.md), a stdcall with RET 4
NEWLINE = 0xa                 # the wide char the trim looks for
LIST_SIZE = 0x40              # the stat list size the find-or-create gets
REC_BLOCK = 0x20              # the item, data and string records: opaque to this function
LABEL_BLOCK = 0x20            # the label buffer, plus two bytes of slack before it
LIMIT = 2000


def w16(machine, addr, value):
    machine.mu.mem_write(addr, struct.pack("<H", value & 0xFFFF))


class Rig:
    """One case: the five hooks and their logs."""

    def __init__(self, machine, case):
        self.case = case
        self.mod_log = []
        self.props_log = []
        self.find_log = []
        self.remove_log = []
        self.free_log = []
        self.trace = []
        machine.hook(MOD_APPLY, self.on_mods, 6)
        machine.hook(PROPS_BUILD, self.on_props, 3)
        machine.hook(LIST_FIND, self.on_find, 3)
        machine.hook(LIST_REMOVE, self.on_remove, 2)
        machine.hook(LIST_FREE, self.on_free, 1)

    def on_mods(self, e):
        self.mod_log.append([e.arg(i) for i in range(6)])
        return 0

    def on_props(self, e):
        self.props_log.append([
            e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1), e.arg(2),
        ])
        return 0

    def on_find(self, e):
        self.find_log.append([e.arg(0), e.arg(1), e.arg(2)])
        return 0 if self.case["list_zero"] else self.case["list"]

    def on_remove(self, e):
        self.remove_log.append([e.arg(0), e.arg(1)])
        self.trace.append(("remove", [e.arg(0), e.arg(1)]))
        return 0

    def on_free(self, e):
        self.free_log.append([e.arg(0)])
        self.trace.append(("free", [e.arg(0)]))
        return 0


def build_case(machine, case):
    """Write the label and the slack word; the opaque records need no content."""
    case["item"] = machine.alloc(REC_BLOCK)
    case["data"] = machine.alloc(REC_BLOCK)
    case["str"] = machine.alloc(REC_BLOCK)
    case["list"] = machine.alloc(REC_BLOCK)
    block = machine.alloc(LABEL_BLOCK + 2)
    case["slack"] = block
    case["label"] = block + 2
    w16(machine, block, case["slack_word"])
    for i, ch in enumerate(case["text"]):
        w16(machine, case["label"] + 2 * i, ch)
    w16(machine, case["label"] + 2 * len(case["text"]), 0)


def predict(case, bend=None):
    """The expected logs, the label after the call and the return, from the inputs only.

    ``bend`` distorts the model; each bend must diverge somewhere.
    """
    text = case["text"]
    count = text.index(0) if 0 in text else len(text)
    mod_log = [[2, 0, case["item"], case["data"],
                0 if bend == "group_dropped" else case["a1"], 0]]
    props_log = [[case["item"], case["label"],
                  0 if bend == "props_dword_dropped" else case["a3"], 0, case["str"]]]
    find_log = [[case["item"], 0, 0 if bend == "list_size_dropped" else LIST_SIZE]]
    list_zero = case["list_zero"]
    if bend == "list_zero_ignored":
        list_zero = False
    if bend == "list_skip_when_present":
        list_zero = True
    remove_log = []
    free_log = []
    if not list_zero:
        remove_log = [[case["item"], case["list"]]]
        free_log = [[case["list"]]]
    # the trim probes the last unit before the 0 (the slack word when empty)
    if count == 0:
        probe = case["slack_word"]
        if bend == "empty_probe_zero":
            probe = 0
    else:
        probe = text[count - 1]
        if bend == "tail_scan_first":
            probe = text[0]
    if bend == "tail_newline_kept":
        stripped = False
    elif bend == "tail_newline_forced":
        stripped = True
    else:
        stripped = probe == NEWLINE
    after = list(text)
    if stripped and count > 0:
        after[count - 1] = 0
    slack_after = 0 if (stripped and count == 0) else case["slack_word"]
    label_after = after + [0]
    if stripped:
        ret = count
        if bend == "return_pointer_on_strip":
            ret = case["label"] + 2 * count - 2
    else:
        ret = case["label"] + 2 * count - 2
        if bend == "return_length_on_no_strip":
            ret = count
    trace = []
    if remove_log and free_log:
        trace = [("remove", remove_log[0]), ("free", free_log[0])]
        if bend == "order_reversed":
            trace = [("free", free_log[0]), ("remove", remove_log[0])]
    return {
        "mod_log": mod_log,
        "props_log": props_log,
        "find_log": find_log,
        "remove_log": remove_log,
        "free_log": free_log,
        "trace": trace,
        "label_after": label_after,
        "slack_after": slack_after,
        "ret": ret,
    }


MUTATIONS = {
    "group_dropped": "the mod applier gets 0 instead of the group code",
    "props_dword_dropped": "the properties builder gets 0 instead of the dword",
    "list_size_dropped": "the find-or-create gets 0 instead of the 0x40 size",
    "list_zero_ignored": "the model removes and frees a list although the find answered 0",
    "list_skip_when_present": "the model skips the remove and free although a list came back",
    "tail_newline_kept": "the model keeps the trailing newline",
    "tail_newline_forced": "the model trims although the last unit is not a newline",
    "tail_scan_first": "the trim probes the first unit instead of the last",
    "empty_probe_zero": "an empty label probes 0 instead of the slack word",
    "return_pointer_on_strip": "the return is the address past the last unit after a trim",
    "return_length_on_no_strip": "the return is the unit count without a trim",
    "order_reversed": "the model frees the list before removing it",
}


def make_case(rng):
    text = [rng.choice([NEWLINE, NEWLINE, *range(1, 0x80), rng.randrange(1, 0x10000)])
            for _ in range(rng.randrange(0, 7))]
    if text and rng.random() < 0.1:
        text.insert(rng.randrange(len(text)), 0)      # an internal 0 truncates the label
    return {
        "text": text,
        "slack_word": rng.choice([0, NEWLINE, rng.randrange(1, 0x10000)]),
        "a1": rng.choice([0, 1, 2, rng.randrange(0, 6)]),
        "a3": rng.choice([0, rng.randrange(1, 0x10000)]),
        "list_zero": rng.random() < 0.25,
    }


FIXED_CASES = [
    # a label ending in a newline: trimmed, the return is the unit count
    {"text": [0x41, 0x42, NEWLINE], "slack_word": 0x20, "a1": 2, "a3": 0x1234, "list_zero": False},
    # no trailing newline: the return is the address past the last unit
    {"text": [0x41, 0x42], "slack_word": 0, "a1": 1, "a3": 0, "list_zero": False},
    # the list find answers 0: no remove, no free
    {"text": [0x43, NEWLINE], "slack_word": NEWLINE, "a1": 0, "a3": 0x5678, "list_zero": True},
    # an empty label with a newline in the slack word: the slack gets trimmed
    {"text": [], "slack_word": NEWLINE, "a1": 2, "a3": 0, "list_zero": False},
    # an empty label, no newline in the slack word, no list
    {"text": [], "slack_word": 0x7821, "a1": 1, "a3": 0x99, "list_zero": True},
    # a newline first, not last: no trim
    {"text": [NEWLINE, 0x42], "slack_word": 0, "a1": 2, "a3": 0, "list_zero": False},
    # two newlines: only the last one goes
    {"text": [0x41, NEWLINE, 0x42, NEWLINE], "slack_word": 0x20, "a1": 0, "a3": 0, "list_zero": False},
    # an internal 0 truncates the label before the trim looks at it
    {"text": [0x41, 0, NEWLINE], "slack_word": NEWLINE, "a1": 2, "a3": 0x99, "list_zero": False},
]


def observe(machine, case, rig, ret):
    """What the run left: the five logs, the label, the slack word, the return."""
    label = case["label"]
    width = len(case["text"]) + 1
    return {
        "mod_log": rig.mod_log,
        "props_log": rig.props_log,
        "find_log": rig.find_log,
        "remove_log": rig.remove_log,
        "free_log": rig.free_log,
        "trace": rig.trace,
        "label_after": [machine.r16(label + 2 * i) for i in range(width)],
        "slack_after": machine.r16(case["slack"]),
        "ret": ret,
    }


def first_diff(want, got):
    for key in want:
        if want[key] != got[key]:
            return f"{key}: the model says {want[key]!r}, the function gives {got[key]!r}"
    return None


def check_case(machine, case):
    build_case(machine, case)
    rig = Rig(machine, case)
    ret = machine.call(FUNC, case["a1"], case["label"], case["a3"], case["str"],
                       ecx=case["item"], edx=case["data"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got = observe(machine, case, rig, ret)
    want = predict(case)
    diff = first_diff(want, got)
    if diff is not None:
        raise SystemExit(f"case {case}: {diff}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    rig = Rig(machine, case)
    ret = machine.call(FUNC, case["a1"], case["label"], case["a3"], case["str"],
                       ecx=case["item"], edx=case["data"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got = observe(machine, case, rig, ret)
    want = predict(case, bend=name)
    diff = first_diff(want, got)
    if diff is not None:
        return diff
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} socket_filler_line")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()
