# SPDX-License-Identifier: GPL-3.0-or-later
r"""d2win_msg_handler_add against game.exe (FUN_00506c40).

    cd tools/emu && .venv/bin/python d2win_msg_handler_add.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00506c40

FUN_00506c40 (152 bytes, `0x506c40..0x506cd8`, fastcall ECX the owner, EDX a
kind 0..3, the code at `[EBP+8]` and the handler at `[EBP+0xc]` on the stack,
each case block ending `RET 8`) registers one message handler: it dispatches
the (owner, code, handler) triple through one of four tagged helpers by kind —
0 to `0x420c50` (tag 0x534d5347), 1 to `0x420bf0` (0x534d5348), 2 to
`0x420c30` (0x534d534a), 3 to `0x420c10` (0x534d5349); the jump table at
0x506cd8 was read with DumpBytes on 2026-12-27, and the tags match the
event_handler_register.md reading. A null owner takes an assert block first:
line constant 0x13, the continuation address via `d2d_assert_caller_address`
(0x408090, which returns it), the empty string at 0x6cc837 and `0x408a60`,
then `0x681e09(-1)`. Kind 0 with code 0x111, 0x101 or 0x100 takes the same
block with line constants 0x17, 0x18 and 0x19 (the checks run in that order;
net-join.md reads them as window messages). Kinds above 3 fall out with EAX
unchanged. `d2win_msg_handlers_add` (`FUN_00506da0`) is the table-shaped
caller of this function.

## Oracle

The four helpers and the two fatal-path callees are hooks: each helper records
(which one fired, owner, code, handler) and answers a random value the case
blocks pass through as EAX; `0x408a60` records its three words; `0x681e09`
records -1 and redirects execution to the harness's return sentinel so the
no-return tail is observable. The model computes the dispatch or the assert
block from the planted inputs before the call runs, including EAX per path —
helper answer for kinds 0..3, incoming value for kind > 3. Fixed cases cover
each kind's helper, the three kind-0 special codes with their distinct line
constants, a null owner with kind 0 and with kind 2 (the block runs before the
switch) and an out-of-range kind; random ones re-roll those choices. Twelve
planted defects (`null_block_after_switch`, `null_line_is_17`,
`special_lines_rotated`, `special_code_100_dropped`,
`special_block_null_line`, `marker_zeroed`, `helper_table_rotated`,
`kind0_helper_is_command`, `owner_not_passed`, `code_handler_swapped`,
`eax_from_incoming` and `exit_code_zero`) diverge on a fixed case, so each is
caught at the default count and at `--count 1`. The harness also checks
EBX/ESI/EDI return as sentinels and ESP ends balanced on the returning paths.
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
FUNC = 0x506C40            # d2win_msg_handler_add: fastcall owner/kind + code/handler on the stack, ret 8
HELPERS = {                # kind -> the tagged helper it dispatches through (table at 0x506cd8)
    0: 0x420C50,           # tag 0x534d5347 — any message
    1: 0x420BF0,           # tag 0x534d5348 — command id
    2: 0x420C30,           # tag 0x534d534a — key up
    3: 0x420C10,           # tag 0x534d5349 — key down
}
REG = 0x408A60             # the assert reporter ("Unrecoverable internal error %08x" at 0x6cd298)
FATAL = 0x681E09           # forwards to 0x681d27; annotated no-return, redirected here so it is observable
STR_EMPTY = 0x6CC837       # the empty string the assert block passes (same constant event_handler_register.md reads)
MARKER = 0x506C4E          # what d2d_assert_caller_address returns: the instruction after its CALL, shared by all four entries
LINE_NULL = 0x13           # line constant for a null owner
SPECIAL_LINES = (          # kind-0 codes that take the assert block instead, with their line constants
    (0x111, 0x17),
    (0x101, 0x18),
    (0x100, 0x19),
)
SPECIAL_CODES = tuple(code for code, _ in SPECIAL_LINES)
D_EBX = 0xB3E8C0DE         # what the caller's registers hold; only EAX changes through the calls
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0
D_EAX_IN = 0xA5B7C9D3      # the incoming EAX an out-of-range kind must keep
CALL_LIMIT = 300


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00506c40 on game.exe with the four helpers and the two fatal callees hooked."""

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

        m.hook(addr, hook, 3)            # ret 0xc: owner, code and handler were pushed in that order

    def plan(self, case, rng):
        """Plant this case's inputs; nothing is written to memory — the function reads only registers."""
        kind = case["kind"]
        self.answer = rng.randrange(0x1000, 0x7FFFFFFF)   # never 0 or 1, so EAX leaks are visible
        owner = 0 if not case["owner"] else rng.randrange(0x20000000, 0x7F000000) | 1
        code = case["special"]
        if code is None:
            code = rng.randrange(0x100, 0x5FFF)
            while code in SPECIAL_CODES:
                code += 1
        handler = owner ^ rng.randrange(0x100000)       # distinct from the owner by construction
        case.update({"_kind": kind, "_owner": owner, "_code": code, "_handler": handler,
                     "_answer": self.answer})


def model(case, mutation=None):
    """What the real function must do on this case's planted inputs (or on a mutant's wrong logic)."""
    kind = case["_kind"]
    owner_real = case["_owner"]
    code, handler = case["_code"], case["_handler"]
    if mutation == "code_handler_swapped":
        code, handler = handler, code

    def dispatch():
        addr = HELPERS[kind]
        if mutation == "helper_table_rotated":
            addr = HELPERS[(kind + 1) % 4]
        if kind == 0 and mutation == "kind0_helper_is_command":
            addr = HELPERS[1]
        passed_owner = 0 if mutation == "owner_not_passed" else owner_real
        return {"events": [("dispatch", addr, passed_owner, code, handler)],
                "eax": _u32(D_EAX_IN) if mutation == "eax_from_incoming" else case["_answer"]}

    def assert_block(line):
        marker = 0 if mutation == "marker_zeroed" else MARKER
        code_word = 0 if mutation == "exit_code_zero" else _u32(-1)
        return {"events": [("reg", STR_EMPTY, marker, line), ("fatal", code_word)], "exit": True}

    # the entry assert block runs on a null owner unless the mutant lets it through
    if not owner_real and mutation != "null_block_after_switch":
        return assert_block(0x17 if mutation == "null_line_is_17" else LINE_NULL)

    if kind == 0 and code in SPECIAL_CODES:
        dropped = (mutation == "special_code_100_dropped" and code == 0x100)
        if not dropped:
            line = dict(SPECIAL_LINES)[code]
            if mutation == "special_lines_rotated":
                line = dict(SPECIAL_LINES)[SPECIAL_CODES[(SPECIAL_CODES.index(code) + 1) % 3]]
            elif mutation == "special_block_null_line":
                line = LINE_NULL
            return assert_block(line)

    if kind > 3:
        return {"events": [], "eax": _u32(D_EAX_IN)}

    return dispatch()


def fixed_cases():
    cases = [
        dict(name="kind1_command", owner=1, special=None, kind=1),
        dict(name="kind2_keyup", owner=1, special=None, kind=2),
        dict(name="kind3_keydown", owner=1, special=None, kind=3),
        dict(name="kind0_any_press", owner=1, special=None, kind=0),
        dict(name="kind0_code_111_asserts", owner=1, special=0x111, kind=0),
        dict(name="kind0_code_101_asserts", owner=1, special=0x101, kind=0),
        dict(name="kind0_code_100_asserts", owner=1, special=0x100, kind=0),
        dict(name="null_owner_asserts", owner=0, special=None, kind=0),
        dict(name="null_owner_kind2_asserts", owner=0, special=None, kind=2),
        dict(name="kind_out_of_range", owner=1, special=None, kind=7),
    ]
    for case in cases:
        case["id"] = "fixed"
    return cases


def random_case(rng):
    return {
        "id": "random",
        "owner": rng.random() > 0.25,
        "special": rng.choice(SPECIAL_CODES + (None, None, None)),
        "kind": rng.choice((0, 1, 2, 3, 4, 9, 0xFF)),
    }


MUTATIONS = [
    "null_block_after_switch",     # a null owner skips the assert block and reaches the switch
    "null_line_is_17",             # the null-owner block passes the first kind-0 line instead of its own
    "special_lines_rotated",       # the three kind-0 lines cycle to their neighbours
    "special_code_100_dropped",    # kind 0 with code 0x100 registers instead of asserting
    "special_block_null_line",     # a kind-0 special code asserts with the null-owner line
    "marker_zeroed",               # the assert block reports 0 instead of the continuation address
    "helper_table_rotated",        # every kind dispatches through its neighbour's helper
    "kind0_helper_is_command",     # kind 0 registers through the command tag's helper
    "owner_not_passed",            # the helper sees a null owner instead of the window
    "code_handler_swapped",        # the pushed code and handler exchange places
    "eax_from_incoming",           # the dispatch paths keep the incoming EAX instead of the helper's
    "exit_code_zero",              # the assert block exits with 0 instead of -1
]

FIXED = fixed_cases()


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


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    m.call(FUNC, case["_code"], case["_handler"], ecx=case["_owner"], edx=case["_kind"],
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