#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00515070 (ui_sounds_shutdown): the UI sounds teardown the front end
runs at the tail of its screen (net-join.md:1032, between the Sleep(0) loop
over ui_sounds_busy and FUN_0042f480).

    cd tools/emu && .venv/bin/python ui_sounds_shutdown.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x515070 0x515110`, 2026-12-17) is: no argument,
bare `RET`. The gate reads DAT_008817fc, the "UI sounds are up" marker
ui_sounds_init writes 1 to at 0x514dfe (ui_sounds_busy.md): clear, the call
returns at once leaving each register and global as found. Set, it runs
sample_stop (FUN_00515ee0, names.tsv) on each of the eight sample pointers
at 0x8817dc (the loop bound the immediate 0x8817fc), then the sample free
FUN_005160d0 on each with the slot zeroed after it. Then the WAV record list
at DAT_00881800 (built by ui_sound_play: +0x50 the data, +0x54 the size,
+0x58 the stereo flag, +0x5c the next) drains: each node's data, when set,
goes to SMemFree (FUN_0040b3c0, tag 0x6dead4 ".\\Src\\D2SoundFast.cpp", line
0x62, the callee popping the two words), then the node itself at line 0x63,
the head advancing to the next read before the frees. The flag is cleared
and `PUSH 0x8817c4` / `CALL [0x6cc1fc]` deletes the section ui_sounds_init
created through the InitializeCriticalSection slot 0x6cc210 (0x514dc3 to
0x514dc8): the PE import table (pefile, 2026-12-17) resolves 0x6cc1fc to
DeleteCriticalSection and the imported call takes the word (log-manager.md).
ESI is pushed and popped; the answer is void.
Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x515070 0x515110 /tmp/d.txt

# gaps-runs: 00515070

The oracle hooks the three game-code callees as recorders — sample_stop and
the sample free log the ECX they carry, SMemFree logs the block, the tag and
the two words — and replaces the import slot behind 0x6cc1fc with a recorder
that takes one word, so the body runs as game.exe's own code over scratch
slots, nodes and data blocks the oracle allocates. Each case checks the
ordered events, EAX (the delete answer on the run paths, the incoming EAX on
the early one), ECX and EDX at the `RET`, the flag word, the list head and
the eight slots, EBX/ESI/EDI (the entry values), EBP 0, ESP and EIP ==
RET_MAGIC. Fixed cases cover the clear flag with the list and slots set and
clear, the eight null slots, the happy three-node drain, a node whose data
is clear, a two-node drain with the first data clear, the empty list with
the slots set, a five-node alternating chain, a single-node drain and the
clear flag with everything clear. Thirty planted bugs are checked: the flag
gate dropped or the delete fired anyway, the stop pass or the free pass
dropped, the two passes interleaved, either pass one call short, the slot
zeroing dropped, the data free skipped or fired for a clear data word, the
node free dropped, the node and data frees swapped, the chain drained in
reverse, the head left set or taken from the data field, the flag left set,
the delete skipped, fired twice or given another word, ECX or EDX at the
`RET` taken from the wrong place, EAX zeroed, EBX/ESI/EDI/EBP left
clobbered, the `RET` off by a word and the two SMemFree line words swapped.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x515070
SLOTS = 0x8817DC                    # the eight sample pointers
FLAG = 0x8817FC                     # the "UI sounds are up" marker; the loop bound
LIST = 0x881800                     # the WAV record list head
SECTION = 0x8817C4                  # the word the delete call takes
IMPORT = 0x6CC1FC                   # the shared import slot behind the delete
TAG = 0x6DEAD4                      # ".\Src\D2SoundFast.cpp"
LINE_DATA = 0x62
LINE_NODE = 0x63
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xDEADC0DE
CALL_LIMIT = 1000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # the bare RET lands ESP on base

# the three game-code callees: (address, stack words the callee pops,
# stack words above the return address the recorder logs)
CALS_STOP = 0x515EE0                # sample_stop (names.tsv)
CALS_FREE = 0x5160D0                # the sample free (src-frontier.md: sample_release, unlink, tagged free)
CALS_SMEMFREE = 0x40B3C0            # SMemFree (d2qs-queue.md): the callee pops both words
CALLED = ((CALS_STOP, 0, 0), (CALS_FREE, 0, 0), (CALS_SMEMFREE, 2, 2))

CLAIMS = (
    "flag_gate_dropped",
    "delete_fired_when_flag_clear",
    "stop_pass_dropped",
    "free_pass_dropped",
    "passes_interleaved",
    "stop_count_short",
    "free_count_short",
    "slot_zeroing_dropped",
    "data_free_never",
    "data_free_for_null_data",
    "node_free_dropped",
    "node_data_order_swapped",
    "chain_order_reversed",
    "head_left_unset",
    "head_from_data_field",
    "flag_left_set",
    "delete_never_runs",
    "delete_runs_twice",
    "delete_word_wrong",
    "ecx_at_ret_incoming",
    "ecx_at_ret_last_slot",
    "edx_at_ret_incoming_when_list",
    "edx_at_ret_tag_when_empty",
    "eax_at_ret_zero",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
    "esp_off_by_word",
    "smemfree_words_swapped",
)


def _u32(v):
    return v & 0xFFFFFFFF


class Case:
    """One run: the flag word, the eight slot uses, the chain of data flags,
    the incoming registers and the delete answer."""

    def __init__(self, flag_in, slot_uses, node_data, eax_in, ecx_in,
                 edx_in, delete_ans, seed):
        self.flag_in = _u32(flag_in)
        self.slot_uses = tuple(slot_uses)
        self.node_data = tuple(node_data)
        self.eax_in = _u32(eax_in)
        self.ecx_in = _u32(ecx_in)
        self.edx_in = _u32(edx_in)
        self.delete_ans = _u32(delete_ans)
        self.seed = seed


class World:
    """The scratch blocks and the recorder events of one run."""

    def __init__(self, machine):
        self.machine = machine
        self.slot_blocks = [machine.alloc(4) for _ in range(8)]
        self.node_blocks = [machine.alloc(0x60) for _ in range(8)]
        self.data_blocks = [machine.alloc(4) for _ in range(8)]
        self.events = []
        self.delete_ans = 0
        for addr, nstack, nwords in CALLED:
            machine.hook(addr, self._recorder(addr, nwords), nstack)
        slot = machine.r32(IMPORT)   # the stub address the import slot carries
        machine.slots[slot] = ("section_delete",
                               lambda e: (self.on_delete(e), 1))

    def _recorder(self, addr, nwords):
        def fn(machine):
            ecx = machine.mu.reg_read(UC_X86_REG_ECX)
            edx = machine.mu.reg_read(UC_X86_REG_EDX)
            words = tuple(machine.arg(i) for i in range(nwords))
            self.events.append((addr, ecx, edx, words))
            return 0
        return fn

    def on_delete(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        word = machine.arg(0)
        self.events.append((IMPORT, ecx, edx, (word,)))
        return self.delete_ans

    def reset(self, case):
        self.events = []
        self.delete_ans = case.delete_ans
        m = self.machine
        for i in range(8):
            m.w32(SLOTS + 4 * i, self.slot_blocks[i] if case.slot_uses[i] else 0)
        for i, data_set in enumerate(case.node_data):
            m.w32(self.node_blocks[i] + 0x50,
                  self.data_blocks[i] if data_set else 0)
            m.w32(self.node_blocks[i] + 0x5C,
                  self.node_blocks[i + 1] if i + 1 < len(case.node_data) else 0)
        m.w32(FLAG, case.flag_in)
        m.w32(LIST, self.node_blocks[0] if case.node_data else 0)


def simulate(world, case, claim):
    """What must happen, bent by the claim; the events, the RET registers
    and the three globals."""
    slot_vals = [world.slot_blocks[i] if case.slot_uses[i] else 0
                 for i in range(8)]
    nodes = [world.node_blocks[i] for i in range(len(case.node_data))]
    datas = [world.data_blocks[i] if case.node_data[i] else 0
             for i in range(len(case.node_data))]
    head_in = nodes[0] if nodes else 0
    events = []
    eax = case.eax_in
    ecx = case.ecx_in
    edx = case.edx_in
    slots_after = list(slot_vals)
    head_after = head_in
    flag_after = case.flag_in
    proceeds = (case.flag_in != 0) or claim == "flag_gate_dropped"

    if not proceeds:
        if claim == "delete_fired_when_flag_clear":
            events.append((IMPORT, case.ecx_in, case.edx_in, (SECTION,)))
    else:
        n_stop = {"stop_pass_dropped": 0, "stop_count_short": 7}.get(claim, 8)
        n_free = {"free_pass_dropped": 0, "free_count_short": 7}.get(claim, 8)
        if claim == "passes_interleaved":
            for i in range(8):
                events.append((CALS_STOP, slot_vals[i], case.edx_in, ()))
                events.append((CALS_FREE, slot_vals[i], case.edx_in, ()))
            slots_after = [0] * 8
        else:
            for i in range(n_stop):
                events.append((CALS_STOP, slot_vals[i], case.edx_in, ()))
            for i in range(n_free):
                events.append((CALS_FREE, slot_vals[i], case.edx_in, ()))
            if claim != "slot_zeroing_dropped":
                slots_after = [0] * 8

        order = list(zip(nodes, datas, strict=True))
        if claim == "chain_order_reversed":
            order.reverse()
        last = 0
        for node, data in order:
            data_evt = (CALS_SMEMFREE, data, TAG,
                        (LINE_NODE, 0) if claim == "smemfree_words_swapped"
                        else (LINE_DATA, 0))
            node_evt = (CALS_SMEMFREE, node, TAG,
                        (LINE_DATA, 0) if claim == "smemfree_words_swapped"
                        else (LINE_NODE, 0))
            do_data = (data != 0) or claim == "data_free_for_null_data"
            if claim == "data_free_never":
                do_data = False
            if claim == "node_data_order_swapped":
                if claim != "node_free_dropped":
                    events.append(node_evt)
                if do_data:
                    events.append(data_evt)
            else:
                if do_data:
                    events.append(data_evt)
                if claim != "node_free_dropped":
                    events.append(node_evt)
            last = node

        head_after = 0 if nodes else head_in
        if claim == "head_left_unset":
            head_after = head_in
        elif claim == "head_from_data_field":
            head_after = datas[-1] if datas else head_in

        ecx = last if nodes else slot_vals[7]
        edx = TAG if nodes else case.edx_in
        if claim == "ecx_at_ret_incoming":
            ecx = case.ecx_in
        elif claim == "ecx_at_ret_last_slot":
            ecx = slot_vals[7]
        if claim == "edx_at_ret_incoming_when_list":
            edx = case.edx_in
        if claim == "edx_at_ret_tag_when_empty":
            edx = TAG

        if claim != "delete_never_runs":
            word = SECTION + 4 if claim == "delete_word_wrong" else SECTION
            events.append((IMPORT, ecx, edx, (word,)))
            if claim == "delete_runs_twice":
                events.append((IMPORT, ecx, edx, (word,)))

        eax = 0 if claim == "eax_at_ret_zero" else world.delete_ans
        flag_after = case.flag_in if claim == "flag_left_set" else 0

    regs = {
        "ebx": 0 if claim == "ebx_clobbered" else EBX_KEEP,
        "esi": 0 if claim == "esi_clobbered" else ESI_KEEP,
        "edi": 0 if claim == "edi_clobbered" else EDI_KEEP,
        "ebp": 0xDEADBEEF if claim == "ebp_clobbered" else 0,
        "esp": FINAL_ESP + 4 if claim == "esp_off_by_word" else FINAL_ESP,
    }
    return events, eax, ecx, edx, flag_after, slots_after, head_after, regs


def verify(machine, world, case, claim):
    """Run the real function and compare against the (bent) model."""
    world.reset(case)
    machine.call(FUNC, ecx=case.ecx_in, edx=case.edx_in,
                 regs={"eax": case.eax_in, "ebx": EBX_KEEP, "esi": ESI_KEEP,
                       "edi": EDI_KEEP},
                 limit=CALL_LIMIT)
    mu = machine.mu
    (events, eax, ecx, edx, flag_after, slots_after, head_after,
     regs) = simulate(world, case, claim)
    diffs = []
    if world.events != events:
        diffs.append(f"the run gave {describe_events(world.events)}, "
                     f"the model says {describe_events(events)}")
    for name, reg, want in (("EAX", UC_X86_REG_EAX, eax),
                            ("ECX", UC_X86_REG_ECX, ecx),
                            ("EDX", UC_X86_REG_EDX, edx)):
        got = mu.reg_read(reg)
        if got != want:
            diffs.append(f"{name} came back {got:#010x}, want {want:#010x}")
    got_flag = machine.r32(FLAG)
    if got_flag != flag_after:
        diffs.append(f"the flag kept {got_flag:#010x}, want {flag_after:#010x}")
    got_head = machine.r32(LIST)
    if got_head != head_after:
        diffs.append(f"the list head kept {got_head:#010x}, "
                     f"want {head_after:#010x}")
    for i in range(8):
        got = machine.r32(SLOTS + 4 * i)
        if got != slots_after[i]:
            diffs.append(f"slot {i} kept {got:#010x}, "
                         f"want {slots_after[i]:#010x}")
    for name, reg in (("EBX", UC_X86_REG_EBX), ("ESI", UC_X86_REG_ESI),
                      ("EDI", UC_X86_REG_EDI), ("EBP", UC_X86_REG_EBP),
                      ("ESP", UC_X86_REG_ESP)):
        got = mu.reg_read(reg)
        if got != regs[name.lower()]:
            diffs.append(f"{name} came back {got:#010x}, "
                         f"want {regs[name.lower()]:#010x}")
    got_eip = mu.reg_read(UC_X86_REG_EIP)
    if got_eip != emu.RET_MAGIC:
        diffs.append(f"EIP came back {got_eip:#010x}, "
                     f"want {emu.RET_MAGIC:#010x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def describe_events(events):
    parts = []
    for addr, ecx, edx, words in events:
        w = " ".join(f"{v:#x}" for v in words)
        parts.append(f"{addr:08x}(ecx {ecx:#010x}, edx {edx:#010x}"
                     + (f", [{w}]" if w else "") + ")")
    return " -> ".join(parts) if parts else "no calls"


def fixed_cases():
    return [
        # C0: the flag clear with the slots and the list set — the early answer
        Case(0, (1,) * 8, (1,), 0x11111111, 0x55555555, 0x66666666,
             0x7A7A7A7A, 1),
        # C1: the flag set, the eight slots null, the list empty
        Case(1, (0,) * 8, (), 0x11111111, 0x55555555, 0x66666666,
             0x7A7A7A7A, 2),
        # C2: the happy drain — eight slots, three nodes with data
        Case(1, (1,) * 8, (1, 1, 1), 0x11111111, 0x55555555, 0x66666666,
             0x7A7A7A7A, 3),
        # C3: one node whose data is clear — the data free skipped
        Case(1, (1,) * 8, (0,), 0x11111111, 0x55555555, 0x66666666,
             0x7A7A7A7A, 4),
        # C4: a flag other than 1, two nodes, the first data clear
        Case(0x5A5A5A5A, (1, 0, 1, 0, 1, 0, 1, 0), (0, 1),
             0x11111111, 0x55555555, 0x66666666, 0x7A7A7A7A, 5),
        # C5: the flag set, the slots set, the list empty — ECX the old slot 7
        Case(1, (1,) * 8, (), 0x11111111, 0x55555555, 0x66666666,
             0x7A7A7A7A, 6),
        # C6: five nodes alternating data — the chain order
        Case(1, (1,) * 8, (1, 0, 1, 0, 1), 0x11111111, 0x55555555,
             0x66666666, 0x7A7A7A7A, 7),
        # C7: mixed slots, a single node with data
        Case(1, (1, 1, 0, 1, 1, 0, 1, 1), (1,), 0x11111111, 0x55555555,
             0x66666666, 0x7A7A7A7A, 8),
        # C8: the flag clear, everything clear, other sentinels
        Case(0, (0,) * 8, (), 0x22222222, 0x33333333, 0x44444444,
             0x99999999, 9),
    ]


def make_case(rng):
    n_nodes = rng.randrange(0, 7)
    flag = 0 if rng.random() < 0.25 else rng.randrange(1, 1 << 32)
    return Case(flag,
                tuple(rng.randrange(0, 2) for _ in range(8)),
                tuple(rng.randrange(0, 2) for _ in range(n_nodes)),
                rng.randrange(1, 1 << 32), rng.randrange(1, 1 << 32),
                rng.randrange(1, 1 << 32), rng.randrange(1, 1 << 32),
                rng.randrange(0, 1 << 32))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261217)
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            verify(machine, world, case, None)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} ui_sounds_shutdown")

    if not args.mutation_check:
        return

    uncaught = []
    for claim in CLAIMS:
        caught_at = None
        for index, case in enumerate(fixed_cases()):
            try:
                verify(machine, world, case, claim)
            except SystemExit as stop:
                caught_at = f"fixed case {index}: {stop}"
                break
        if caught_at is None:
            uncaught.append(claim)
            print(f"NOT caught {claim}")
        else:
            print(f"caught {claim}: {caught_at}")

    if uncaught:
        raise SystemExit("claims not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()