# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x567c70 trade accept check of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python trade_accept_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00567c70

`FUN_00567c70` (1001 bytes, 0x567c70..0x568059, RET 0x10) checks a
trade accept between two player units. The stack args: the game
pointer, unit B, the first player data (pd1) and the second player
data (pd2); EAX carries unit A. Each player data's +0x5c record holds
a gold offer at +0xc.

The first record's offer (field3) is checked against unit A's gold
(stat 14) with a signed compare: a short gold undoes both and answers
the undo's return. When it passes, gold(B) + field3 is compared with
unit_stat12_x10000(B) unsigned: over cap undoes both and sends
PlrTrade.cpp lines 0xa2d (type 0xa) and 0xa2e (type 0x9). The second
record's offer (field4) runs the same two checks on unit B and unit A,
its over-cap path sending 0xa41 (type 0x9) and 0xa42 (type 0xa).

Then inv_trade_fits(pool=[game+0x1c], A, B, &out) with out preset to 0
at [ebp-4]. A 0 answer zeroes both offers and, for out != 0, sends
0xa51 (0x9) and 0xa52 (0xa), for out == 0 sends 0xa56 (0xa) and 0xa57
(0x9); each is followed by the undo. A nonzero answer runs the
takeable checks (trade_items_takeable, unit A with partner B, then B
with A), ORs 0x800000 into both unit +0xc8, sets both player data
+0x50 = 9, sends event 0xd for each with [game+0xa8] + 1, moves the
items (trade_move_items, A then B, then B then A), deducts each offer
(FUN_0053ff00 with -offer when the gold re-read still covers it) and
forwards each offer (FUN_0055b060), clears the interact info
(FUN_00554190), frees the backups (trade_backup_free), rebuilds the
scroll skill counts and sends 0xa9c and 0xa9d (type 0xd). A failed
takeable or move undoes both. The answer is the last callee's return:
the undo's for the undo exits, the S->C 0x77 send's for the send
exits.

The undo (trade_undo_both) is reached from 8 sites here, each with
ESI the game, EBX unit B, EDI unit A and the two player data on the
stack.

Callers: one reference. XrefsTo (2026-12-12):
`0056855f -> 00567c70 [UNCONDITIONAL_CALL]  in FUN_00568060`

Provenance: disassembled 2026-12-12 with Ghidra headless (`Disasm
0x567c70 0x568060`, `XrefsTo 0x567c70`, `Disasm 0x568060 0x568560`,
`Disasm 0x622e70 0x622e90`). The slices:

    00567c76  MOV ESI,[EBP+0x10]            ; ESI = pd1
    00567c79  MOV EBX,[ESI+0x5c]            ; EBX = rec1
    00567c7c  CMP dword [EBX+0xc],0x0       ; field3
    00567c81  MOV EDI,EAX                   ; EDI = unit A
    00567c93  CMP EAX,[EBX+0xc] / JGE       ; gold(A) vs field3, signed
    00567cca  CMP EBX,EAX / JBE             ; gold(B)+field3 vs cap(B)
    00567dca  LEA ECX,[EBP-0x4] ... CALL    ; inv_trade_fits(pool,A,B,&out)
    00567ebf  OR dword [EDI+0xc8],0x800000  ; the trade flag on unit A
    00567edd  MOV dword [EDX+0x50],9        ; the player data state
    00567ee3  MOV EDX,[EBX+0xa8] ... ADD 1  ; the event seed
    00567f66  CMP EAX,EBX / JL              ; the deduct re-check
    00567fd1  PUSH EDI / CALL 0x554190      ; clear the interact info
    00568056  RET 0x10
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x567C70
END = 0x568059
NAME = "trade_accept_check"
CALL_LIMIT = 200_000
M32 = 0xFFFFFFFF

# the hooked callees and the stack size each call site passes (RET n)
STAT_VALUE = 0x625480      # (unit, stat, layer) -> value, RET 0xc
CAP_UNIT = 0x622E70        # (unit) -> level * 10000, RET 4
UNDO_BOTH = 0x567B00       # ESI game, EBX B, EDI A, (pd1, pd2), RET 8
CLIENT_GET = 0x5531C0      # ECX unit, EDX file, (line) -> client, RET 4
SCMD_77 = 0x53CAB0         # ECX client, DL type, RET 0
TRADE_FITS = 0x63E370      # (pool, A, B, &out) -> fits, RET 0x10
TAKEABLE = 0x5672D0        # EAX unit, EBX partner, (game) -> ok, RET 4
MOVE_ITEMS = 0x5670E0      # EBX game, (p1, p2) -> ok, RET 8
SEND_EVENT = 0x5417D0      # ECX game, EDX unit, (type, seedp, 0, 0), RET 0x10
STAT_ADJUST = 0x53FF00     # ECX unit, EDX stat, (delta), RET 4
GOLD_FORWARD = 0x55B060    # ECX game, EDX unit, (amount), RET 4
CLEAR_INTERACT = 0x554190  # (unit), RET 4
BACKUP_FREE = 0x566BF0     # ECX game, EDX unit, RET 0
REBUILD_SCROLLS = 0x55FA40 # ECX game, EDX unit, RET 0

FILE_STR = 0x6E11D8        # the .\PLAYER\PlrTrade.cpp string the sends name
CLIENT_A = 0x71000001      # the client pointer the getter answers for unit A
CLIENT_B = 0x71000002      # the client pointer the getter answers for unit B

STAT_GOLD = 0xE            # the gold stat the checks read

RET_UNDO = 0x11
RET_SCMD = 0x22
RET_EVENT = 0x33
RET_SET = 0x44
RET_FWD = 0x55
RET_CLEAR = 0x66
RET_FREE = 0x77
RET_REBUILD = 0x88

STOCK = bytes.fromhex(
    "558bec5153568b75108b5e5c837b0c00"
    "578bf80f84940000006a006a0e57e8ed"
    "d70b003b430c7d198b45148b5d0c5056"
    "8b7508e858feffff5f5e5b8be55dc210"
    "008b750c6a006a0e56e8c2d70b008b4b"
    "0c568d1c08e8a6b10b003bd876528b55"
    "148b4510528bde8b750850e820feffff"
    "682d0a0000bad8116e008bcfe8cfb4fe"
    "ffb20a8bc8e8b64dfdff682e0a0000ba"
    "d8116e008bcbe8b5b4feffb2098bc8e8"
    "9c4dfdff5f5e5b8be55dc210008b750c"
    "8b4d148b595c837b0c000f8494000000"
    "6a006a0e56e846d70b003b430c7d1b8b"
    "55148b4510528bde8b750850e8affdff"
    "ff5f5e5b8be55dc210006a006a0e57e8"
    "1cd70b008b4b0c578d1c08e800b10b00"
    "3bd876508b55148b4510528bde8b7508"
    "50e87afdffff68410a0000bad8116e00"
    "8bcfe829b4feffb2098bc8e8104dfdff"
    "8b4d0c68420a0000bad8116e00e80eb4"
    "feffb20a8bc8e8f54cfdff5f5e5b8be5"
    "5dc210008b5d088b531c8d4dfc515657"
    "52c745fc00000000e893650d0085c00f"
    "85aa0000008b45108b485c8b5d1433c0"
    "89410c8b535c89420c3945fcbad8116e"
    "008bcf744568510a0000e8b1b3feffb2"
    "098bc8e8984cfdff68520a0000bad811"
    "6e008bcee897b3feffb20a8bc8e87e4c"
    "fdff8b4510538bde8b750850e8bffcff"
    "ff5f5e5b8be55dc2100068560a0000e8"
    "6cb3feffb20a8bc8e8534cfdff68570a"
    "0000bad8116e008bcee852b3feffb209"
    "8bc8e8394cfdff8b4510538bde8b7508"
    "50e87afcffff5f5e5b8be55dc2100053"
    "8bde8bc7e837f4ffff85c00f849d0100"
    "008b4d08518bdf8bc6e822f4ffff85c0"
    "0f848801000085ffb800008000740609"
    "87c800000085f674060986c80000008b"
    "55108b4d148b5d08b809000000894250"
    "8941508b93a80000006a006a0083c201"
    "526a0d8bd78bcbe8d498fdff8b83a800"
    "00006a006a0083c001506a0d8bd68bcb"
    "e8bb98fdff5657e8c4f1ffff84c0751b"
    "8b4d148b5510518bde8b750852e8cefb"
    "ffff5f5e5b8be55dc210005756e89ef1"
    "ffff84c00f84f40000008b55108b425c"
    "83780c0089451074338b580c6a006a0e"
    "57e81ad50b003bc37c0ff7db53ba0e00"
    "00008bcfe8877ffdff8b45108b480c8b"
    "5d08518bd68bcbe8d430ffff8b55148b"
    "425c83780c0089451074368b400c6a00"
    "6a0e56894508e8d5d40b008b4d083bc1"
    "7c0ff7d951ba0e0000008bcee83f7ffd"
    "ff8b4d108b510c528bd78bcbe88f30ff"
    "ff57e8b9c1feff56e8b3c1feff8bd78b"
    "cbe80aecffff8bd68bcbe801ecffff8b"
    "d78bcbe8487affff8bd68bcbe83f7aff"
    "ff689c0a0000bad8116e008bcfe8aeb1"
    "feffb20d8bc8e8954afdff689d0a0000"
    "bad8116e008bcee894b1feffb20d8bc8"
    "e87b4afdff5f5e5b8be55dc210008b45"
    "148b4d10508bde8b750851e8b0faffff"
    "5f5e5b8be55dc21000"
)
assert len(STOCK) == END - FUNC


def wrap(v):
    return v & M32


def s32(v):
    v &= M32
    return v - 0x100000000 if v >= 0x80000000 else v


def gold_at(case, key, ix):
    """The gold of a unit at re-read ix: a list walks the reads and the
    last entry repeats once the list runs out."""
    v = case[key]
    if isinstance(v, list):
        v = v[ix] if ix < len(v) else v[-1]
    return v & M32


def model(case, mutation=None):
    """Transcribe the function: the answer register, the call log and
    the memory the function writes."""
    A = case["A"]
    B = case["B"]
    game = case["game"]
    pd1 = case["pd1"]
    pd2 = case["pd2"]
    pool = case["pool"]
    field3 = case["field3"]
    field4 = case["field4"]
    fits = case["fits"]
    out = case["out"]
    takeA = case["takeA"]
    takeB = case["takeB"]
    moveAB = case["moveAB"]
    moveBA = case["moveBA"]
    seed = case["seed"]

    log = []
    st = {"eax": 0, "giA": 0, "giB": 0}
    mem = {"flagA": case["flagA"], "flagB": case["flagB"],
           "state1": case["state1"], "state2": case["state2"],
           "field1": field3, "field2": field4, "seed_g": seed}

    def result():
        return {"eax": st["eax"] & M32, "log": tuple(log), "mem": mem}

    def client_of(unit):
        return CLIENT_A if unit == A else CLIENT_B

    def gold(unit):
        log.append(("stat", unit, STAT_GOLD, 0))
        if unit == A:
            v = gold_at(case, "goldA", st["giA"])
            st["giA"] += 1
        else:
            v = gold_at(case, "goldB", st["giB"])
            st["giB"] += 1
        st["eax"] = v
        return v

    def cap(unit):
        log.append(("cap", unit))
        v = (case["capA"] if unit == A else case["capB"]) & M32
        st["eax"] = v
        return v

    def undo(at=None):
        if mutation == "undo_missing_exitA" and at == "A":
            return
        entry = ("undo", game, B, A, pd1, pd2)
        if mutation == "undo_partner_swapped":
            entry = ("undo", game, A, B, pd1, pd2)
        log.append(entry)
        st["eax"] = RET_UNDO

    def client_get(unit, line):
        log.append(("client", unit, FILE_STR, line))
        st["eax"] = client_of(unit)

    def scmd(client, typ):
        log.append(("scmd", client, typ))
        st["eax"] = RET_SCMD

    def fits_call():
        log.append(("fits", pool, A, B, 0))
        st["eax"] = fits & M32
        return fits

    def takeable_call(unit, partner):
        log.append(("takeable", unit, partner, game))
        v = (takeA if unit == A else takeB) & M32
        st["eax"] = v
        return v

    def move_call(p1, p2):
        log.append(("move", p1, p2, game))
        v = (moveAB if p1 == A else moveBA) & M32
        st["eax"] = v
        return v

    def event_call(unit):
        seedp = seed if mutation == "event_seed_not_incremented" else seed + 1
        log.append(("event", game, unit, 0xD, seedp & M32, 0, 0))
        st["eax"] = RET_EVENT

    def stat_set_call(unit, delta):
        log.append(("stat_set", unit, STAT_GOLD, delta & M32))
        st["eax"] = RET_SET

    def gold_fwd_call(unit, amount):
        log.append(("gold_fwd", game, unit, amount & M32))
        st["eax"] = RET_FWD

    def clear_call(unit):
        log.append(("clear", unit))
        st["eax"] = RET_CLEAR

    def free_call(unit):
        log.append(("free", game, unit))
        st["eax"] = RET_FREE

    def rebuild_call(unit):
        log.append(("rebuild", game, unit))
        st["eax"] = RET_REBUILD

    def gold_short(value, offer):
        if mutation == "gold_check_unsigned":
            return value < offer
        return s32(value) < s32(offer)

    def cap_over(total, limit):
        if mutation == "cap_signed":
            return s32(total) > s32(limit)
        if mutation == "cap_boundary_off_by_one":
            return total >= limit
        return total > limit

    # the first player data's offer against unit A, then unit B's cap
    if field3 != 0:
        if gold_short(gold(A), field3):
            if mutation == "exitA_extra_send":
                client_get(A, 0xA2D)
                scmd(client_of(A), 0xA)
            undo("A")
            return result()
        total = (gold(B) + field3) & M32
        if cap_over(total, cap(B)):
            undo("B")
            types = (0x9, 0xA) if mutation == "exitB_types_swapped" else (0xA, 0x9)
            client_get(A, 0xA2D)
            scmd(client_of(A), types[0])
            if mutation != "exitB_missing_second_send":
                client_get(B, 0xA2E)
                scmd(client_of(B), types[1])
            return result()

    # the second player data's offer against unit B, then unit A's cap
    if field4 != 0:
        if gold_short(gold(B), field4):
            undo("C")
            return result()
        total = (gold(A) + field4) & M32
        if cap_over(total, cap(A)):
            undo("D")
            lines = (0xA42, 0xA41) if mutation == "exitD_lines_swapped" else (0xA41, 0xA42)
            types = (0xA, 0x9) if mutation == "exitD_types_swapped" else (0x9, 0xA)
            client_get(A, lines[0])
            scmd(client_of(A), types[0])
            client_get(B, lines[1])
            scmd(client_of(B), types[1])
            return result()

    # the inventory fit test
    fits_call()
    if fits == 0:
        if mutation != "fits_zeroing_missing":
            mem["field1"] = 0
            mem["field2"] = 0
        inverted = mutation == "out_test_inverted"
        if (out != 0) != inverted:
            client_get(A, 0xA51)
            scmd(client_of(A), 0x9)
            client_get(B, 0xA52)
            scmd(client_of(B), 0xA)
        else:
            client_get(A, 0xA56)
            scmd(client_of(A), 0xA)
            client_get(B, 0xA57)
            scmd(client_of(B), 0x9)
        undo("E" if (out != 0) != inverted else "F")
        return result()

    # the takeable checks, the trade flag and the player data state
    if takeable_call(A, B) == 0:
        undo("J")
        return result()
    if takeable_call(B, A) == 0:
        undo("J")
        return result()
    if mutation != "flag_or_missing":
        if mutation == "flag_overwrite_not_or":
            mem["flagA"] = 0x800000
            mem["flagB"] = 0x800000
        else:
            mem["flagA"] |= 0x800000
            mem["flagB"] |= 0x800000
    if mutation != "state_write_missing":
        mem["state1"] = 9
        mem["state2"] = 9
    event_call(A)
    event_call(B)

    # the two item moves
    if move_call(A, B) == 0:
        undo("G")
        return result()
    second = (A, B) if mutation == "move_args_not_swapped" else (B, A)
    if second == (B, A):
        if move_call(B, A) == 0:
            if mutation != "move2_result_ignored":
                undo("J")
                return result()
    else:
        if move_call(A, B) == 0:
            if mutation != "move2_result_ignored":
                undo("J")
                return result()

    # the gold accounting: deduct when the re-read still covers, forward
    if field3 != 0:
        if mutation == "deduct_recheck_missing":
            stat_set_call(A, -field3)
        else:
            if s32(gold(A)) >= s32(field3):
                stat_set_call(A, -field3)
        target = A if mutation == "fwd_targets_swapped" else B
        if mutation != "forward_guarded_by_deduct" or \
                s32(gold_at(case, "goldA", st["giA"] - 1)) >= s32(field3):
            gold_fwd_call(target, field3)
    if field4 != 0:
        if mutation == "deduct_recheck_missing":
            stat_set_call(B, -field4)
        else:
            if s32(gold(B)) >= s32(field4):
                stat_set_call(B, -field4)
        target = B if mutation == "fwd_targets_swapped" else A
        if mutation != "forward_guarded_by_deduct" or \
                s32(gold_at(case, "goldB", st["giB"] - 1)) >= s32(field4):
            gold_fwd_call(target, field4)

    # the finish: clear, free, rebuild, then the two sends
    if mutation != "finish_clear_missing":
        clear_call(A)
        clear_call(B)
    free_call(A)
    free_call(B)
    rebuild_call(A)
    rebuild_call(B)
    client_get(A, 0xA9C)
    ftyp = 0xE if mutation == "final_type_wrong" else 0xD
    scmd(client_of(A), ftyp)
    client_get(B, 0xA9D)
    scmd(client_of(B), ftyp)
    return result()


MUTATIONS = (
    "undo_partner_swapped",
    "undo_missing_exitA",
    "exitA_extra_send",
    "exitB_missing_second_send",
    "exitB_types_swapped",
    "exitD_lines_swapped",
    "exitD_types_swapped",
    "cap_signed",
    "cap_boundary_off_by_one",
    "gold_check_unsigned",
    "deduct_recheck_missing",
    "forward_guarded_by_deduct",
    "fwd_targets_swapped",
    "fits_zeroing_missing",
    "out_test_inverted",
    "flag_or_missing",
    "flag_overwrite_not_or",
    "state_write_missing",
    "event_seed_not_incremented",
    "move_args_not_swapped",
    "move2_result_ignored",
    "finish_clear_missing",
    "final_type_wrong",
)


class Rig:
    """One emulator for many runs: the hooks are registered once and
    read the per-run state."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        if bytes(m.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the "
                             f"{len(STOCK)} body bytes the oracle rebuilds")
        self.state = None
        m.hook(STAT_VALUE, self._stat, 3)
        m.hook(CAP_UNIT, self._cap, 1)
        m.hook(UNDO_BOTH, self._undo, 2)
        m.hook(CLIENT_GET, self._client, 1)
        m.hook(SCMD_77, self._scmd, 0)
        m.hook(TRADE_FITS, self._fits, 4)
        m.hook(TAKEABLE, self._takeable, 1)
        m.hook(MOVE_ITEMS, self._move, 2)
        m.hook(SEND_EVENT, self._event, 4)
        m.hook(STAT_ADJUST, self._stat_set, 1)
        m.hook(GOLD_FORWARD, self._gold_fwd, 1)
        m.hook(CLEAR_INTERACT, self._clear, 1)
        m.hook(BACKUP_FREE, self._free, 0)
        m.hook(REBUILD_SCROLLS, self._rebuild, 0)

    def _stat(self, e):
        unit = e.arg(0)
        stat = e.arg(1)
        layer = e.arg(2)
        self.state["log"].append(("stat", unit, stat, layer))
        case = self.state["case"]
        if unit == case["A"]:
            v = gold_at(case, "goldA", self.state["giA"])
            self.state["giA"] += 1
        else:
            v = gold_at(case, "goldB", self.state["giB"])
            self.state["giB"] += 1
        return v

    def _cap(self, e):
        unit = e.arg(0)
        self.state["log"].append(("cap", unit))
        case = self.state["case"]
        return (case["capA"] if unit == case["A"] else case["capB"]) & M32

    def _undo(self, e):
        g = e.mu.reg_read(UC_X86_REG_ESI)
        b = e.mu.reg_read(UC_X86_REG_EBX)
        a = e.mu.reg_read(UC_X86_REG_EDI)
        self.state["log"].append(("undo", g, b, a, e.arg(0), e.arg(1)))
        return RET_UNDO

    def _client(self, e):
        unit = e.mu.reg_read(UC_X86_REG_ECX)
        f = e.mu.reg_read(UC_X86_REG_EDX)
        self.state["log"].append(("client", unit, f, e.arg(0)))
        return self.state["clients"].get(unit, 0)

    def _scmd(self, e):
        client = e.mu.reg_read(UC_X86_REG_ECX)
        typ = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        self.state["log"].append(("scmd", client, typ))
        return RET_SCMD

    def _fits(self, e):
        self.state["log"].append(("fits", e.arg(0), e.arg(1), e.arg(2), e.r32(e.arg(3))))
        case = self.state["case"]
        e.w32(e.arg(3), case["out"] & M32)
        return case["fits"] & M32

    def _takeable(self, e):
        unit = e.mu.reg_read(UC_X86_REG_EAX)
        partner = e.mu.reg_read(UC_X86_REG_EBX)
        self.state["log"].append(("takeable", unit, partner, e.arg(0)))
        case = self.state["case"]
        return (case["takeA"] if unit == case["A"] else case["takeB"]) & M32

    def _move(self, e):
        p1 = e.arg(0)
        p2 = e.arg(1)
        self.state["log"].append(("move", p1, p2,
                                  e.mu.reg_read(UC_X86_REG_EBX)))
        case = self.state["case"]
        return (case["moveAB"] if p1 == case["A"] else case["moveBA"]) & M32

    def _event(self, e):
        g = e.mu.reg_read(UC_X86_REG_ECX)
        unit = e.mu.reg_read(UC_X86_REG_EDX)
        self.state["log"].append(("event", g, unit, e.arg(0), e.arg(1),
                                  e.arg(2), e.arg(3)))
        return RET_EVENT

    def _stat_set(self, e):
        unit = e.mu.reg_read(UC_X86_REG_ECX)
        stat = e.mu.reg_read(UC_X86_REG_EDX)
        self.state["log"].append(("stat_set", unit, stat, e.arg(0)))
        return RET_SET

    def _gold_fwd(self, e):
        g = e.mu.reg_read(UC_X86_REG_ECX)
        unit = e.mu.reg_read(UC_X86_REG_EDX)
        self.state["log"].append(("gold_fwd", g, unit, e.arg(0)))
        return RET_FWD

    def _clear(self, e):
        self.state["log"].append(("clear", e.arg(0)))
        return RET_CLEAR

    def _free(self, e):
        g = e.mu.reg_read(UC_X86_REG_ECX)
        unit = e.mu.reg_read(UC_X86_REG_EDX)
        self.state["log"].append(("free", g, unit))
        return RET_FREE

    def _rebuild(self, e):
        g = e.mu.reg_read(UC_X86_REG_ECX)
        unit = e.mu.reg_read(UC_X86_REG_EDX)
        self.state["log"].append(("rebuild", g, unit))
        return RET_REBUILD

    def run(self, case):
        m = self.machine
        pool = m.alloc(0x40)
        game = m.alloc(0x200)
        A = m.alloc(0x200)
        B = m.alloc(0x200)
        rec1 = m.alloc(0x20)
        rec2 = m.alloc(0x20)
        pd1 = m.alloc(0x100)
        pd2 = m.alloc(0x100)
        gv = m.view("game", game)
        gv.pool = pool
        gv.frame = case["seed"] & M32
        m.view("unit", A).flags_ex = case["flagA"] & M32
        m.view("unit", B).flags_ex = case["flagB"] & M32
        m.w32(rec1 + 0xC, case["field3"] & M32)
        m.w32(rec2 + 0xC, case["field4"] & M32)
        m.w32(pd1 + 0x50, case["state1"] & M32)
        m.w32(pd2 + 0x50, case["state2"] & M32)
        m.w32(pd1 + 0x5C, rec1)
        m.w32(pd2 + 0x5C, rec2)
        case.update(game=game, A=A, B=B, pd1=pd1, pd2=pd2,
                    rec1=rec1, rec2=rec2, pool=pool)
        self.state = {"case": case, "log": [], "giA": 0, "giB": 0,
                      "clients": {A: CLIENT_A, B: CLIENT_B}}
        if case.get("stack_sentinel"):
            base = emu.STACK + emu.STACK_SIZE - 0x1000
            m.mu.mem_write(base - 0x80, (case["stack_sentinel"] & M32).to_bytes(4, "little") * 24)
        eax = m.call(FUNC, game, B, pd1, pd2, limit=CALL_LIMIT,
                     ecx=case.get("stack_sentinel", 0), regs={"eax": A})
        mem = {"flagA": m.view("unit", A).flags_ex,
               "flagB": m.view("unit", B).flags_ex,
               "state1": m.r32(pd1 + 0x50), "state2": m.r32(pd2 + 0x50),
               "field1": m.r32(rec1 + 0xC), "field2": m.r32(rec2 + 0xC),
               "seed_g": gv.frame}
        return {"eax": eax & M32, "log": tuple(self.state["log"]),
                "mem": mem}


def case(**kw):
    base = {"field3": 0, "field4": 0, "goldA": 0, "goldB": 0,
            "capA": 0, "capB": 0, "seed": 0, "flagA": 0, "flagB": 0,
            "state1": 0, "state2": 0, "fits": 0, "out": 0,
            "takeA": 1, "takeB": 1, "moveAB": 1, "moveBA": 1}
    base.update(kw)
    return base


def fixed_cases():
    """The pinned cases: one per branch and boundary the model reads."""
    return [
        # 1: exit A, unit A's gold short of the offer (signed)
        case(field3=0x100, goldA=0x80),
        # 2: exit A, unit A's gold has the high bit (signed short)
        case(field3=0x10, goldA=0xFFFFFFF0),
        # 3: unit A's gold equal to the offer continues to success
        case(field3=0x100, goldA=0x100, goldB=0x1000, capB=0x2000,
             fits=1),
        # 4: exit B, unit B's gold plus the offer over cap(B)
        case(field3=0x100, goldA=0x1000, goldB=0x1000, capB=0x1000),
        # 5: cap(B) with the high bit, the total continues unsigned
        case(field3=0x10, goldA=0x1000, goldB=0x100, capB=0xFFFF0000,
             fits=1),
        # 6: exit C, unit B's gold short of the second offer
        case(field4=0x200, goldB=0x100),
        # 7: exit D, unit A's gold plus the offer over cap(A)
        case(field4=0x200, goldB=0x1000, goldA=0x1000, capA=0x1000),
        # 8: the fit answers 0 with out 0, exit F
        case(field3=0x100, field4=0x200, goldA=0x1000, goldB=0x2000,
             capA=0x7FFFFFFF, capB=0x7FFFFFFF, fits=0, out=0),
        # 9: the fit answers 0 with out 1, exit E
        case(field3=0x100, field4=0x200, goldA=0x1000, goldB=0x2000,
             capA=0x7FFFFFFF, capB=0x7FFFFFFF, fits=0, out=1),
        # 10: the fit answering 0 zeroes both offers; incoming ECX carries the
        # sentinel the prologue pushes into the out slot, so a missing zeroing
        # shows in the fits record
        case(field3=0x100, field4=0x200, goldA=0x1000, goldB=0x2000,
             capA=0x7FFFFFFF, capB=0x7FFFFFFF, fits=0, out=0,
             stack_sentinel=0xA5A5A5A5),
        # 11: the success path with both offers
        case(field3=0x100, field4=0x200, goldA=0x1000, goldB=0x2000,
             capA=0x7FFFFFFF, capB=0x7FFFFFFF, flagA=0x00400000,
             flagB=0x00100000, state1=4, state2=3, fits=1),
        # 12: the first offer's deduct re-check skips the deduct
        case(field3=0x100, goldA=[0x1000, 0x10], goldB=0x1000,
             capB=0x10000, fits=1),
        # 13: the second offer's deduct re-check skips the deduct
        case(field4=0x200, goldA=0x1000, goldB=[0x2000, 0x20],
             capA=0x10000, fits=1),
        # 14: the first item move fails, exit G
        case(field3=0x100, field4=0x200, goldA=0x1000, goldB=0x2000,
             capA=0x7FFFFFFF, capB=0x7FFFFFFF, fits=1, moveAB=0),
        # 15: the second item move fails, exit J
        case(field3=0x100, field4=0x200, goldA=0x1000, goldB=0x2000,
             capA=0x7FFFFFFF, capB=0x7FFFFFFF, fits=1, moveBA=0),
        # 16: the first takeable check fails, exit J
        case(field3=0x100, field4=0x200, goldA=0x1000, goldB=0x2000,
             capA=0x7FFFFFFF, capB=0x7FFFFFFF, fits=1, takeA=0),
        # 17: the second takeable check fails, exit J
        case(field3=0x100, field4=0x200, goldA=0x1000, goldB=0x2000,
             capA=0x7FFFFFFF, capB=0x7FFFFFFF, fits=1, takeB=0),
        # 18: the total equal to cap(B) continues, the boundary
        case(field3=0x100, goldA=0x1000, goldB=0x100, capB=0x200,
             fits=1),
        # 19: success with no offers at all
        case(fits=1),
    ]


def random_case(rng):
    """A random trade: the two offers, the gold sequences, the caps, the
    fit and the takeable/move answers varied over the branches."""
    def offer():
        return rng.choice([0, rng.randint(1, 0x10000)])

    def gold_seq():
        if rng.random() < 0.3:
            return [rng.randint(0, 0x20000), rng.randint(0, 0x20000)]
        if rng.random() < 0.1:
            return rng.randint(0x80000000, 0xFFFFFFFF)
        return rng.randint(0, 0x20000)

    def cap():
        if rng.random() < 0.2:
            return rng.randint(0x80000000, 0xFFFFFFFF)
        return rng.randint(0, 0x7FFFFFFF)

    return case(field3=offer(), field4=offer(), goldA=gold_seq(),
                goldB=gold_seq(), capA=cap(), capB=cap(),
                seed=rng.randint(0, 0xFFFFFFFF),
                flagA=rng.randint(0, 0xFFFFFFFF),
                flagB=rng.randint(0, 0xFFFFFFFF),
                state1=rng.randint(0, 9), state2=rng.randint(0, 9),
                fits=rng.randint(0, 1), out=rng.randint(0, 1),
                takeA=rng.randint(0, 1), takeB=rng.randint(0, 1),
                moveAB=rng.randint(0, 1), moveBA=rng.randint(0, 1))


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "eax":
        return f"got=0x{got:08x} want=0x{want:08x}"
    if key == "log":
        for index in range(max(len(got), len(want))):
            g = got[index] if index < len(got) else None
            w = want[index] if index < len(want) else None
            if g != w:
                return f"entry {index}: got={g} want={w}"
        return f"length got={len(got)} want={len(want)}"
    if key == "mem":
        for subkey in want:
            if got.get(subkey) != want[subkey]:
                return (f"{subkey}: got=0x{got.get(subkey, 0):08x} "
                        f"want=0x{want[subkey]:08x}")
        return "mem differs"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the
    model key by key. Return a message on the first difference, else
    None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()