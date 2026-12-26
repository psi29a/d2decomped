#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040fed0 (log_queue_drain) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python log_queue_drain.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040fed0

FUN_0040fed0 takes the queue object in ECX (97 bytes, 0x40fed0..0x40ff30).
chat-ignorelist.md's "empties the queue ... in a loop with the string at
00708124 until dword [this+8]": under an MSVC SEH frame (handler
0x6c9dc8, trylevel -1, cookie 0x749de0 XOR EBP) it reads the signed word
at [obj + 8] and, while it is positive, destroys that pointer with
FUN_0040faa0 (the list-node destructor of log_msg_list_dtor.md) and frees
it with FUN_00412650 (SMemFree: the pointer, the tag string at 0x708124,
line -2 and flags 0), then re-reads the word. The epilogue restores
FS:[0] from its stack slot.

## The oracle

Each case seeds the head word and an FS registration word, then runs
game.exe's own loop; the destructor hook records and applies the scripted
queue (the next value each destroy leaves in [obj + 8], as the real
destructor's unlink does), and SMemFree is hooked to record all four
arguments. Queue entries are encoded: 0 stops, -1 is the signed sentinel,
1..4 name a planted node block. The observations are the recorded calls,
the head word afterwards and the FS registration word. Mutants
`unsigned_loop_condition`, `delete_tag_string`, `free_line_minus_one`,
`free_before_destroy`, `destroy_receives_obj` and `seh_restore_skipped`
plant model faults; each is caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_FS_BASE, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x40FED0
NAME = "log_queue_drain"
DESTROY = 0x40FAA0                 # (ECX a list node), thiscall, plain RET
SMEM_FREE = 0x412650               # (ptr, tag string, line, flags), stdcall RET 16
TAG_MESSAGE = 0x708124             # the s___AUMessage_LogManager___ string
TAG_DELETE = 0x6CC824              # the "delete" string one mutant uses
NODE_COUNT = 4
NODE_BYTES = 0x20
OBJ_WORDS = 0x40
LIMIT = 20000
STOCK = ("55" "8b ec" "6a ff" "68 c8 9d 6c 00" "64 a1 00 00 00 00" "50" "51"
         "53" "56" "a1 e0 9d 74 00" "33 c5" "50" "8d 45 f4" "64 a3 00 00 00 00"
         "8b d9" "8b 73 08" "85 f6" "7e 22" "89 75 f0" "c7 45 fc ff ff ff ff"
         "8b ce" "e8 91 fb ff ff" "6a 00" "6a fe" "68 24 81 70 00" "56"
         "e8 32 27 00 00" "eb d7" "8b 4d f4" "64 89 0d 00 00 00 00" "59" "5e"
         "5b" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


class Rig:
    """One emulator with the destructor and SMemFree hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.obj = machine.alloc(OBJ_WORDS)
        self.nodes = [machine.alloc(NODE_BYTES) for _ in range(NODE_COUNT)]
        self.fs_base = machine.mu.reg_read(UC_X86_REG_FS_BASE)
        self.calls = []
        self.queue = []

        def on_destroy(e):
            self.calls.append(("destroy", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
            nxt = self.queue.pop(0) if self.queue else 0
            machine.w32(self.obj + 8, nxt & 0xFFFFFFFF)
            return 0

        def on_free(e):
            self.calls.append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
            return 0

        machine.hook(DESTROY, on_destroy, 0)
        machine.hook(SMEM_FREE, on_free, 4)

    def resolve(self, entry):
        if entry >= 1 and entry <= NODE_COUNT:
            return self.nodes[entry - 1] & 0xFFFFFFFF
        return entry & 0xFFFFFFFF

    def run(self, case):
        (head_entry, fs_init, queue_entries) = case
        machine = self.machine
        self.calls = []
        head = self.resolve(head_entry)
        self.queue = [self.resolve(entry) for entry in queue_entries]
        machine.w32(self.obj + 8, head)
        machine.mu.mem_write(self.fs_base, (fs_init & 0xFFFFFFFF).to_bytes(4, "little"))
        machine.call(ADDR, ecx=self.obj, limit=LIMIT)
        return {"calls": tuple(self.calls),
                "head": machine.r32(self.obj + 8),
                "seh": machine.r32(self.fs_base)}


def model(rig, case, mutation=None):
    """What FUN_0040fed0 should leave: the calls, the head and FS:[0]."""
    (head_entry, fs_init, queue_entries) = case
    head = rig.resolve(head_entry)
    queue = [rig.resolve(entry) for entry in queue_entries]
    calls = []
    taken = 0
    while True:
        positive = (head & 0xFFFFFFFF) != 0 if mutation == "unsigned_loop_condition" \
            else s32(head) > 0
        if not positive:
            break
        destroy_target = rig.obj if mutation == "destroy_receives_obj" else head
        free_tag = TAG_DELETE if mutation == "delete_tag_string" else TAG_MESSAGE
        free_line = (-1 & 0xFFFFFFFF) if mutation == "free_line_minus_one" else (-2 & 0xFFFFFFFF)
        free_rec = ("free", head, free_tag, free_line, 0)
        if mutation == "free_before_destroy":
            calls.extend((free_rec, ("destroy", destroy_target)))
        else:
            calls.extend((("destroy", destroy_target), free_rec))
        head = queue[taken] if taken < len(queue) else 0
        taken += 1
    seh = (fs_init ^ 0x5A5A_5A5A) & 0xFFFFFFFF \
        if mutation == "seh_restore_skipped" else fs_init & 0xFFFFFFFF
    return {"calls": tuple(calls), "head": head & 0xFFFFFFFF, "seh": seh}


def fixed_cases():
    """(the head entry, the FS registration word, the scripted queue)."""
    return [
        (1, 0x0019FF00, []),                       # one node destroyed and freed
        (2, 0x0019FF40, [3, 4, -1]),               # three nodes, ending on the sentinel
        (0, 0x0019FF80, []),                       # a zero head: nothing runs
        (-1, 0x0019FFC0, []),                      # a negative head ends it signed
        (4, 0xCAFEBABE, [1, 1, 2, 0]),             # nodes repeat, then the queue stops it
    ]


def random_case(rng):
    head = rng.choice([0, -1, 1, 2, 3, 4, rng.getrandbits(32)])
    queue = [rng.choice([0, -1, 1, 2, 3, 4]) for _ in range(rng.randrange(0, 7))]
    return (head, rng.getrandbits(32), queue)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("calls", "head", "seh"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("unsigned_loop_condition", "delete_tag_string", "free_line_minus_one",
             "free_before_destroy", "destroy_receives_obj", "seh_restore_skipped")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()