# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051755c (list_slot_insert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python list_slot_insert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0051755c

FUN_0051755c (`0x51755c..0x5175ca`, 111 bytes) is the insertion step of the
archive list library (archive-list.md): ECX the container L and three stack words
(RET 0xc) — w1 = [EBP+8], w2 = [EBP+0xc], w3 = [EBP+0x10]. Its only caller is
node_create FUN_00517669 at 0x5176a7, which passes the zeroed block it just
allocated as w1, its own a1 as w2 and 0 as w3; so through that path w3 stays 0
and the slot starts empty. The library rows in names.tsv describe the three
callees: list_node_ptr FUN_0051752f (thiscall ret 4, the slot lookup), list_remove
FUN_005174E2 (thiscall plain RET; node_drain's remover) and list_pos FUN_005174C0
(thiscall ret 4, archive-list.md:29).

    PUSH EBP/MOV; PUSH EBX/ESI/EDI ; PUSH w1
    CALL list_node_ptr(L, w1)       ; ESI = the slot for w1
    CMP [ESI],0 ; JZ on             ; an occupied slot is unlinked first
      MOV ECX,ESI ; CALL list_remove
    on: CMP w3,0 ; JZ local
        PUSH w3 ; MOV ECX,L ; CALL list_node_ptr   ; EDI = that call's answer
        JMP have
      local: LEA EDI,[L+4]                       ; w3 zero targets L itself
    have: EAX = w2 ; DEC EAX ; JZ single         ; w2 == 1 links one way
      splice (w2 != 1):
        A = [EDI]                               ; the word found at the target
        [ESI] = A ; [ESI+4] = [A+4] ; [A+4] = w1 ; [EDI] = ESI
      single (w2 == 1):
        [ESI] = EDI ; [ESI+4] = [EDI+4]
        PUSH [L] ; MOV ECX,EDI ; CALL list_pos  ; its answer takes the old slot
        [answer] = ESI
        [EDI+4] = w1                            ; w1 re-read from its stack word
      POP x3 ; RET 0xc

The final EAX is A on the splice path (the register the target read leaves) and w1
on the single path (the reload at 0x5175be). EBX, ESI and EDI come back as sent.

## The oracle

Every case plants the container, the slot block, the target, the node A's word
points through and the list_pos answer into emu memory; on a remote target D+0
holds the node N and L+4 stands in otherwise. The three callees are hooked:
list_node_ptr answers the planted pointers in call order, list_remove is logged
side-effect free and list_pos answers the planted pointer. Six fixed cases cover
the splice with a remote target, the single link into L itself, the splice through
w3 = 0, the single link with a remote target, a negative w2 and a zeroed word
set; random padding brings the total to 60. The comparison is the ordered log, EAX,
ESP after `RET 0xc`, EBX/ESI/EDI as sent, and the words each path writes: the
slot's two dwords, A+4, the target's word (the replacement, or the backlink store
on the single path) — six planted defects, an inverted occupancy gate, an inverted
branch test, the slot replacement dropped, the backlink store dropped, the w1 word
written as w2 and EAX answering the last hook instead of the reload, each diverges
on a fixed case. No counterpart in d2d: the archive list is not ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, \
    UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x51755C
NODE_PTR = 0x51752F         # list_node_ptr, thiscall ret 4 (archive-list.md:30)
REMOVE = 0x5174E2           # list_remove, thiscall plain RET
LIST_POS = 0x5174C0         # list_pos, thiscall ret 4 (archive-list.md:29)
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF
W3_REMOTE = 0x77            # a non-zero w3 for the remote-target cases
EDI_IN = 0x5A5AA5C3         # the three saved-register sentinels to send and get back
ESI_IN = 0x5A5AA5B1
EBX_IN = 0x5A5AA597

MUTATIONS = ("remove_gate_inverted", "branch_test_inverted", "slot_replacement_dropped",
             "backlink_store_dropped", "w1_word_wrong", "eax_last_hook_answer")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_specs():
    """The six shapes: remote splice, local single, w3-0 splice, remote single,
    a negative w2 and the zeroed word set."""
    return [
        # splice through a remote target with an occupied slot: remove runs first
        {"w1": 0x11223344, "w2": 0, "remote": True, "slot0": 0xBEEFCAFE},
        # single link into L itself (w3 = 0) with an empty slot
        {"w1": 0xDEADBEEF, "w2": 1, "remote": False, "slot0": 0},
        # splice through w3 = 0: the target word comes from L+4
        {"w1": 7, "w2": 7, "remote": False, "slot0": 0x5A5A5A5A},
        # single link with a remote target and an occupied slot
        {"w1": 0x99, "w2": 1, "remote": True, "slot0": 0x12345678},
        # w2 = -1: the branch test fails into the splice with a remote target
        {"w1": 0xFEEDFACE, "w2": 0xFFFFFFFF, "remote": True, "slot0": 0},
        # each word zero: w1 = w2 = w3 = 0 and an empty slot
        {"w1": 0, "w2": 0, "remote": False, "slot0": 0},
    ]


def random_spec(rnd):
    """Random words; w2 is often the single-link value, slots often occupied."""
    return {
        "w1": rnd.getrandbits(32),
        "w2": rnd.choice([1, 1, rnd.randrange(MASK + 1)]),
        "remote": rnd.random() < 0.5,
        "slot0": rnd.choice([0, 0, rnd.getrandbits(32)]),
    }


def build(machine, rnd, spec):
    """Plant the five blocks per case; returns their pointers and scripted words."""
    L = machine.alloc(16)
    S = machine.alloc(8)
    D = machine.alloc(8)
    N = machine.alloc(8)
    P = machine.alloc(8)
    n4 = rnd.getrandbits(32) | 1               # the [A+4] the splice moves
    machine.w32(S, spec["slot0"])              # the slot's occupancy word
    machine.w32(S + 4, rnd.getrandbits(32))
    machine.w32(L, rnd.getrandbits(32) | 1)    # list_pos's pushed argument
    machine.w32(L + 8, n4 ^ 0x5AA5)            # a value the single path reads
    machine.w32(N, rnd.getrandbits(32))
    machine.w32(N + 4, n4)
    p0 = rnd.getrandbits(32)                   # stale, to prove the store lands
    machine.w32(P, p0)
    if spec["remote"]:
        machine.w32(D, N)                      # the remote target holds node A
        edi = D
    else:
        machine.w32(L + 4, N)                  # L+4 stands in for the target word
        machine.w32(D, rnd.getrandbits(32))    # unused on the w3 = 0 paths
        edi = (L + 4) & MASK
    return {"L": L, "S": S, "D": D, "N": N, "P": P, "p0": p0, "n4": n4, "edi": edi}


class Rig:
    """One emulator with the three library calls hooked; cases re-script per run."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.answers = []
        machine.hook(NODE_PTR, self.node_ptr, 1)
        machine.hook(REMOVE, self.remove_slot, 0)
        machine.hook(LIST_POS, self.list_pos, 1)

    def node_ptr(self, machine):
        mu = machine.mu
        index = len([x for x in self.log if x[0] == "node_ptr"])
        self.log.append(("node_ptr", mu.reg_read(UC_X86_REG_ECX), machine.arg(0)))
        return self.answers[index]

    def remove_slot(self, machine):
        mu = machine.mu
        self.log.append(("remove", mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def list_pos(self, machine):
        mu = machine.mu
        self.log.append(("list_pos", mu.reg_read(UC_X86_REG_ECX), machine.arg(0)))
        return self.answers[-1]


def check_one(machine, state, spec):
    """Run one case and compare the log, EAX, ESP, registers and written words."""
    rig = state["rig"]
    rnd = state["rnd"]
    case = build(machine, rnd, spec)
    w1, w2 = spec["w1"], spec["w2"]
    w3 = W3_REMOTE if spec["remote"] else 0
    log = [("node_ptr", case["L"], w1)]
    occupied = spec["slot0"] != 0
    if mutation == "remove_gate_inverted":
        occupied = not occupied
    if occupied:
        log.append(("remove", case["S"]))
    if spec["remote"]:
        log.append(("node_ptr", case["L"], w3))
    answers = [case["S"], case["D"]] if spec["remote"] else [case["S"]]
    single = (w2 == 1) if mutation != "branch_test_inverted" else (w2 != 1)
    target4_before = machine.r32(case["edi"] + 4)
    if single:
        log.append(("list_pos", case["edi"], machine.r32(case["L"])))
        answers.append(case["P"])
    expected_eax = w1 if single else case["N"]
    if mutation == "eax_last_hook_answer":
        expected_eax = answers[-1]
    rig.log = []
    rig.answers = answers
    machine.call(FUNC, w1, w2, w3, limit=CALL_LIMIT,
                 ecx=case["L"], regs={"EDI": EDI_IN, "ESI": ESI_IN, "EBX": EBX_IN})
    if tuple(rig.log) != tuple(log):
        raise CaseFailure(f"case {spec!r}: log {rig.log}, expected {log}")
    mu = machine.mu
    eax = mu.reg_read(UC_X86_REG_EAX)
    if eax != expected_eax:
        raise CaseFailure(f"case {spec!r}: EAX {eax:#x}, expected {expected_eax:#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"case {spec!r}: post-call ESP {esp:#x}")
    for name, reg, sent in (("EBX", UC_X86_REG_EBX, EBX_IN), ("ESI", UC_X86_REG_ESI, ESI_IN),
                            ("EDI", UC_X86_REG_EDI, EDI_IN)):
        got = mu.reg_read(reg)
        if got != sent:
            raise CaseFailure(f"case {spec!r}: {name} came back as {got:#x}, expected {sent:#x}")
    w1_written = w2 if mutation == "w1_word_wrong" else w1
    backlink = case["p0"] if mutation == "backlink_store_dropped" else case["S"]
    replacement = case["N"] if mutation == "slot_replacement_dropped" else case["S"]
    if single:
        checks = [(case["S"], case["edi"]), (case["S"] + 4, target4_before),
                  (case["edi"] + 4, w1_written), (case["P"], backlink)]
    else:
        checks = [(case["S"], case["N"]), (case["S"] + 4, case["n4"]),
                  (case["N"] + 4, w1_written), (case["edi"], replacement)]
    for addr, want in checks:
        got = machine.r32(addr)
        if got != want:
            raise CaseFailure(f"case {spec!r}: word at {addr:#x} is {got:#x}, "
                              f"expected {want:#x}")


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(20261217)}
    specs = fixed_specs()
    while len(specs) < count:
        specs.append(random_spec(state["rnd"]))
    for spec in specs:
        check_one(machine, state, spec)
    return len(specs)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_specs()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_0051755c list_slot_insert")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()