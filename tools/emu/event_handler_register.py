# SPDX-License-Identifier: GPL-3.0-or-later
r"""event_handler_register against game.exe (FUN_00451c70).

    cd tools/emu && .venv/bin/python event_handler_register.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00451c70

FUN_00451c70 (136 bytes, `0x451c70..0x451cf8`, fastcall ECX the window handle,
EDX a kind 0..3, param_3 a code and param_4 the handler on the stack, each case
ending in `RET 8`) registers an event handler: it dispatches the (handle, code,
handler) triple through one of four tagged helpers by kind — 0 to `0x420c50`
(tag 0x534d5347), 1 to `0x420bf0` (0x534d5348), 2 to `0x420c30` (0x534d534a),
3 to `0x420c10` (0x534d5349) — the tags matching the any-message/command/key-up/
key-down classification net-join.md reads for `FUN_00420b00`. A null handle, or
kind 0 with code 0x111, takes an assert block instead: a line constant (0x110 /
0x114, the source-line convention handler-tables-install.md reads at 0x153), the
caller's continuation address via `d2d_assert_caller_address` (0x408090, which
returns its own return address), the empty string at 0x6cc837 and `0x408a60`,
then `0x681e09(-1)` -> `0x681d27`, annotated no-return; it never comes back to
the switch. Kinds above 3 fall out with EAX unchanged.

## Oracle

The four helpers and the two fatal-path callees are hooks: each helper records
(which one fired, handle, code, handler) and answers a random value the case
blocks pass through as EAX; `0x408a60` records its three words; `0x681e09`
records -1 and redirects execution to the harness's return sentinel so the
no-return tail is observable. The model computes the dispatch or the assert
block from the planted inputs before the call runs, including EAX per path —
helper answer for kinds 0..3, incoming value for kind > 3. Fixed cases cover
each kind's helper, the two assert-block entries (line constants and marker), a
null handle with kind 3 (the block runs before the switch) and an out-of-range
kind; random ones re-roll those choices. Twelve planted defects
(`null_block_after_switch`, `null_line_is_114`, `cmd_line_is_110`,
`marker_zeroed`, `marker_line_swapped`, `helper_table_rotated`,
`kind0_check_dropped`, `handle_not_passed`, `code_handler_swapped`,
`eax_from_incoming`, `fatal_falls_through` and `tag_g_one_for_kind_zero`)
diverge on a fixed case, so each is caught at the default count and at
`--count 1`. The harness also checks EBX/ESI/EDI return as sentinels and ESP
ends balanced on the returning paths.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x451C70            # event_handler_register: fastcall handle/kind + code/handler on the stack, ret 8
HELPERS = {                # kind -> the tagged helper it dispatches through (measured table at 0x451cf8)
    0: 0x420C50,           # tag 0x534d5347 — any message
    1: 0x420BF0,           # tag 0x534d5348 — command id
    2: 0x420C30,           # tag 0x534d534a — key up
    3: 0x420C10,           # tag 0x534d5349 — key down
}
REG = 0x408A60             # the assert reporter ("Unrecoverable internal error %08x" at 0x6cd298), cdecl-in
FATAL = 0x681E09           # forwards to 0x681d27; annotated no-return, redirected here so it is observable
STR_EMPTY = 0x6CC837       # the empty string the assert block passes (image read 2026-12-17)
MARKER = 0x451C81          # what d2d_assert_caller_address returns: the continuation address itself
LINE_NULL = 0x110          # line constant for a null handle
LINE_CMD = 0x114           # line constant for kind 0 with code 0x111
CMD_CODE = 0x111           # the code that diverts kind 0 into the assert block (WM_COMMAND per net-join.md)
D_EBX = 0xB3E8C0DE         # what the caller's registers hold; only EAX changes through the calls
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0
D_EAX_IN = 0xA5B7C9D3      # the incoming EAX an out-of-range kind must keep
CALL_LIMIT = 300


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00451c70 on game.exe with the four helpers and the two fatal callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answer = 0

    def install(self):
        m = self.machine
        for kind, addr in HELPERS.items():
            self._helper(m, addr, kind)

        def reg_hook(e):
            self.events.append(("reg", e.arg(0), e.arg(1), e.arg(2)))
            return 0

        m.hook(REG, reg_hook, 0)          # the three words stay for the caller's ADD ESP,0xc

        def fatal(e):
            self.events.append(("fatal", e.arg(0)))
            e.mu.mem_write(e.mu.reg_read(UC_X86_REG_ESP), struct.pack("<I", emu.RET_MAGIC))
            return 0

        m.hook(FATAL, fatal, 1)           # execution ends here instead of the no-return tail

    def _helper(self, m, addr, kind):
        def hook(e):
            self.events.append(("dispatch", addr, e.arg(0), e.arg(1), e.arg(2)))
            return self.answer

        m.hook(addr, hook, 3)            # ret 0xc: handle, code and handler were pushed in that order

    def plan(self, case, rng):
        """Plant this case's inputs; nothing is written to memory — the function reads only registers."""
        kind = case["kind"]
        self.answer = rng.randrange(0x1000, 0x7FFFFFFF)   # never 0 or 1, so EAX leaks are visible
        handle = 0 if not case["handle"] else rng.randrange(0x20000000, 0x7F000000) | 1
        code = CMD_CODE if case.get("code_is_cmd") else rng.randrange(0x100, 0x6000)
        handler = handle ^ rng.randrange(0x100000)       # distinct from the handle by construction
        case.update({"_kind": kind, "_handle": handle, "_code": code, "_handler": handler,
                     "_answer": self.answer})


def model(case, mutation=None):
    """What the real function must do on this case's planted inputs (or on a mutant's wrong logic)."""
    kind = case["_kind"]
    handle_real = case["_handle"]
    code, handler = case["_code"], case["_handler"]
    if mutation == "code_handler_swapped":
        code, handler = handler, code

    def dispatch():
        addr = HELPERS[kind]
        if mutation == "helper_table_rotated":
            addr = HELPERS[(kind + 1) % 4]
        if kind == 0 and mutation == "tag_g_one_for_kind_zero":
            addr = HELPERS[1]
        passed_handle = 0 if mutation == "handle_not_passed" else handle_real
        return {"events": [("dispatch", addr, passed_handle, code, handler)],
                "eax": _u32(D_EAX_IN) if mutation == "eax_from_incoming" else case["_answer"]}

    def assert_block(line):
        marker = 0 if mutation == "marker_zeroed" else MARKER
        if mutation == "marker_line_swapped":
            marker, line = line, marker
        out = {"events": [("reg", STR_EMPTY, marker, line), ("fatal", _u32(-1))], "exit": True}
        if mutation == "fatal_falls_through":
            out["events"] = out["events"] + [dispatch()["events"][0]]
            out["eax"] = case["_answer"]
            del out["exit"]
        return out

    # the entry assert block runs on a null handle unless the mutant lets it through
    if not handle_real and mutation != "null_block_after_switch":
        return assert_block(LINE_CMD if mutation == "null_line_is_114" else LINE_NULL)

    if kind == 0 and code == CMD_CODE and mutation != "kind0_check_dropped":
        return assert_block(LINE_NULL if mutation == "cmd_line_is_110" else LINE_CMD)

    if kind > 3:
        return {"events": [], "eax": _u32(D_EAX_IN)}

    return dispatch()


def fixed_cases():
    cases = [
        dict(name="kind1_command", handle=1, code_is_cmd=False, kind=1),
        dict(name="kind2_keyup", handle=1, code_is_cmd=False, kind=2),
        dict(name="kind3_keydown", handle=1, code_is_cmd=False, kind=3),
        dict(name="kind0_any_press", handle=1, code_is_cmd=False, kind=0),
        dict(name="kind0_code_111_asserts", handle=1, code_is_cmd=True, kind=0),
        dict(name="null_handle_asserts", handle=0, code_is_cmd=False, kind=0),
        dict(name="null_handle_kind3_asserts", handle=0, code_is_cmd=False, kind=3),
        dict(name="kind_out_of_range", handle=1, code_is_cmd=False, kind=7),
    ]
    for case in cases:
        case["id"] = "fixed"
    return cases


def random_case(rng):
    return {
        "id": "random",
        "handle": rng.random() > 0.25,
        "code_is_cmd": rng.random() < 0.2,
        "kind": rng.choice((0, 1, 2, 3, 4, 9, 0xFF)),
    }


MUTATIONS = [
    "null_block_after_switch",     # a null handle skips the assert block and reaches the switch
    "null_line_is_114",            # the null-handle block passes the kind-0 line instead of its own
    "cmd_line_is_110",             # the kind 0/0x111 block passes the null-handle line
    "marker_zeroed",               # the assert block reports 0 instead of the continuation address
    "marker_line_swapped",         # the two words after the string swap places
    "helper_table_rotated",        # every kind dispatches through its neighbour's helper
    "kind0_check_dropped",         # kind 0 with code 0x111 registers instead of asserting
    "handle_not_passed",           # the helper sees a null handle instead of the window
    "code_handler_swapped",        # the pushed code and handler exchange places
    "eax_from_incoming",           # the dispatch paths keep the incoming EAX instead of the helper's
    "fatal_falls_through",         # after the assert block the switch still runs
    "tag_g_one_for_kind_zero",     # kind 0 registers through the command tag's helper
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    frame = emu.STACK + emu.STACK_SIZE - 0x1000
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        rig.plan(case, rng)                  # plant first: the model reads only planted inputs and constants
        want = model(case, mutation)
        result = run(rig, case)
        events = result["events"]
        if len(events) != len(want["events"]):
            return (f"case {number}: {len(events)} events, expected {len(want['events'])}: "
                    f"{events!r} vs {want['events']!r}")
        for index, (got, expected) in enumerate(zip(events, want["events"], strict=True)):
            if got != expected:
                return f"case {number}: event {index}: got {got!r}, expected {expected!r}"
        for name, sentinel in (("ebx", D_EBX), ("esi", D_ESI), ("edi", D_EDI)):
            if result[name] != sentinel:
                return f"case {number}: {name.upper()} came back {result[name]:#x}, expected {sentinel:#x}"
        if not want.get("exit"):
            if result["eax"] != want["eax"]:
                return f"case {number}: EAX {result['eax']:#x}, expected {want['eax']:#x}"
            if result["esp"] != frame:
                return f"case {number}: ESP {result['esp']:#x}, expected {frame:#x}"
    return None


FIXED = fixed_cases()


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    m.call(FUNC, case["_code"], case["_handler"], ecx=case["_handle"], edx=case["_kind"],
           limit=CALL_LIMIT, regs={"eax": D_EAX_IN, "ebx": D_EBX, "esi": D_ESI, "edi": D_EDI})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": _u32(m.mu.reg_read(UC_X86_REG_EAX)),
        "ebx": _u32(m.mu.reg_read(UC_X86_REG_EBX)),
        "esi": _u32(m.mu.reg_read(UC_X86_REG_ESI)),
        "edi": _u32(m.mu.reg_read(UC_X86_REG_EDI)),
        "esp": _u32(m.mu.reg_read(UC_X86_REG_ESP)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()