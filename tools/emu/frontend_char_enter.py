# SPDX-License-Identifier: GPL-3.0-or-later
"""The selected-character apply: seed the global character record, then drive the frontend transition.

Run: uv run python frontend_char_enter.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00434a00

`FUN_00434a00` (0x434a00..0x434da0) runs when a character screen hands its selection
over (callers FUN_00439840 and FUN_00439af0, both in the 0x439xxx character-screen
family). Entry: ECX = the name string (copied NUL-inclusive into DAT_007795d4+0xbd),
EDX = a flag word (stored as a word at +0x1ef; bit 2 sets hardcore in the config word
at +0x209, bit 5 ORs in the expansion bit — net-join.md's config table). [EBP+8] is
read once and dropped; [EBP+0xc] = a second string copied into +0xd5 and tested empty.
char_create_class_flags (0x431e70, names.tsv) runs on the record right after. Then
DAT_007795ec selects a path:

- states 1 and 3: the interface method at DAT_0077abf0+0x68 is called; when it answers
  0, FUN_0043c4f0 and FUN_0043bf60 run (a zero answer returns 0), otherwise
  FUN_0043c180(record, pushed 0) runs (a zero answer also returns 0). A nonzero method
  answer skips that block and re-enters the switch below.
- state 0: +0x35e = 1, DAT_007795e8 = 1, record+0x19 = 0, then the config dance.
- state 2: +0x35e = 3, DAT_007795e8 = 1, then the dance without the +0x19 write.
- any other state with a non-empty second string: FUN_00432480 (game type) decides —
  result 1 returns 0; result 2 fetches TBL string 0x145b and calls FUN_00433380
  (string, 0x42fdd0, pushed 1), returning 1. Otherwise the first FUN_00449c00 answer:
  nonzero → close the realm connection (FUN_00449ad0), read it again (0x47 picks string
  id 0x145c, anything else 0x145b) and take the same message arm. Zero → the connect
  path: the record name goes to FUN_00449e10, the connecting screen runs (FUN_0042f6e0,
  next screen = 0x432fe0), and a third FUN_00449c00 answer picks: 0x46 → teardown,
  message on string 0x140d, return 0; else FUN_00449b30 zero → the same arm; 0x7b →
  two vector constructors (src 0x42f530), narrow_to_wide of the record name, another
  realm close, TBL string 0x2b89 through FUN_005269d0, teardown and message, return 0;
  any other answer with DAT_00779974 zero sets +0x35e = 2 and takes the shared tail.
- any other state with an empty second string: clears +0x22d and +0xd5, sets
  +0x35e = 4, runs the dance writes (no immediate call), then DAT_007795e8 = 3, the
  connecting screen, next screen 0x431d10, FUN_004f9190, return 1.

The dance: +0x209 = 4, or 0x804 when flag bit 2 is set, plus 0x100000 when the +0x1ef
word's low byte has bit 5; states 0/2 then call FUN_004f9190 and return 1.

The oracle runs the function with every callee hooked. DAT_0077abf0 points at a fake
interface whose +0x68 slot holds a hooked stub, so the indirect call is recorded and
answered like the rest. Checks: the full event list (targets, order, ECX/EDX, stack
arguments), the return value, and the final memory — the record's written fields and
both string-copy windows, DAT_007795e8, and the save/restore of DAT_0070b738 around
FUN_00433380 on the 0x7b arm. Twelve planted deviations are caught by --mutation-check.

Hooked-callee cleanup counts follow each call site's pushes; between hooks no native
instruction in this function dereferences stack residue (every exit resets ESP from
EBP, and the one ADD ESP,0x10 only discards), so recorded arguments are exact under
either convention.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x434A00

# globals this function reads or writes
G_RECORD = 0x7795D4           # the selected-character record pointer
G_STATE = 0x7795EC            # the frontend state selector (0, 1, 2, 3, ...)
G_E8 = 0x7795E8               # a frontend phase written as 1 or 3 on some paths
G_9974 = 0x779974             # read once on the fall-through arm of the 0x7b branch
G_IFACE = 0x77ABF0            # interface pointer; its +0x68 method is the one call
G_B738 = 0x70B738             # saved and restored around FUN_00433380 on the 0x7b arm
IFACE_METHOD = 0x68
B738_SWAP = 0x7089C4          # what DAT_0070b738 holds inside that window
E8_SENTINEL = 0x11111111      # pre-run value of DAT_007795e8, never a legal write here

# The record's pre-run fill: the rig allocates it zeroed=False and writes this pattern,
# so an untouched field reads back as its pattern bytes instead of looking like a write.
PAT = bytes((i * 7 + 3) & 0xFF for i in range(0x400))

# Frame geometry: call() lands the three stack dwords below RET_MAGIC; the prologue's
# push ebp/mov ebp,esp puts EBP at STACK+STACK_SIZE-0x1000-20, and SUB ESP,0x400 makes
# room for the two 512-byte buffers this function LEAs.
SLOT_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
EBP = SLOT_BASE - 20
FRAME_A = EBP - 0x200        # [ebp-0x200]: narrow_to_wide destination, ctor#2 target
FRAME_B = EBP - 0x400        # [ebp-0x400]: ctor#1 target, the converter's buffer

# callees: address -> stack dwords the call site pushed (what the stub pops after
# returning). FUN_00524a30's id sites push nothing; the 0x2b89 site pushes FRAME_A
# before it and leaves it on the stack, because the CONVERT call that follows owns
# four dwords (FRAME_A, string, FRAME_B, 0x100) that its caller discards with
# ADD ESP,0x10 — so CONVERT is hooked with no pop and its arguments are peeked.
CLASS_FLAGS = 0x431E70        # char_create_class_flags (names.tsv), record in ECX
GAME_TYPE = 0x432480          # game-type check: 1 stops, 2 takes the message arm
SCREENS_STOP = 0x43C4F0       # runs FUN_0042f480 + FUN_0042f430 (screen shutdown pair)
PROCEED_CHECK = 0x43BF60      # zero answer aborts the state-1/3 gate block
FRONT_INIT = 0x43C180         # record in ECX with a pushed 0; zero answer aborts
MCP_RESULT = 0x449C00         # returns DAT_0079929c (src-frontier.md)
CLOSE_REALM = 0x449AD0        # closes the realm connection (src-frontier.md)
SEND_NAME = 0x449E10          # wrapper of FUN_0044a380; record+0xbd pushed
CONNECT_SCREEN = 0x42F6E0     # the connecting-screen setup (net-join family)
NEXT_SCREEN = 0x4FA590        # the next screen: 0x432fe0 or 0x431d10 (src-frontier.md)
CONN_ESTABLISHED = 0x449B30   # zero sends two arms to the teardown+message exit
DIALOG = 0x433380             # frontend_back family (src-frontier.md): string, msg ptr, 1
TEARDOWN = 0x42F3F0           # screen/popup teardown called from many frontend paths
TBL_STRING = 0x524A30         # a string by id (ui-module-frontier.md)
NARROW_TO_WIDE = 0x526F20     # names.tsv: ECX dst u16, EDX src bytes, stack count
VECTOR_CTOR = 0x403040        # names.tsv: the MSVC array-constructor loop, four args
CONVERT_5269D0 = 0x5269D0     # receives (0x100, dst buffer, string) on the 0x7b arm

L_CONNECT_SCREEN = 0x432FE0   # next-screen label of the connect path
L_TAIL_SCREEN = 0x431D10      # next-screen label of the shared tail
D_MESSAGE = 0x42FDD0          # EDX of every DIALOG call here
D_SOURCE = 0x42F530           # constructor source pointer on the 0x7b arm
ID_MSG = 0x140D               # message string after teardown on two arms
ID_145B = 0x145B              # realm-message string id (default)
ID_145C = 0x145C              # picked when the second realm result is 0x47
ID_2B89 = 0x2B89              # converted string id on the 0x7b arm
TAIL_CALL = 0x4F9190          # clears DAT_0072ddd4 (frontend-menu-table.md) and returns 1

NSTACK = {CLASS_FLAGS: 0, GAME_TYPE: 0, SCREENS_STOP: 0, PROCEED_CHECK: 0, FRONT_INIT: 1,
          MCP_RESULT: 0, CLOSE_REALM: 0, SEND_NAME: 1, CONNECT_SCREEN: 0, NEXT_SCREEN: 1,
          CONN_ESTABLISHED: 0, DIALOG: 1, TEARDOWN: 0, TBL_STRING: 0, NARROW_TO_WIDE: 1,
          VECTOR_CTOR: 4, CONVERT_5269D0: 0, TAIL_CALL: 0}
CALLEES = sorted(NSTACK)

# offsets into the record compared after the run: (offset, size); None = untouched.
REC_FIELDS = [(0x19, 4), (0x209, 4), (0x1EF, 2), (0x35E, 1), (0x22D, 1)]


def fake_string(table_id):
    """The pointer FUN_00524a30 answers with; nothing in this function dereferences it."""
    return 0x6A000000 + table_id


class CaseFailure(Exception):
    pass


class Case:
    def __init__(self, state, vtable_r, bf60, c180, game_type, mcp, b30, g9974, flags, name, pw):
        self.state = state            # DAT_007795ec
        self.vtable_r = vtable_r      # what the interface method at +0x68 answers
        self.bf60 = bf60              # PROCEED_CHECK's answer
        self.c180 = c180              # FRONT_INIT's answer
        self.game_type = game_type    # GAME_TYPE's answer (0, 1, 2, other)
        self.mcp = mcp                # MCP_RESULT answers, in call order
        self.b30 = b30                # CONN_ESTABLISHED's answer
        self.g9974 = g9974            # DAT_00779974
        self.flags = flags            # the flag word in EDX
        self.name = name              # bytes; a NUL is appended when planted
        self.pw = pw                  # bytes; empty means its first byte is NUL


def make_case(rng):
    state = rng.choice([0, 1, 2, 3] + [rng.randrange(4, 8) for _ in range(2)])
    flags = rng.randrange(0x10000)
    if rng.random() < 0.5:
        flags |= rng.choice([0x4, 0x20])
    name = bytes(rng.randrange(ord("a"), ord("z")) for _ in range(rng.randrange(0, 0x17)))
    pw = b"" if rng.random() < 0.3 else bytes(rng.randrange(0x21, 0x7F) for _ in range(rng.randrange(1, 6)))
    mcp = [rng.choice([0, rng.randrange(0xFFFF)]) for _ in range(3)]
    if rng.random() < 0.4:
        mcp[rng.randrange(3)] = rng.choice([0x46, 0x7B, 2, 0x47])
    return Case(state, rng.randrange(1) if state in (1, 3) else 0,
                rng.randrange(2), rng.randrange(2),
                rng.choice([0, 1, 2, rng.randrange(0xFFFF)]), mcp,
                rng.randrange(2), rng.randrange(2), flags, name, pw)


class Rig:
    """Runs the real function with every callee hooked; records what it hands over."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.events = []
        self.case = None
        self.stub_addr = None
        for addr in CALLEES:
            self.machine.hook(addr, lambda e, t=addr: self.on_call(e, t), NSTACK[addr])

    def on_call(self, e, target):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        if target == CONVERT_5269D0:
            # the call site leaves four dwords above the return address; its caller's
            # ADD ESP,0x10 is the cleanup, so the hook pops nothing and only peeks.
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            args = tuple(e.r32(esp + 4 + 4 * i) for i in range(4))
        else:
            args = tuple(e.arg(i) for i in range(NSTACK[target]))
        self.events.append(("call", target, ecx, edx, args))
        if target == MCP_RESULT:
            idx = min(len(self.case.mcp), self.case.i_mcp)
            answer = self.case.mcp[idx]
            self.case.i_mcp += 1
            return answer
        if target == PROCEED_CHECK:
            return self.case.bf60
        if target == FRONT_INIT:
            return self.case.c180
        if target == GAME_TYPE:
            return self.case.game_type & 0xFFFFFFFF
        if target == CONN_ESTABLISHED:
            return self.case.b30
        if target == TBL_STRING:
            return fake_string(ecx & 0xFFFF)      # the id arrives in ECX; nothing dereferences it
        return 0

    def plant(self, case):
        m = self.machine
        rec = m.alloc(0x400, zero=False)
        m.mu.mem_write(rec, PAT)
        iface = m.alloc(0x70)                       # the fake table; its +0x68 slot is the method
        stub = m.alloc(16)
        m.w32(iface + IFACE_METHOD, stub)
        self.stub_addr = stub

        def on_stub(e):
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            self.events.append(("call", self.stub_addr, ecx, edx, ()))
            return self.case.vtable_r & 0xFFFFFFFF

        m.hook(stub, on_stub, 0)
        save_ptr = m.alloc(16)
        name_buf = m.put(case.name + b"\0")
        pw_buf = m.put(case.pw + b"\0")
        m.w32(G_RECORD, rec)
        m.w32(G_STATE, case.state & 0xFFFFFFFF)
        m.w32(G_E8, E8_SENTINEL)
        m.w32(G_9974, case.g9974 & 0xFFFFFFFF)
        m.w32(G_IFACE, iface)
        m.w32(G_B738, save_ptr)
        case.i_mcp = 0
        return rec, name_buf, pw_buf, save_ptr, iface

    def run(self, case):
        self.case = case
        self.events.clear()
        rec, name_buf, pw_buf, save_ptr, iface = self.plant(case)
        # Three stack dwords: [EBP+8] = the first extra (read once and dropped),
        # [EBP+0xc] = the second extra, the string copied into +0xd5; the third only
        # keeps RET 0x8's cleanup slots inside written memory.
        eax = self.machine.call(FUNC, 0x5A5AA55A, pw_buf, 0x3B3B3B3B,
                                ecx=name_buf, edx=case.flags, limit=200_000)
        ctx = {"rec": rec, "name_buf": name_buf, "pw_buf": pw_buf, "save_ptr": save_ptr,
               "iface": iface, "ret": eax & 0xFFFFFFFF}
        return ctx


class Model:
    """The control flow transcribed from the disassembly, with mutation hooks.

    cx/dx track ECX/EDX exactly as the disasm's loads and hook returns leave them;
    frame pointers come from the constants at the top of this file.
    """

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case, ctx):
        m = self.m
        rec = ctx["rec"]
        flags = case.flags
        # The second copy loop leaves EDX one past the copied string: that is what the
        # class-flags call and the state-0/2 tail see, not the flag word (BX kept it).
        residue = rec + 0xD5 + len(case.pw) + 1
        cx, dx = rec, residue                      # after the prologue's loads
        ev = [("call", CLASS_FLAGS, rec, residue, ())]
        writes = {}                                # absolute address -> expected value
        writes[rec + 0x1EF] = 0 if m == "class_word_dropped" else flags & 0xFFFF

        def tail_events(out, ecx_, edx_, e8):
            writes[G_E8] = e8
            out.append(("call", CONNECT_SCREEN, ecx_, edx_, ()))
            out.append(("call", NEXT_SCREEN, ecx_, edx_, (L_TAIL_SCREEN,)))
            out.append(("call", TAIL_CALL, ecx_, edx_, ()))

        def dance_value():
            value = 4
            if flags & 4 and m != "hardcore_ignored":
                value = 0x804
            if flags & 0x20 and m != "expansion_or_dropped":
                value |= 0x100000
            return value

        # --- the state-1/3 gate block -----------------------------------------
        if case.state in (1, 3) and m != "gate_never_entered":
            dx = ctx["iface"]                      # MOV EDX,[DAT_0077abf0]
            ev.append(("call", ctx["stub"], rec, dx, ()))
            if case.vtable_r == 0:
                ev.append(("call", SCREENS_STOP, rec, dx, ()))
                ev.append(("call", PROCEED_CHECK, rec, dx, ()))
                if case.bf60 == 0 and m != "bf60_gate_dropped":
                    return ev, 0, writes
                cx, dx = rec, 0                    # MOV ECX,[rec]; PUSH 0; XOR EDX,EDX
                ev.append(("call", FRONT_INIT, rec, 0, (0,)))
                if case.c180 == 0 and m != "c180_gate_dropped":
                    return ev, 0, writes

        # --- the switch on DAT_007795ec ---------------------------------------
        state = case.state
        pw_empty = len(case.pw) == 0

        if state in (0, 2):
            v35e = 1 if state == 0 else 3
            if m == "state2_35e_wrong" and state == 2:
                v35e = 1
            writes[rec + 0x35E] = v35e
            writes[G_E8] = 1
            if state == 0:
                writes[rec + 0x19] = 0
            writes[rec + 0x209] = dance_value()
            # state 0 reloads EDX with the record at 0x434ac3; state 2 only does so on
            # the hardcore branch (0x434aeb), so its tail sees the copy-loop residue.
            if state == 0:
                tail_dx = rec
            elif flags & 4:
                tail_dx = rec
            else:
                tail_dx = residue
            ev.append(("call", TAIL_CALL, rec, tail_dx, ()))
            return ev, 1, writes

        if not pw_empty:
            cx, dx = ctx["pw_buf"], 0              # MOV ECX,[ebp+0xc]; XOR EDX,EDX
            ev.append(("call", GAME_TYPE, cx, dx, ()))
            gt = case.game_type & 0xFFFFFFFF
            if m == "game_type_2_fallthrough" and gt == 2:
                gt = 3                             # the mutant pretends result 2 fell through
            if gt == 1:
                return ev, 0, writes
            if gt == 2:
                tbl_id = ID_145B
                ev.append(("call", TBL_STRING, tbl_id, dx, ()))
                ev.append(("call", DIALOG, fake_string(tbl_id), D_MESSAGE, (1,)))
                return ev, 1, writes
            ev.append(("call", MCP_RESULT, cx, dx, ()))
            if case.mcp[0] != 0:
                ev.append(("call", CLOSE_REALM, cx, dx, ()))
                ev.append(("call", MCP_RESULT, cx, dx, ()))
                # the SUB chain at 0x434b79: result 2 takes 0x145b; only 0x47 keeps
                # 0x145c; every other result falls through to 0x145b.
                tbl_id = ID_145C if case.mcp[1] == 0x47 else ID_145B
                if m == "tbl_id_swapped":
                    tbl_id = ID_145C if tbl_id == ID_145B else ID_145B
                ev.append(("call", TBL_STRING, tbl_id, dx, ()))
                ev.append(("call", DIALOG, fake_string(tbl_id), D_MESSAGE, (1,)))
                return ev, 1, writes

            # the connect path
            ev.append(("call", SEND_NAME, cx, dx, (rec + 0xBD,)))
            ev.append(("call", CONNECT_SCREEN, cx, dx, ()))
            ev.append(("call", NEXT_SCREEN, cx, dx, (L_CONNECT_SCREEN,)))
            # the second MCP_RESULT of this run: the hook hands out mcp[i_mcp], and
            # i_mcp is 1 here — the connect path never sees a third MCP_RESULT answer.
            ev.append(("call", MCP_RESULT, cx, dx, ()))
            mcp3 = case.mcp[1] & 0xFFFFFFFF
            if mcp3 == 0x46:
                ev.append(("call", TEARDOWN, cx, dx, ()))
                ev.append(("call", TBL_STRING, ID_MSG, dx, ()))
                ev.append(("call", DIALOG, fake_string(ID_MSG), D_MESSAGE, (1,)))
                return ev, 0, writes
            ev.append(("call", CONN_ESTABLISHED, cx, dx, ()))
            b30_zero = case.b30 == 0
            if m == "b30_inverted":
                b30_zero = not b30_zero
            if b30_zero:
                ev.append(("call", TEARDOWN, cx, dx, ()))
                ev.append(("call", TBL_STRING, ID_MSG, dx, ()))
                ev.append(("call", DIALOG, fake_string(ID_MSG), D_MESSAGE, (1,)))
                return ev, 0, writes
            if mcp3 == 0x7B:
                src = rec + 0xBD
                ev.append(("call", VECTOR_CTOR, FRAME_B, 0, (FRAME_B, 2, 0x100, D_SOURCE)))
                ev.append(("call", VECTOR_CTOR, FRAME_B, FRAME_A, (FRAME_A, 2, 0x100, D_SOURCE)))
                ev.append(("call", NARROW_TO_WIDE, FRAME_A, src, (0x100,)))
                ev.append(("call", CLOSE_REALM, FRAME_A, src, ()))
                ev.append(("call", TBL_STRING, ID_2B89, src, ()))
                value = fake_string(ID_2B89)
                # [esp+4..] at the call: 0x100, FRAME_B, string, then the FRAME_A this
                # call site pushed before TBL_STRING; ADD ESP,0x10 discards all four.
                ev.append(("call", CONVERT_5269D0, FRAME_B, src,
                           (0x100, FRAME_B, value, FRAME_A)))
                ev.append(("call", TEARDOWN, FRAME_B, src, ()))
                if m != "b738_restore_dropped":
                    writes[G_B738] = ctx["save_ptr"]
                else:
                    writes[G_B738] = B738_SWAP     # the mutant forgets the restore
                ev.append(("call", DIALOG, FRAME_B, D_MESSAGE, (1,)))
                return ev, 0, writes
            if case.g9974 != 0:
                ev.append(("call", TEARDOWN, cx, dx, ()))
                return ev, 0, writes
            writes[rec + 0x35E] = 2                # DAT_00779974 zero: +0x35e = 2
            tail_events(ev, rec, 0, 3)             # MOV ECX,[rec] at 0x434d75; EDX stays 0
            return ev, 1, writes

        # the empty-second-string arm: clears, dances the writes, shared tail
        writes[rec + 0x22D] = 0
        if m == "empty35e_wrong":
            writes[rec + 0x35E] = 1
        else:
            writes[rec + 0x35E] = 4
        writes[rec + 0x209] = dance_value()
        tail_events(ev, rec, rec, 3)               # EDX holds the record pointer here
        return ev, 1, writes


def pat_value(off, size):
    """The pattern value an untouched record field reads back as."""
    return struct.unpack("<" + {1: "B", 2: "H", 4: "I"}[size], PAT[off:off + size])[0]


def check_case(rig, case, mutation=None):
    ctx = rig.run(case)
    ctx["stub"] = rig.stub_addr
    want_ev, want_ret, writes = Model(mutation).expected(case, ctx)
    if tuple(tuple(e) for e in rig.events) != tuple(want_ev):
        raise CaseFailure(f"events\n  got      {rig.events}\n  expected {want_ev}")
    if ctx["ret"] != want_ret:
        raise CaseFailure(f"return {ctx['ret']:#x} != expected {want_ret:#x}")
    # global dwords and the record's fields
    problems = []
    got_e8 = rig.machine.r32(G_E8)
    if got_e8 != writes.get(G_E8, E8_SENTINEL):
        problems.append(f"DAT_{G_E8:08x}: {got_e8:#x} != {writes.get(G_E8, E8_SENTINEL):#x}")
    got_b738 = rig.machine.r32(G_B738)
    want_b738 = writes.get(G_B738, ctx["save_ptr"])
    if got_b738 != want_b738:
        problems.append(f"DAT_{G_B738:08x}: {got_b738:#x} != {want_b738:#x}")
    rec = ctx["rec"]
    for off, size in REC_FIELDS:
        want = writes.get(rec + off)
        if want is None:
            want = pat_value(off, size)
        got = struct.unpack("<" + {1: "B", 2: "H", 4: "I"}[size], rig.machine.read(rec + off, size))[0]
        if got != want:
            problems.append(f"rec+{off:#x}({size}): {got:#x} != {want:#x}")
    # the two string-copy windows (the empty arm's clear is covered by its single NUL)
    name_win = case.name + b"\0"
    got = rig.machine.read(rec + 0xBD, len(name_win))
    if got != name_win:
        problems.append(f"name window at rec+0xbd: {got!r} != {name_win!r}")
    pw_win = case.pw + b"\0"
    got = rig.machine.read(rec + 0xD5, len(pw_win))
    if got != pw_win:
        problems.append(f"pw window at rec+0xd5: {got!r} != {pw_win!r}")
    if problems:
        raise CaseFailure("; ".join(problems))


def fixed_case(**over):
    base = dict(state=0, vtable_r=0, bf60=1, c180=1, game_type=0, mcp=[0, 0, 0], b30=1,
                g9974=0, flags=0x1234, name=b"hero", pw=b"secret")
    base.update(over)
    return Case(**base)


MUTANTS = [
    ("expects the class word at +0x1ef to stay zeroed", "class_word_dropped"),
    ("writes +0x35e = 1 on the empty-second-string arm", "empty35e_wrong"),
    ("ignores the hardcore bit when building +0x209", "hardcore_ignored"),
    ("ignores the expansion bit when building +0x209", "expansion_or_dropped"),
    ("writes +0x35e = 1 for state 2", "state2_35e_wrong"),
    ("never enters the interface-method gate block", "gate_never_entered"),
    ("ignores a zero FUN_0043bf60 answer in the gate block", "bf60_gate_dropped"),
    ("ignores a zero FUN_0043c180 answer in the gate block", "c180_gate_dropped"),
    ("treats game type 2 as an ordinary result", "game_type_2_fallthrough"),
    ("swaps the two realm-message string ids", "tbl_id_swapped"),
    ("inverts the FUN_00449b30 check on the connect path", "b30_inverted"),
    ("forgets to restore DAT_0070b738 on the 0x7b arm", "b738_restore_dropped"),
]


def mutant_shape(name):
    if name == "class_word_dropped":
        return fixed_case()
    if name in ("empty35e_wrong",):
        return fixed_case(state=5, pw=b"")
    if name == "hardcore_ignored":
        return fixed_case(flags=0x4)
    if name == "expansion_or_dropped":
        return fixed_case(flags=0x20)
    if name == "state2_35e_wrong":
        return fixed_case(state=2)
    if name == "gate_never_entered":
        return fixed_case(state=1, pw=b"x", game_type=3)
    if name in ("bf60_gate_dropped", "c180_gate_dropped"):
        over = dict(state=1, pw=b"x", game_type=1)
        over["bf60"] = 0 if name == "bf60_gate_dropped" else 1
        over["c180"] = 0 if name == "c180_gate_dropped" else 1
        return fixed_case(**over)
    if name == "game_type_2_fallthrough":
        return fixed_case(state=4, pw=b"x", game_type=2)
    if name == "tbl_id_swapped":
        return fixed_case(state=4, pw=b"x", game_type=3, mcp=[1, 2, 0])
    if name == "b30_inverted":
        return fixed_case(state=4, pw=b"x", game_type=3, mcp=[0, 0, 0x99], b30=0, g9974=1)
    if name == "b738_restore_dropped":
        return fixed_case(state=4, pw=b"x", game_type=3, mcp=[0, 0x7B])
    raise CaseFailure(f"unknown mutant {name!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261212)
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

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    made = 0
    while made < args.count:
        check_case(rig, make_case(rng))
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} frontend_char_enter")

    if args.mutation_check:
        for name, mutation in MUTANTS:
            try:
                check_case(rig, mutant_shape(mutation), mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {str(err).splitlines()[0][:70]}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()