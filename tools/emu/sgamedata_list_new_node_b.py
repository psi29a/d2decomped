#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00451000: allocate and tail-link an SGAMEDATA node into a TSExplicitList.

    cd tools/emu && .venv/bin/python sgamedata_list_new_node_b.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00451000..0x004510a9, 170 bytes, stdcall RET 0xc, 1 callee):
- Inputs: [EBP+8] = list ptr, [EBP+0xc] = extra_bytes, [EBP+0x10] = alloc_flags.
- Calls storm_mem_alloc FUN_00413020(extra_bytes + 0x1df4, 0x70f56c, -2,
  alloc_flags | 8) (stdcall RET 0x10).
- On non-null allocation, zeroes dwords at node+4..+0x10 and selects
  link = node + [list+0]; on null allocation, selects link = list + 4.
- If [link] != 0, unlinks link from its current Storm TSLink ring; then inserts
  link before sentinel (list+4) at the list tail, updating [sentinel+4] = node,
  and returns node.

# gaps-runs: 00451000
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00451000
CALLEE = 0x00413020
TAG_STR = 0x0070F56C
BASE_SIZE = 0x1DF4
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_base_size",
    "missing_flag_bit8",
    "skip_zero_header",
    "wrong_empty_sentinel_link",
    "wrong_tail_update",
    "wrong_nonempty_next_link",
)


class CaseFailure(Exception):
    pass


def simulate(list_ptr, node_ptr, prev_node, link_off, extra, flags, alloc_ok, claim=None):
    sentinel = list_ptr + 4
    sz = (extra + BASE_SIZE + (4 if claim == "wrong_base_size" else 0)) & 0xFFFFFFFF
    fl = flags if claim == "missing_flag_bit8" else (flags | 8)
    want_alloc = [(sz, TAG_STR, 0xFFFFFFFE, fl & 0xFFFFFFFF)]

    if not alloc_ok:
        # Empty list with null alloc: unlinks sentinel from itself and relinks to itself.
        return want_alloc, 0, sentinel, 0, None, None

    link = (node_ptr + link_off) & 0xFFFFFFFF
    hdr = [0xDEADBEEF] * 4 if claim == "skip_zero_header" else [0, 0, 0, 0]
    new_tail = (node_ptr ^ 4) if claim == "wrong_tail_update" else node_ptr

    if prev_node is None:
        # Empty list: [sentinel] becomes link, [sentinel+4] becomes node
        sent_next = sentinel if claim == "wrong_empty_sentinel_link" else link
        old_tail = (~sentinel) & 0xFFFFFFFF
        return want_alloc, node_ptr, sent_next, new_tail, (link, sentinel, old_tail), hdr

    # Non-empty list with one existing node prev_node at link_off
    prev_link = (prev_node + link_off) & 0xFFFFFFFF
    prev_next = sentinel if claim == "wrong_nonempty_next_link" else link
    return want_alloc, node_ptr, prev_link, new_tail, (link, sentinel, prev_node, prev_link, prev_next), hdr


def fixed_cases():
    return [
        (0x14, 0, 0, True, False),
        (0x14, 0x20, 4, True, True),
        (0x18, 0x100, 1, True, False),
        (0x14, 0x10, 2, False, False),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        link_off = rng.choice([0x14, 0x18, 0x20])
        extra = rng.randrange(0, 0x400)
        flags = rng.randrange(0, 0x20)
        alloc_ok = rng.random() > 0.2
        has_prev = rng.choice([False, True]) if alloc_ok else False
        cases.append((link_off, extra, flags, alloc_ok, has_prev))
    return cases


def verify(machine, state, list_ptr, prev_ptr, new_ptr, case, claim=None):
    link_off, extra, flags, alloc_ok, has_prev = case
    mu = machine.mu
    sentinel = list_ptr + 4
    list_view = machine.view("sgamedata_list", list_ptr)
    list_view.link_offset = link_off

    if has_prev:
        prev_link = prev_ptr + link_off
        list_view.first, list_view.tail = prev_link, prev_ptr
        prev_link_view = machine.view("ts_link", prev_link)
        prev_link_view.next, prev_link_view.prev = sentinel, (~sentinel) & 0xFFFFFFFF
    else:
        list_view.first, list_view.tail = sentinel if alloc_ok else 0, (~sentinel) & 0xFFFFFFFF

    # Pre-fill new_ptr header with sentinel pattern and zero its link field
    new_node = machine.view("sgamedata", new_ptr)
    for field in ("reserved_04", "reserved_08", "reserved_0c", "reserved_10"):
        setattr(new_node, field, 0xDEADBEEF)
    new_link = machine.view("ts_link", new_ptr + link_off)
    new_link.next, new_link.prev = 0, 0

    state["calls"].clear()
    state["ret"] = new_ptr if alloc_ok else 0
    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    eax = machine.call(FUNC, list_ptr, extra, flags, limit=CALL_LIMIT)

    prev_node = prev_ptr if has_prev else None
    want_alloc, want_ret, want_snext, want_stail, link_check, want_hdr = simulate(
        list_ptr, new_ptr, prev_node, link_off, extra, flags, alloc_ok, claim
    )
    diffs = []
    if state["calls"] != want_alloc:
        diffs.append(f"alloc={state['calls']} want {want_alloc}")
    if eax != want_ret:
        diffs.append(f"eax={eax:#x} want {want_ret:#x}")
    if list_view.first != want_snext:
        diffs.append(f"sent_next={list_view.first:#x} want {want_snext:#x}")
    if list_view.tail != want_stail:
        diffs.append(f"sent_tail={list_view.tail:#x} want {want_stail:#x}")
    if want_hdr is not None:
        got_hdr = [getattr(new_node, field) for field in ("reserved_04", "reserved_08", "reserved_0c", "reserved_10")]
        if got_hdr != want_hdr:
            diffs.append(f"hdr={got_hdr} want {want_hdr}")
    if link_check is not None:
        if len(link_check) == 3:
            lk, w_next, w_prev = link_check
            lk_view = machine.view("ts_link", lk)
            if (lk_view.next, lk_view.prev) != (w_next, w_prev):
                diffs.append(f"link=({lk_view.next:#x},{lk_view.prev:#x}) want ({w_next:#x},{w_prev:#x})")
        else:
            lk, w_next, w_prev, plk, wp_next = link_check
            lk_view = machine.view("ts_link", lk)
            if (lk_view.next, lk_view.prev) != (w_next, w_prev):
                diffs.append(f"link=({lk_view.next:#x},{lk_view.prev:#x}) want ({w_next:#x},{w_prev:#x})")
            plk_view = machine.view("ts_link", plk)
            if plk_view.next != wp_next:
                diffs.append(f"prev_next={plk_view.next:#x} want {wp_next:#x}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, list_ptr, prev_ptr, new_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, list_ptr, prev_ptr, new_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00451000 (sgamedata_list_new_node_b)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"calls": [], "ret": 0}

    def on_alloc(e):
        state["calls"].append((e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["ret"]

    machine.hook(CALLEE, on_alloc, 4)
    list_ptr = machine.alloc(0x20)
    prev_ptr = machine.alloc(0x40)
    new_ptr = machine.alloc(0x40)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, list_ptr, prev_ptr, new_ptr, cases)
    print(f"FUN_00451000 (sgamedata_list_new_node_b): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, list_ptr, prev_ptr, new_ptr, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
