#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00507850: Free all linked list nodes of a D2WinAccountList (kind == 0xc).

    cd tools/emu && .venv/bin/python account_list_clear_entries.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00507850
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00507850
STR_FILE = 0x006DD070
STR_EMPTY = 0x006CC837
FN_ASSERT_FMT = 0x00408090
FN_ASSERT_LOG = 0x00408A60
FN_EXIT = 0x00681E09
FN_FREE = 0x0040B3C0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_widget_kind",
    "wrong_assert_line",
    "wrong_head_offset",
    "skip_next_pointer",
    "wrong_free_line_arg",
    "wrong_free_file_arg",
)


class AssertAbort(Exception):
    pass


def fixed_cases():
    return [
        (0x0B, 0),
        (0x0C, 0),
        (0x0C, 1),
        (0x0C, 4),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.choice((0x01, 0x0B, 0x0C, 0x0C, 0x0C, 0x0D)), rng.randint(0, 6))
        for _ in range(count)
    ]


def model(kind, n_nodes, nodes, defect=None):
    want_kind = 0x0B if defect == "wrong_widget_kind" else 0x0C
    if kind != want_kind:
        line = 0x5E if defect == "wrong_assert_line" else 0x5D
        return ("assert", line)
    if defect == "wrong_head_offset":
        return ("ok", ())
    cnt = min(1, n_nodes) if defect == "skip_next_pointer" else n_nodes
    f_arg = (STR_FILE + 4) if defect == "wrong_free_file_arg" else STR_FILE
    l_arg = 0x64 if defect == "wrong_free_line_arg" else 0x63
    freed = tuple((nodes[i], f_arg, l_arg, 0) for i in range(cnt))
    return ("ok", freed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x507850)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    widget = machine.alloc(0x80)
    nodes = [machine.alloc(0x40) for _ in range(8)]
    state = {"line": None, "freed": []}

    def on_assert_fmt(e):
        state["line"] = e.arg(0)
        return STR_EMPTY

    def on_assert_log(e):
        return 0

    def on_exit(e):
        raise AssertAbort()

    def on_free(e):
        node = e.mu.reg_read(UC_X86_REG_ECX)
        file_p = e.mu.reg_read(UC_X86_REG_EDX)
        state["freed"].append((node, file_p, e.arg(0), e.arg(1)))
        # Clobber node+0x34 to prove next pointer was loaded before free
        e.w32(node + 0x34, 0xDEADBEEF)
        return 0

    machine.hook(FN_ASSERT_FMT, on_assert_fmt, 0)
    machine.hook(FN_ASSERT_LOG, on_assert_log, 0)
    machine.hook(FN_EXIT, on_exit, 0)
    machine.hook(FN_FREE, on_free, 2)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for kind, n_nodes in cases:
        state["line"] = None
        state["freed"] = []
        machine.w32(widget, kind)
        machine.w32(widget + 0x40, nodes[0] if n_nodes > 0 else 0)
        for i in range(n_nodes):
            machine.w32(nodes[i] + 0x34, nodes[i + 1] if i + 1 < n_nodes else 0)
        try:
            machine.call(FUNC, ecx=widget, limit=CALL_LIMIT)
            act = ("ok", tuple(state["freed"]))
        except AssertAbort:
            act = ("assert", state["line"])
        actuals.append(act)
        exp = model(kind, n_nodes, nodes)
        assert act == exp, f"mismatch {(kind, n_nodes)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, nodes, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
