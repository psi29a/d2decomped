# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004c1350 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python equipment_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004c1350

`FUN_004c1350` (862 bytes, 0x4c1350..0x4c16b5) is the equipment check the two
"check equipment" packet handlers run on a player (net-packets.md: ids 0x47/0x48
call `FUN_004c1bc0`/`FUN_004c1bf0`, which tail here): body-slot items get checked
against their requirements (`FUN_004c10e0`), item flag 0x4000 gets set or cleared,
and the look is refreshed at the end. Its fifteen callers are the unit-facing
wrappers in 0x4c1bc0..0x4c4aa0; TODO.md's count matches the xref list.

Calling shape: one register argument — EBX is the unit pointer (the prologue tests
it immediately and every helper call derives from it). No stack arguments, plain
RET via MOV ESP,EBP. Entry guard: return at once when the unit is null; otherwise
require bit 9 of [unit+0xc4] (a zero unit type passes the guard unconditionally).
A null inventory ([unit+0x60]) exits before any pass runs.

Three slot walks over the eleven body slots (counters 0..10), preceded by one node
walk when an inventory record exists, then a tail:

- node walk: `FUN_0063b2c0` takes the first cursor, `FUN_0063dfd0` validates it
  (marker word 4 at +0, else zero), `FUN_0063e020` must answer byte 1 from data+0x69,
  then gear-active (0x62ff70) and an eligibility word (0x625820) gate the can-wear
  check (fastcall `FUN_004c10e0`, unit ECX, item EDX). A nonzero can-wear answer
  runs the red path: `FUN_006280d0(item, 0x4000, 0)` then the update black box
  `FUN_004c0d20` (EDI=unit, one pushed dword). The cursor advances with
  `FUN_0063dfa0`.
- pass A (slots): flag tests through `FUN_006280a0(item, flag, line, file)` for
  0x100/0x203 and 0x4000/0x208 gate each slot; a set flag needs the 0x625820 word
  nonzero to continue. Then fastcall `FUN_004c10e0`: a NONZERO answer skips the
  slot, zero sets flag 0x4000 with mode 1 and runs `FUN_00623d60` (unit, item) ->
  AL; that byte is pushed as `FUN_004c1290`'s stack argument (ESI=owner, EDI=item),
  and the loop marks [EBP-0xc]=1 on the way out.
- pass B (slots): flag tests 0x100/0x226 (skip when set) and 0x4000/0x22a (set
  continues; clear needs the 0x625820 word zero). Can-wear nonzero continues:
  clears flag 0x4000 (mode 0), stores `FUN_00623d60`'s AL byte, skips items whose
  data byte (`FUN_00627d40`) is 0xb/0xc, runs the wield bookkeeping pair
  (0x63d2b0 inv/item, fastcall 0x46f280 unit/byte), the update path when
  [item+0x10]==1 and the 0x625820 word is zero (`FUN_004c0d20` with EDI=unit and
  pushed 1), and then `FUN_0063d1d0` (inv, item) on every path. A completing slot raises the retry
  flag; while it stays up and the retry counter (starts at 0x64) is nonzero the
  whole pass runs again.
- pass C (slots): only items whose quality word (`FUN_00627e70`) equals 5 continue,
  with both 0x100/0x247 and 0x4000/0x248 tests clear; a test answer equal to the
  unit's type word runs `FUN_0063bef0` on the inventory first. Then the stat-list
  detach (`FUN_006277f0` owner, item) and the update black box run per slot.
- tail: `FUN_004c1200` gets the unit in ESI and the stats record built by
  `FUN_004c1160` (EAX=unit, ESI=out) in EDI; when anything was processed ([EBP-0xc])
  and the unit type word is zero, own-player look refresh runs 0x46f950 then
  0x470610 (ECX=unit, EDX=0); another type word gets `FUN_004aff60`
  (ECX=7, EDX=unit, one stack word).

Every helper is hooked; conventions come from existing oracles/docs: slot get
0x63bde0 nstack 2 (arm_box), flag test 0x6280a0 nstack 4 (ammo_out), node chain
0x63b2c0/0x63dfd0/0x63dfa0 nstack 1 (corpse_pickup_passes), 0x625820 nstack 2
(cited_core), 0x6280d0 nstack 3 / 0x63d2b0 nstack 2 (blocking_top20), 0x627e70
nstack 1 (engine_item_gfx), 0x6277f0 nstack 2 (inventory_lists), 0x4c0d20 black
box nstack 1 with EDI as its record (its prologue saves ECX and tests EDI). The
observable is the ordered call log with symbolic structure identities plus the
stats record words. `--mutation-check` plants control-flow defects in the model
only.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C1350               # the equipment check; register-only entry (EBX)
FILE_STR = 0x6DAB78           # ".\UNIT\Item.cpp", every flag test's file argument
ROWS = 11                     # body-slot walks run counters 0..10
GUARD_BIT = 9                 # bit of [unit+0xc4] the entry guard tests
RETRY_INIT = 0x64             # pass B's retry counter start
CALL_LIMIT = 2_000_000
STAT_WORDS = 7                # FUN_004c1160 fills this many output words


class Rig:
    """One emulator. A case owns the unit fields, the slot items and every helper
    answer; the run records an ordered call log with symbolic identities."""

    def __init__(self, exe):
        self.m = emu.Emu(exe)
        self.log = []
        self.stat_rec = [0] * STAT_WORDS      # FUN_004c1160's output record
        self.ptr2sym = {}

    def _sym(self, ptr, hint):
        self.ptr2sym[ptr] = hint
        return hint

    def build(self, case):
        m = self.m
        self.case = case
        self.log.clear()
        self.ptr2sym.clear()
        unit = m.alloc(0x200)
        m.mu.mem_write(unit, bytes(0x200))
        self.unit = unit
        self._sym(unit, "unit")
        m.w32(unit + 0x00, case["type"])                    # the word the entry tests
        if case.get("guard"):
            m.w32(unit + 0xC4, 1 << GUARD_BIT)
        invrec = 0
        if case["inv"]:
            invrec = m.alloc(0x20)
            m.mu.mem_write(invrec, bytes(0x20))
            self._sym(invrec, "invrec")
            m.w32(unit + 0x60, invrec)
        self.items = {}                                    # slot -> (ptr, kind, sym)
        for slot in range(ROWS):
            kind = case["slots"].get(slot)
            if kind is None:
                continue
            ptr = m.alloc(0x40)
            m.mu.mem_write(ptr, bytes(0x40))
            data = m.alloc(0x80)
            m.mu.mem_write(data, bytes(0x80))
            m.w32(ptr + 0x00, 4)                            # the marker item records carry
            m.w32(ptr + 0x14, data)                         # data pointer (chain readers)
            m.w32(ptr + 0x10, case.get("itemw", {}).get(slot, 0))   # pass B reads this word
            self.items[slot] = (ptr, kind, self._sym(ptr, f"slot{slot}"))
        self.chain = []                                    # node-walk cursor list (sims)
        for n in case.get("chain", []):
            ptr = m.alloc(0x40)
            m.mu.mem_write(ptr, bytes(0x40))
            data = m.alloc(0x80)
            m.mu.mem_write(data, bytes(0x80))
            m.w32(ptr + 0x00, n.get("marker", 4))
            m.w32(ptr + 0x14, data)
            if "byte69" in n:
                m.mu.mem_write(data + 0x69, bytes([n["byte69"] & 0xFF]))
            self.chain.append((ptr, self._sym(ptr, f"node{len(self.chain)}")))
        self.answers = {}                                  # per-hook scripted tables
        for name, table in case.get("answers", {}).items():
            self.answers[name] = dict(table)

    def _ans(self, hook, key, default=0):
        return self.answers.get(hook, {}).get(key, default)
    # ---- hooks: each records one log line and answers from the case table ----
    def _rec(self, entry):
        self.log.append(entry)

    def _s(self, ptr):
        return self.ptr2sym.get(ptr, ptr)

    def register(self):
        m = self.m

        def slot_get(e):                      # FUN_0063bde0(inventory, slot), nstack 2
            item = self.items.get(e.arg(1))
            self._rec(("slot_get", self._s(e.arg(0)), e.arg(1)))
            return item[0] if item else 0

        def flag_test(e):                     # FUN_006280a0(item, flag, line, file), nstack 4
            key = (self._s(e.arg(0)), e.arg(1), e.arg(2))
            val = self._ans("flag_test", key)
            self._rec(("flag_test",) + key)
            return val

        def eligible(e):                      # FUN_00625820(item, out), nstack 2
            val = self._ans("eligible", (self._s(e.arg(0)),))
            self._rec(("eligible", self._s(e.arg(0))))
            return val

        def can_wear(e):                      # fastcall FUN_004c10e0(ECX unit, EDX item)
            self._rec(("can_wear", self._s(e.mu.reg_read(UC_X86_REG_EDX))))
            return self._ans("can_wear", ("unit", self._s(e.mu.reg_read(UC_X86_REG_EDX))))

        def first_node(e):                    # FUN_0063b2c0(record), nstack 1
            self._rec(("first_node", self._s(e.arg(0))))
            return self.chain[0][0] if self.chain else 0

        def next_node(e):                     # FUN_0063dfa0(cursor), nstack 1: the walk's successor
            cursor = e.arg(0)
            order = [ptr for ptr, _ in self.chain]
            idx = order.index(cursor) if cursor in order else len(order) - 1
            nxt = order[idx + 1] if idx + 1 < len(order) else 0
            self._rec(("next_node", self._s(cursor)))
            return nxt

        def node_item(e):                     # FUN_0063dfd0(node), nstack 1: marker gate
            node = e.arg(0)
            marker = int.from_bytes(e.mu.mem_read(node, 4), "little")
            ok = marker == 4
            self._rec(("node_item", self._s(node), ok))
            return node if ok else 0

        def payload_byte(e):                  # FUN_0063e020(p), nstack 1: data+0x69 byte
            p = e.arg(0)
            head = int.from_bytes(e.mu.mem_read(p, 4), "little")
            data = int.from_bytes(e.mu.mem_read(p + 0x14, 4), "little") & 0xFFFFFFFF
            if head != 4 or data in (0, 0xFFFFFFA4):   # 0 and -0x5c stop values
                self._rec(("payload", self._s(p), 0))
                return 0
            val = e.mu.mem_read(data + 0x69, 1)[0]
            val = val - 256 if val > 127 else val
            self._rec(("payload", self._s(p), val))
            return val

        def gear_active(e):                   # FUN_0062ff70(item-ish, unit), nstack 2
            self._rec(("gear_active", self._s(e.arg(0))))
            return self._ans("gear_active", (self._s(e.arg(0)),))

        def flag_set(e):                      # FUN_006280d0(item, flag, mode), nstack 3
            self._rec(("flag_set", self._s(e.arg(0)), e.arg(1), e.arg(2)))
            return 0

        def update(e):                        # FUN_004c0d20: EDI the record, one dword
            self._rec(("update", self._s(e.mu.reg_read(UC_X86_REG_EDI)), e.arg(0)))
            return 0

        def layer_byte(e):                    # FUN_00623d60(unit, item), nstack 2 -> AL
            val = self._ans("layer_byte", (self._s(e.arg(1)),))
            self._rec(("layer_byte", self._s(e.arg(1))))
            return val & 0xFF

        def detach_layer(e):                  # FUN_004c1290: ESI owner, EDI item, one word
            from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_EDI
            self._rec(("detach_layer", self._s(e.mu.reg_read(UC_X86_REG_ESI)),
                       self._s(e.mu.reg_read(UC_X86_REG_EDI)), e.arg(0)))
            return 0

        def data44(e):                        # FUN_00627d40(item), nstack 1
            val = self._ans("data44", (self._s(e.arg(0)),))
            self._rec(("data44", self._s(e.arg(0)), val & 0xFF))
            return val

        def leaves_wield(e):                  # FUN_0063d2b0(inventory-ish, item), nstack 2
            self._rec(("leaves", self._s(e.arg(0)), self._s(e.arg(1))))
            return 0

        def layer_flags(e):                   # fastcall FUN_0046f280(ECX unit, EDX byte)
            self._rec(("layer_flags", self._s(e.mu.reg_read(UC_X86_REG_ECX)), e.mu.reg_read(UC_X86_REG_EDX) & 0xFF))
            return 0

        def wield_enters(e):                  # FUN_0063d1d0(inventory-ish, item), nstack 2
            self._rec(("wield_enters", self._s(e.arg(0)), self._s(e.arg(1))))
            return 0

        def quality(e):                       # FUN_00627e70(item), nstack 1
            val = self._ans("quality", (self._s(e.arg(0)),))
            self._rec(("quality", self._s(e.arg(0)), val))
            return val

        def bef0(e):                          # FUN_0063bef0(inventory), nstack 1
            self._rec(("bef0", self._s(e.arg(0))))
            return 0

        def detach_stats(e):                  # FUN_006277f0(owner, item), nstack 2
            self._rec(("detach_stats", self._s(e.arg(0)), self._s(e.arg(1))))
            return 0

        def stats_fill(e):                    # FUN_004c1160: EAX unit, ESI out record
            from unicorn.x86_const import UC_X86_REG_ESI
            words = (list(self._ans("stats", "unit")) + [0] * STAT_WORDS)[:STAT_WORDS]
            packed = b"".join((w & 0xFFFFFFFF).to_bytes(4, "little") for w in words[:STAT_WORDS])
            out = e.mu.reg_read(UC_X86_REG_ESI)
            e.mu.mem_write(out, packed)
            self.stat_rec = list(words[:STAT_WORDS])
            self._rec(("stats_fill", tuple(w & 0xFFFFFFFF for w in words)))
            return 0

        def skill_sync(e):                    # FUN_004c1200: ESI unit, EDI record
            rec = [int.from_bytes(e.mu.mem_read(e.mu.reg_read(UC_X86_REG_EDI) + 4 * k, 4), "little")
                   for k in range(STAT_WORDS)]
            self._rec(("skill_sync", tuple(rec)))
            return 0

        def look_own(e):                      # FUN_0046f950(ECX unit)
            self._rec(("look_own", self._s(e.mu.reg_read(UC_X86_REG_ECX))))
            return 0

        def mode_load(e):                     # FUN_00470610(ECX unit, EDX 0)
            self._rec(("mode_load", self._s(e.mu.reg_read(UC_X86_REG_ECX)), e.mu.reg_read(UC_X86_REG_EDX)))
            return 0

        def msg_other(e):                     # FUN_004aff60(ECX 7, EDX unit, one word)
            self._rec(("msg_other", self._s(e.mu.reg_read(UC_X86_REG_EDX)), e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
            return 0

        m.hook(0x63BDE0, slot_get, 2)
        m.hook(0x6280A0, flag_test, 4)
        m.hook(0x625820, eligible, 2)
        m.hook(0x4C10E0, can_wear, 0)
        m.hook(0x63B2C0, first_node, 1)
        m.hook(0x63DFA0, next_node, 1)
        m.hook(0x63DFD0, node_item, 1)
        m.hook(0x63E020, payload_byte, 1)
        m.hook(0x62FF70, gear_active, 2)
        m.hook(0x6280D0, flag_set, 3)
        m.hook(0x4C0D20, update, 1)
        m.hook(0x623D60, layer_byte, 2)
        m.hook(0x4C1290, detach_layer, 1)
        m.hook(0x627D40, data44, 1)
        m.hook(0x63D2B0, leaves_wield, 2)
        m.hook(0x46F280, layer_flags, 0)
        m.hook(0x63D1D0, wield_enters, 2)
        m.hook(0x627E70, quality, 1)
        m.hook(0x63BEF0, bef0, 1)
        m.hook(0x6277F0, detach_stats, 2)
        m.hook(0x4C1160, stats_fill, 0)
        m.hook(0x4C1200, skill_sync, 0)
        m.hook(0x46F950, look_own, 0)
        m.hook(0x470610, mode_load, 0)
        m.hook(0x4AFF60, msg_other, 1)

    def run(self, case):
        self.build(case)
        self.m.call(FUNC, regs={"ebx": self.unit}, limit=CALL_LIMIT)
        return {"log": list(self.log)}


# ---- the model ----------------------------------------------------------------

def _mask(x):
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


def model_case(case, mutation=None):
    """The call log FUN_004c1350 should produce on this case, transcribed from
    0x4c1350..0x4c16b5. Every decoy under `mutation` is documented at its site."""
    def A(hook, key, d=0):
        return case.get("answers", {}).get(hook, {}).get(key, d)

    def node_desc(i):
        nodes = case.get("chain", [])
        return nodes[i] if i < len(nodes) else None

    def payload_sym(node, nd):                 # the byte FUN_0063e020 would answer
        head = 4 if nd.get("marker", 4) == 4 else 0
        if head != 4 or "byte69" not in nd:
            return 0
        v = nd["byte69"] & 0xFF
        return v - 256 if v > 127 else v

    log = []
    type_ = case["type"]
    slots = case["slots"]
    itemw = case.get("itemw", {})

    def slot(i):                               # ("slotN") for the item in body slot i
        return f"slot{i}" if i in slots else None

    def itemw_of(i):
        return itemw.get(i, 0)

    # entry guard: a null unit type passes; any other type needs bit 9 of +0xc4
    if type_ != 0 and not case.get("guard"):
        return []
    if not case["inv"]:
        return []                              # [unit+0x60] null exits before any pass

    # ---- the node walk (only with an inventory record) -----------------------
    log.append(("stats_fill", tuple(w & 0xFFFFFFFF for w in (list(A("stats", "unit")) + [0] * STAT_WORDS)[:STAT_WORDS])))
    log.append(("first_node", "invrec"))
    cursor = 0 if case.get("chain") else None
    while cursor is not None:
        nd = node_desc(cursor)
        marker_ok = nd.get("marker", 4) == 4
        log.append(("node_item", f"node{cursor}", marker_ok))
        if marker_ok:
            pay = payload_sym(cursor, nd)
            log.append(("payload", f"node{cursor}", pay))
            gate = pay != 1 if mutation == "chain_payload_swapped" else pay == 1
            if gate:
                g = A("gear_active", (f"node{cursor}",))
                log.append(("gear_active", f"node{cursor}"))
                if g:
                    el = A("eligible", (f"node{cursor}",))
                    log.append(("eligible", f"node{cursor}"))
                    keep = el == 0 if mutation != "chain_eligible_polarity" else el != 0
                    if keep:
                        cw = A("can_wear", ("unit", f"node{cursor}"))
                        log.append(("can_wear", f"node{cursor}"))
                        if cw != 0:
                            log.append(("flag_set", f"node{cursor}", 0x4000, 0))
                            log.append(("update", "unit", 0))
        nxt = cursor + 1 if cursor + 1 < len(case.get("chain", [])) else None
        log.append(("next_node", f"node{cursor}"))
        cursor = nxt

    # ---- pass A: requirement check over the body slots -----------------------
    processed = False                          # [EBP-0xc]
    for i in range(ROWS):
        if mutation == "slot_range_short" and i >= ROWS - 1:
            break
        sym_ = slot(i)
        log.append(("slot_get", "invrec", i))
        if sym_ is None:
            continue
        f1 = A("flag_test", (sym_, 0x100, 0x203))
        line1 = 0x204 if mutation == "flag_line_off" else 0x203
        log.append(("flag_test", sym_, 0x100, line1))
        if f1 != 0:
            el = A("eligible", (sym_,))
            log.append(("eligible", sym_))
            if el == 0:
                continue                       # a set flag with a zero word skips the slot
        f2 = A("flag_test", (sym_, 0x4000, 0x208))
        log.append(("flag_test", sym_, 0x4000, 0x208))
        if f2 != 0:
            el2 = A("eligible", (sym_,))
            log.append(("eligible", sym_))
            if el2 == 0:
                continue
        cw = A("can_wear", ("unit", sym_))
        log.append(("can_wear", sym_))
        red = cw != 0 if mutation == "pass_a_canwear_polarity" else cw == 0
        if not red:
            continue                           # a can-wear answer skips the slot
        log.append(("flag_set", sym_, 0x4000, 1))
        lb = A("layer_byte", (sym_,)) & 0xFF
        log.append(("layer_byte", sym_))
        log.append(("detach_layer", "unit", sym_, lb))
        processed = True

    # ---- pass B: the flag-clearing walk with a retry loop ---------------------
    tries = RETRY_INIT
    while True:
        retry_flag = False                     # [EBP-0x10], zeroed at each pass head
        for i in range(ROWS):
            if mutation == "slot_range_short" and i >= ROWS - 1:
                break
            sym_ = slot(i)
            log.append(("slot_get", "invrec", i))
            if sym_ is None:
                continue
            f = A("flag_test", (sym_, 0x100, 0x226))
            log.append(("flag_test", sym_, 0x100, 0x226))
            if f != 0:
                continue                       # a set flag skips the slot
            f = A("flag_test", (sym_, 0x4000, 0x22a))
            log.append(("flag_test", sym_, 0x4000, 0x22a))
            if f != 0:
                pass                           # set continues straight to the requirement
            else:
                el = A("eligible", (sym_,))
                log.append(("eligible", sym_))
                if el != 0:
                    continue                   # a nonzero word skips the slot
            cw = A("can_wear", ("unit", sym_))
            log.append(("can_wear", sym_))
            if cw == 0:
                continue                       # zero skips in this pass (opposite of A)
            processed = True                   # [EBP-0xc]: the loop tail stores 1 for every
                                                # slot that gets here, skipped ones included
            log.append(("flag_set", sym_, 0x4000, 0))
            lb = A("layer_byte", (sym_,)) & 0xFF
            log.append(("layer_byte", sym_))
            retry_flag = True                  # [EBP-0x10]: any completing slot raises it
            d44 = A("data44", (sym_,)) & 0xFF
            log.append(("data44", sym_, d44))
            if d44 in (0xb, 0xc):
                continue                       # skips to the loop tail (which sets retry_flag)
            log.append(("leaves", "invrec", sym_))
            log.append(("layer_flags", "unit", lb))
            if itemw_of(i) == 1:
                el = A("eligible", (sym_,))
                log.append(("eligible", sym_))
                if el == 0:
                    log.append(("update", "unit", 1))   # the zero word runs the update...
                                                 # a nonzero one skips it but still lands on
            log.append(("wield_enters", "invrec", sym_))  # wield_enters at 0x4c15a5
            retry_flag = True                  # the tail store at 0x4c15b4 runs too
        if mutation != "pass_b_no_retry" and retry_flag and tries != 0:
            tries -= 1
            continue
        break

    # ---- pass C: the quality-5 pass -------------------------------------------
    for i in range(ROWS):
        if mutation == "slot_range_short" and i >= ROWS - 1:
            break
        sym_ = slot(i)
        log.append(("slot_get", "invrec", i))
        if sym_ is None:
            continue
        q = A("quality", (sym_,))
        log.append(("quality", sym_, q))
        if mutation != "quality_gate_off" and q != 5:
            continue
        f = A("flag_test", (sym_, 0x100, 0x247))
        log.append(("flag_test", sym_, 0x100, 0x247))
        if f != 0:
            continue
        f = A("flag_test", (sym_, 0x4000, 0x248))
        log.append(("flag_test", sym_, 0x4000, 0x248))
        if f != 0:
            continue
        # [unit] against the last test answer: equal runs FUN_0063bef0 on the inventory
        hit = (type_ == f) if mutation != "tail_type_check_inverted" else (type_ != f)
        if hit:
            log.append(("bef0", "invrec"))
        log.append(("flag_test", sym_, 0x100, 0x96))
        log.append(("detach_stats", "unit", sym_))
        log.append(("update", "unit", 0))

    # ---- tail -----------------------------------------------------------------
    log.append(("skill_sync", tuple(w & 0xFFFFFFFF for w in (list(A("stats", "unit")) + [0] * STAT_WORDS)[:STAT_WORDS])))
    if processed:
        if type_ == 0 if mutation != "tail_type_check_inverted" else type_ != 0:
            log.append(("look_own", "unit"))
            log.append(("mode_load", "unit", 0))
        else:
            log.append(("msg_other", "unit", 7, 0))
    return log


# ---- cases --------------------------------------------------------------------

def fixed_cases():
    """Six hand-built cases; each mutant below is caught by at least one of them,
    so --count 1 still exercises the whole mutation set."""
    stats = [6, 8, -10, 0x11, 0x22, 3, 4]
    # c0: own player; a three-node walk covering the red path (node0), the payload
    # gate (node1) and the eligibility polarity (node2); slot gates and slot 10 too.
    # Seven mutants in MUTATIONS fire from this case, and pass_b_no_retry from c2,
    # so the fixed set alone carries the whole mutation check.
    c0 = {
        "type": 0, "guard": False, "inv": True,
        "slots": {0: "worn", 1: "bag", 10: "belt"},
        "itemw": {0: 2},
        "chain": [{"marker": 4, "byte69": 1}, {"marker": 4, "byte69": 2},
                  {"marker": 4, "byte69": 1}],
        "answers": {
            "stats": {"unit": stats},
            "can_wear": {("unit", "node0"): 1, ("unit", "slot0"): 0, ("unit", "slot1"): 1},
            "gear_active": {("node0",): 1, ("node2",): 1},
            "eligible": {("node0",): 0, ("node2",): 7, ("slot0",): 0, ("slot1",): 5},
        },
    }
    # c1: guard states and the missing-inventory exit
    c1 = {"type": 3, "guard": False, "inv": False, "slots": {}, "answers": {}}
    # c2: pass B completes a slot (the retry loop then runs it out) plus slot 10
    c2 = {
        "type": 0, "guard": False, "inv": True,
        "slots": {0: "worn", 10: "belt"},
        "itemw": {0: 7},
        "answers": {
            "stats": {"unit": stats},
            "can_wear": {("unit", "slot0"): 1, ("unit", "slot10"): 0},
            "layer_byte": {("slot0",): 9},
            "data44": {("slot0",): 3, ("slot10",): 1},
        },
    }
    # c3: the quality-5 path with a matching type word (bef0 fires)
    c3 = {
        "type": 0, "guard": False, "inv": True,
        "slots": {4: "ring"},
        "itemw": {4: 1},
        "answers": {
            "stats": {"unit": stats},
            "quality": {("slot4",): 5},
            "eligible": {("slot4",): 0},
            "can_wear": {("unit", "slot4"): 1},
            "layer_byte": {("slot4",): 2},
        },
    }
    # c4: another unit type (guard on), a quality mismatch, processed via pass A red
    c4 = {
        "type": 7, "guard": True, "inv": True,
        "slots": {2: "neck", 5: "charm"},
        "itemw": {},
        "answers": {
            "stats": {"unit": stats},
            "can_wear": {("unit", "slot2"): 0},
            "layer_byte": {("slot2",): 4},
            "quality": {("slot5",): 3},
        },
    }
    # c5: chain polarity — gear active with a NONZERO eligibility word
    c5 = {
        "type": 0, "guard": False, "inv": True,
        "slots": {},
        "chain": [{"marker": 4, "byte69": 1}],
        "answers": {
            "stats": {"unit": stats},
            "gear_active": {("node0",): 1},
            "eligible": {("node0",): 7},
            "can_wear": {("unit", "node0"): 1},
        },
    }
    return [c0, c1, c2, c3, c4, c5]


MUTATIONS = (
    "pass_b_no_retry", "chain_eligible_polarity", "slot_range_short",
    "quality_gate_off", "pass_a_canwear_polarity", "flag_line_off",
    "tail_type_check_inverted", "chain_payload_swapped",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first log
    difference between the run and the model, else None."""
    import random
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model_case(case, mutation)
        if got["log"] != want:
            first = next((k for k, (a, b) in enumerate(zip(got["log"], want, strict=False))
                          if a != b), min(len(got["log"]), len(want)))
            g = got["log"][first:first + 1]
            w = want[first:first + 1]
            return (f"case {number} FUN_{FUNC:08x}: log[{first}] got={g} want={w}"
                    if first < min(len(got["log"]), len(want)) else
                    f"case {number} FUN_{FUNC:08x}: log length got={len(got['log'])} want={len(want)}")
    return None


def random_case(rng):
    """One random case; presence and answers stay inside the modelled space."""
    case = {"type": rng.choice((0, 1, 3, 7)), "guard": rng.randrange(2) == 1,
            "inv": rng.randrange(4) != 0, "slots": {}, "itemw": {}}
    for slot in range(ROWS):
        if rng.randrange(3) == 0:
            case["slots"][slot] = f"s{slot}"
            if rng.randrange(2) == 0:
                case["itemw"][slot] = rng.choice((0, 1, 2, 0xb, 0xc))
    case["chain"] = []
    for _ in range(rng.randrange(3)):
        node = {"marker": rng.choice((4, 4, 5))}
        if rng.randrange(2) == 0:
            node["byte69"] = rng.choice((1, 1, 2, -1))
        case["chain"].append(node)
    answers = case.setdefault("answers", {})
    for hook in ("flag_test", "eligible", "can_wear", "gear_active", "layer_byte",
                 "data44", "quality"):
        table = {}
        for key_sym in [f"slot{i}" for i in case["slots"]] + \
                       [f"node{k}" for k in range(len(case["chain"]))] + ["unit"]:
            if hook == "flag_test":
                for flag, line in ((0x100, 0x203), (0x4000, 0x208), (0x100, 0x226),
                                   (0x4000, 0x22a), (0x100, 0x247), (0x4000, 0x248),
                                   (0x100, 0x96)):
                    table[(key_sym, flag, line)] = rng.choice((0, 0, 1, 2))
            elif hook == "can_wear":
                table[("unit", key_sym if key_sym != "unit" else key_sym)] = rng.choice((0, 0, 1))
            elif hook == "gear_active":
                table[(key_sym,)] = rng.choice((0, 1))
            else:
                table[(key_sym,)] = rng.randrange(8) if hook != "quality" else rng.choice((3, 5, 5))
        answers[hook] = table
    answers.setdefault("stats", {})["unit"] = [rng.randrange(-50, 50) for _ in range(STAT_WORDS)]
    return case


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
    rig.register()
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
