# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify saved_item_update (FUN_004c3b30) against game.exe.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u saved_item_update.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004c3b30

FUN_004c3b30 is the S->C 0x9c action 0x0a handler, "re-parsed into the
existing item (an update)" (net-packets.md:515; items.md:786). Fastcall on a
packet block - +2 a length byte, +4 the item unit id, +8 the item bits - and
a plain RET. The disassembly is 0x4c3b30..0x4c3bf1:

- `client_unit_find(id, 4)` locates the existing unit; its null answer is
  not checked. `item_read_bitstream(unit, block + 8, length - 8, 0, 0, 0x60,
  &err)` re-reads the bits; the bytes-used answer is dropped and only `err`
  decides: a nonzero err runs `unit_remove_table_a(id, 4)` and returns its
  answer (0x4c3b7d).
- With err clear, `client_player` answers. A null player asserts line 0x7b3
  and exits -1; the found player's +0x60 inventory, when null, asserts line
  0x7b6 instead (both through the 0x408090/0x408a60/0x681e09 trio, and the
  exit does not return). The tail runs only on the nonfatal path:
  `FUN_00628110` reads
  the unit's item flags at data +0x18 (items.md:30), pushed beside a dummy 8
  so `FUN_006287a0` - the AND of two words, RET 8 (items.md:53) - tests
  flags & 8. A zero answer clears the cursor with `FUN_0063c180(inv, 0)`.
  Then `FUN_0063c1e0` reads the cursor slot twice: the first read's value
  goes unconditionally to `FUN_00468070`, which stores it as the client's
  cursor item (client-frontier.md:8, global 0x7a6abc); a nonzero second read
  goes to `FUN_004c2180`, which removes the item's stat list 0x36
  (net-packets.md:922), and its answer is EAX. A null second read returns 0.

The oracle hooks all twelve callees, pre-sets the cursor global to a sentinel
and reads it back. Observables: the event trace, the final EAX, the global,
kept EBX/ESI/EDI plus ESP. Ten mutants - `find_type_wrong`,
`bytes_off_by_one`, `version_wrong`, `remove_on_err_skipped`,
`mask_bit_wrong`, `cursor_clear_skipped`, `store_only_when_held`,
`stats_clear_skipped`, `assert_line_wrong` and `exit_code_wrong` - each
diverge on a fixed case (the self-check proves it) and are caught at the
default count and at `--count 1`. Checks game.exe only.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EDX, UC_X86_REG_ECX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C3B30                 # saved_item_update: fastcall ECX, plain RET

CLIENT_UNIT_FIND = 0x463990     # (ECX id, EDX type)
ITEM_READ = 0x62E430            # item_read_bitstream(..., &err), ret 0x1c
UNIT_REMOVE = 0x465EE0          # (ECX id, EDX type)
CLIENT_PLAYER = 0x463DD0        # no arguments
RETADDR_OF = 0x408090           # the assert trio's first helper, n/a to us
APP_ERROR = 0x408A60            # the trio's diagnostic; args are not popped
EXIT_PROCESS = 0x681E09         # the trio's exit, one stack word
FLAGS_READ = 0x628110           # the unit's item flags, RET 4
MASK_TEST = 0x6287A0            # the AND of two words, RET 8 (items.md:53)
SET_CURSOR = 0x63C180           # inv_set_cursor_item, RET 8
GET_CURSOR = 0x63C1E0           # reads the inventory's cursor slot, RET 4
CLIENT_CURSOR_SET = 0x468070    # stores its ECX item at 0x7a6abc
STAT_CLEAR = 0x4C2180           # removes the item's stat list 0x36

FIND_TYPE = 4                   # the item unit type at both find sites
ITEM_VERSION = 0x60             # the version word item_read_bitstream gets
MASK_BIT = 8                    # the dummy push the mask test ANDs with
LINE_NO_PLAYER = 0x7B3          # the null-player assert line
LINE_NO_INV = 0x7B6             # the null-inventory assert line
EXIT_CODE = 0xFFFFFFFF          # the -1 the exit takes
CURSOR_GLOBAL = 0x7A6ABC        # the client's cursor item slot
CURSOR_SENTINEL = 0xC0C0F00D    # what the global holds before a store

MASK = 0xFFFFFFFF

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

# call() with no stack arguments leaves the return word at BASE - 4; a plain
# RET ends four bytes above it.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4

CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class FatalExit(Exception):
    """The exit thunk ran; its argument is the exit code."""


def cstr_bytes(machine, addr):
    """Emu.cstr decodes latin-1; the model compares bytes."""
    return machine.cstr(addr).encode("latin-1")


def model(case, defect=None):
    """The events, the final EAX and the cursor global; a claim bends one."""
    events = []
    find_type = 5 if defect == "find_type_wrong" else FIND_TYPE
    events.append(("find", case["unit_id"], find_type))

    bytes_want = case["length"] - (7 if defect == "bytes_off_by_one" else 8)
    version = 0x5F if defect == "version_wrong" else ITEM_VERSION
    events.append(("read_bits", case["unit"], case["record"] + 8, bytes_want,
                   0, 0, version))

    if case["err"]:
        if defect != "remove_on_err_skipped":
            events.append(("remove", case["unit_id"], FIND_TYPE))
            return events, case["remove_ret"], CURSOR_SENTINEL
        return events, 0, CURSOR_SENTINEL

    events.append(("client_player",))
    inv = case["inv"] if case["player"] else None
    if not case["player"]:
        line = LINE_NO_PLAYER + (1 if defect == "assert_line_wrong" else 0)
        events.append(("assert", b"", line))
        events.append(("exit", 0 if defect == "exit_code_wrong" else EXIT_CODE))
        return events, None, CURSOR_SENTINEL
    if not case["inv"]:
        events.append(("assert", b"", LINE_NO_INV))
        events.append(("exit", 0 if defect == "exit_code_wrong" else EXIT_CODE))
        return events, None, CURSOR_SENTINEL
    inv = case["inv"]

    events.append(("flags_of", case["unit"]))
    mask_bit = 0x2 if defect == "mask_bit_wrong" else MASK_BIT
    events.append(("mask", case["flags"], mask_bit))

    # The mask test (JNZ at 0x4c3bc4) guards the remember block: only when
    # it reads zero does set_cursor run, get#1 read and store the front-end
    # cursor. The second read always happens; a nonzero result goes to the
    # stat-list clear and becomes the answer.
    queue = list(case["gets"])
    stored = CURSOR_SENTINEL
    if case["mask_result"] == 0:
        if defect != "cursor_clear_skipped":
            events.append(("set_cursor", inv, 0))
        first = queue.pop(0)
        events.append(("get_cursor", inv))
        if not (defect == "store_only_when_held" and first == 0):
            events.append(("cursor_store", first))
            stored = first

    second = queue.pop(0) if queue else 0
    events.append(("get_cursor", inv))
    if second:
        if defect != "stats_clear_skipped":
            events.append(("clear_stats", second))
            return events, case["clear_ret"], stored
        return events, 0, stored
    return events, 0, stored


def prepare(machine, case):
    """A fresh packet block per run; the player's +0x60 gets its inventory."""
    record = machine.alloc(0x140)
    machine.mu.mem_write(record + 2, bytes([case["length"]]))
    machine.w32(record + 4, case["unit_id"])
    case["record"] = record
    if case.get("player"):
        machine.w32(case["player"] + 0x60, case["inv"])


def describe(case):
    return (f"id={case['unit_id']} len={case['length']} err={case['err']} "
            f"player={bool(case['player'])} mask={case['mask_result']:#x}")


class Rig:
    """Feeds queued answers to the twelve callees and records every call."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.units = []
        self.player = 0
        self.err = 0
        self.bytes_used = 0
        self.flags = 0
        self.mask_result = 0
        self.gets = [0, 0]
        self.remove_ret = 0
        self.clear_ret = 0

        machine.hook(CLIENT_UNIT_FIND, self.find_unit, 0)
        machine.hook(ITEM_READ, self.read_bits, 7)
        machine.hook(UNIT_REMOVE, self.remove, 0)
        machine.hook(CLIENT_PLAYER, self.client_player, 0)
        machine.hook(RETADDR_OF, self.retaddr_of, 0)
        machine.hook(APP_ERROR, self.app_error, 0)
        machine.hook(EXIT_PROCESS, self.exit_process, 1)
        machine.hook(FLAGS_READ, self.flags_read, 1)
        machine.hook(MASK_TEST, self.mask_test, 2)
        machine.hook(SET_CURSOR, self.set_cursor, 2)
        machine.hook(GET_CURSOR, self.get_cursor, 1)
        machine.hook(CLIENT_CURSOR_SET, self.cursor_store, 0)
        machine.hook(STAT_CLEAR, self.clear_stats, 0)

    def reset(self, case):
        self.events = []
        self.units = [case["unit"]]
        self.player = case["player"]
        self.err = case["err"]
        self.bytes_used = case["bytes_used"]
        self.flags = case["flags"]
        self.mask_result = case["mask_result"]
        self.gets = list(case["gets"])
        self.remove_ret = case["remove_ret"]
        self.clear_ret = case["clear_ret"]

    def find_unit(self, m):
        self.events.append(("find", m.mu.reg_read(UC_X86_REG_ECX) & MASK,
                            m.mu.reg_read(UC_X86_REG_EDX) & MASK))
        return self.units.pop(0) if self.units else 0

    def read_bits(self, m):
        self.events.append(("read_bits", m.arg(0) & MASK, m.arg(1) & MASK,
                            m.arg(2) & MASK, m.arg(3) & MASK, m.arg(4) & MASK,
                            m.arg(5) & MASK))
        m.w32(m.arg(6), self.err)
        return self.bytes_used

    def remove(self, m):
        self.events.append(("remove", m.mu.reg_read(UC_X86_REG_ECX) & MASK,
                            m.mu.reg_read(UC_X86_REG_EDX) & MASK))
        return self.remove_ret

    def client_player(self, m):
        self.events.append(("client_player",))
        return self.player

    def retaddr_of(self, m):
        return 0xCAFEBEEF

    def app_error(self, m):
        self.events.append(("assert", cstr_bytes(m, m.arg(0)), m.arg(2) & MASK))
        return 0

    def exit_process(self, m):
        code = m.arg(0) & MASK
        self.events.append(("exit", code))
        raise FatalExit(code)

    def flags_read(self, m):
        self.events.append(("flags_of", m.arg(0) & MASK))
        return self.flags

    def mask_test(self, m):
        self.events.append(("mask", m.arg(0) & MASK, m.arg(1) & MASK))
        return self.mask_result

    def set_cursor(self, m):
        self.events.append(("set_cursor", m.arg(0) & MASK, m.arg(1) & MASK))
        return 0

    def get_cursor(self, m):
        self.events.append(("get_cursor", m.arg(0) & MASK))
        return self.gets.pop(0) if self.gets else 0

    def cursor_store(self, m):
        value = m.mu.reg_read(UC_X86_REG_ECX) & MASK
        m.w32(CURSOR_GLOBAL, value)
        self.events.append(("cursor_store", value))
        return 0

    def clear_stats(self, m):
        self.events.append(("clear_stats", m.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return self.clear_ret


def fixed_cases():
    """The branch runs; the rest varies per case."""
    base = {"unit_id": 0x1234, "length": 0x20, "err": 0, "bytes_used": 0x18,
            "mask_result": 0x5A5A0000, "gets": [0xBEEF0001, 0xFACE0002],
            "remove_ret": 0xE7777777, "clear_ret": 0xD0D0D0D0,
            "flags": 0xF1B0F1B0,
            "player": True, "inv": True, "unit": 0x51510001}

    def make(**over):
        case = dict(base)
        case.update(over)
        return case

    return [
        make(seed=0),
        make(seed=1, mask_result=0),                       # clears the cursor
        make(seed=2, gets=[0, 0xFACE0002]),                # a null first read
        make(seed=3, mask_result=0, gets=[0, 0]),          # both reads null
        make(seed=4, err=1),                               # the remove path
        make(seed=5, player=None, mask_result=0),          # no client player
        make(seed=6, inv=0, gets=[0xBEEF0001, 0]),         # no inventory
        make(seed=7, unit=0, gets=[0, 0], mask_result=0),  # a missing unit
    ]


def random_case(rng):
    return {"seed": rng.getrandbits(31),
            "unit_id": rng.randrange(1 << 24) | 1,
            "length": rng.randrange(8, 0x100),
            "err": 1 if rng.randrange(6) == 0 else 0,
            "bytes_used": rng.getrandbits(16),
            "player": True if rng.randrange(8) else None,
            "inv": True if rng.randrange(6) else 0,
            "unit": rng.getrandbits(31) | 1 if rng.randrange(8) else 0,
            "mask_result": 0 if rng.randrange(2) else rng.getrandbits(31) | 1,
            "gets": [rng.choice((0, rng.getrandbits(31) | 1)) for _ in range(2)],
            "flags": rng.getrandbits(31) | 1,
            "remove_ret": rng.getrandbits(31),
            "clear_ret": rng.choice((0, rng.getrandbits(31) | 1))}


def build(machine, rig, case):
    """Resolve the knob flags into pointers; stable across mutation reruns."""
    if case.get("player") is True:
        if "player_block" not in case:
            case["player_block"] = machine.alloc(0x80)
        case["player"] = case["player_block"]
    if case.get("inv") is True:
        if "inv_block" not in case:
            case["inv_block"] = machine.alloc(0x40)
        case["inv"] = case["inv_block"]
    prepare(machine, case)


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    build(machine, rig, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax, want_global = model(case, mutation)
    machine.w32(CURSOR_GLOBAL, CURSOR_SENTINEL)

    ended = None
    try:
        eax = machine.call(FUNC, limit=CALL_LIMIT,
                           regs={"ecx": case["record"], "esi": ESI_KEEP,
                                 "edi": EDI_KEEP, "ebx": EBX_KEEP})
    except FatalExit as stop:
        eax, ended = None, stop.args[0]

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if want_eax is None:
        if ended is None:
            raise CaseFailure(f"{label}: the call returned, model says exit")
        want_exit = want_events[-1][1]
        if ended != want_exit:
            raise CaseFailure(f"{label}: exit code {ended:#x}, model says {want_exit:#x}")
    else:
        if ended is not None:
            raise CaseFailure(f"{label}: exit({ended:#x}), model returns")
        if eax != want_eax:
            raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
        for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                          (UC_X86_REG_EBX, EBX_KEEP)):
            got = machine.mu.reg_read(reg)
            if got != keep:
                raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"{label}: the call did not return")
        sp = machine.mu.reg_read(UC_X86_REG_ESP)
        if sp != EXIT_ESP:
            raise CaseFailure(f"{label}: ESP {sp:#x}, plain RET wants {EXIT_ESP:#x}")
    got = machine.r32(CURSOR_GLOBAL)
    if got != want_global:
        raise CaseFailure(
            f"{label}: cursor global {got:#x}, model says {want_global:#x}")


CLAIMS = (
    "find_type_wrong",
    "bytes_off_by_one",
    "version_wrong",
    "remove_on_err_skipped",
    "mask_bit_wrong",
    "cursor_clear_skipped",
    "store_only_when_held",
    "stats_clear_skipped",
    "assert_line_wrong",
    "exit_code_wrong",
)


def main():
    parser = argparse.ArgumentParser(description="the saved-item update packet")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} saved_item_update")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()