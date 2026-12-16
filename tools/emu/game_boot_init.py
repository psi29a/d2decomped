# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's subsystem boot order on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python game_boot_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0044e200

FUN_0044e200 (`0x44e200..0x44e373`, no arguments, plain RET) runs the
subsystem boot sequence once per game launch; its only caller is FUN_0044f360.
It takes the startup state from two globals it reads: [0x7a0610] a game type
(types 6..9 additionally call FUN_004781d0) and [0x7a0640] the stored view
pointer (a zero one makes `view_create` run, and its answer becomes the new
view).

What it does, in order: zeroes seven globals with direct stores, clears 0x80
bytes at 0x7a0480 through the CRT `_memset`, builds a Storm memory pool
(FUN_00409dd0 with buffer 0x7a0488, the name at 0x6d5dd8 and two size words
pushed), then calls in this order: FUN_00463d90 (ECX 0), `game_flag_file_check`,
`view_create` when the stored view is zero, `resolution_apply`,
`loading_screen_begin`, FUN_004565e0 (ECX 1), FUN_004781d0 (ECX 1) for game
types 6..9, FUN_005173d3 (ECX the table at 0x44c850), `free8_6009c0`,
FUN_00457300 with ECX taken from [0x7a0488] — zero by then, the clear above —
and EDX 1, `get_7a0460`, whose nonzero answer stores 1 into [0x7a0620] and a
zero its answer stores 0, two indirect calls through the function pointer at
[0x6cc260] (answers stored at [0x7a0524] then [0x7a05f8]), FUN_004760a0 with the
view pointer in ECX and 0 pushed, a constant store of 0x44c990 into [0x7a0484],
zero stores at [0x7a0498] / [0x7a0494], FUN_0045aea0 (ECX 0), a zero at
[0x7a04fc], `clear_7a7470`, the nop at 0x473ce0, FUN_0046bf90, FUN_0040b380
(8 in ECX, the string at 0x6d5d1c in EDX, 0 and 0x546 pushed — its answer goes
into [0x7a0638]), `unit_tables_clear`, `client_start_room`, FUN_00472320 and
`chat_history_reset`, closing with zeros into [0x7a0674] and [0x7a061c].

## The oracle

Each callee is hooked at its entry, recording the registers it was given (only
where the target sets them) and the stack words pushed for it; the function
pointer at [0x6cc260] points at a scratch stub that is hooked in turn. The
store targets are preset with a dirty value before each run, so a store that
does not fire shows up as residue: the observable is the ordered call log plus
the final contents of those globals and of the cleared range. Fixed cases cover
the view-created and view-kept branches, both sides of the type gate and of the
get_7a0460 answer; random cases re-roll them.

`--mutation-check` plants defects in the model: `flag_store_zeroed`,
`indirect_second_skipped`, `boot_order_swapped`, `type_gate_dropped` and
`table_store_dropped`.

d2d has no counterpart of this function (its startup lives in the launcher's
own code; not compared).
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44E200            # the boot sequence itself; no arguments, plain RET
MEMSET = 0x681EF0          # the CRT _memset entry: dst, value and size on the stack
POOL_CREATE = 0x409DD0     # Storm's pool builder: buffer, name pointer, two size words pushed
TYPE_GATE = 0x7A0610       # the game type this run reads (6..9 add one call)
VIEW_PTR = 0x7A0640        # the stored view pointer (a zero one runs view_create)
POOL_NAME = 0x6D5DD8       # the pool's name string in the image
LBL_STR = 0x6D5D1C         # the string FUN_0040b380 is given
FN_TABLE = 0x44C850        # the table registered through FUN_005173d3
FN_POINTER = 0x6CC260      # the indirect calls' function pointer
DIRTY = 0xDEADBEEF         # what store targets are preset with before each run
CALL_LIMIT = 200_000

ENTRY_ZEROES = (0x7A0684, 0x7A0688, 0x7A062C, 0x7A0628, 0x7A0608, 0x7A0624, 0x7A0664)
CLEAR_START = 0x7A0480
CLEAR_SIZE = 0x80
STORE_ADDRESSES = (0x7A0524, 0x7A05F8, 0x7A0620, 0x7A0484, 0x7A0498, 0x7A0494,
                   0x7A04FC, 0x7A0638, 0x7A0674, 0x7A061C)


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_0044e200 on game.exe with each callee hooked and recorded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case
        self.view_ret = 0          # what view_create answers this run
        self.flag_ret = 0          # and get_7a0460's answer ([0x7a0620]'s source)
        self.indirect_ret = 0      # both calls through [FN_POINTER]
        self.label_ret = 0         # FUN_0040b380's answer ([0x7a0638])

    def names_only(self, name):
        """A callee the target gives no registers of its own: log the call."""
        def hook(e):
            self.events.append((name,))
            return 0
        return hook

    def logger(self, name, ecx=False, edx=False, words=()):
        """A callee whose registers to record (live reads) and pushed words are known."""
        def hook(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            record = [name]
            if ecx:
                record.append(_u32(e.mu.reg_read(UC_X86_REG_ECX)))
            if edx:
                record.append(_u32(e.mu.reg_read(UC_X86_REG_EDX)))
            record += [_u32(e.r32(esp + 4 + 4 * i)) for i in range(len(words))]
            self.events.append(tuple(record))
            return 0
        return hook

    def install(self):
        m = self.machine

        def memset_clear(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            dst, value, size = _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8)), _u32(e.r32(esp + 0xC))
            self.events.append(("memset", dst, value, size))
            m.mu.mem_write(dst, bytes([value & 0xFF] * min(size, 0x100)))
            return dst

        def view_create(e):
            self.events.append(("view_create",))
            return self.view_ret

        def get_flag(e):
            self.events.append(("get_7a0460",))
            return self.flag_ret

        def indirect(e):
            self.events.append(("indirect",))
            return self.indirect_ret

        m.hook(MEMSET, memset_clear, 0)
        m.hook(POOL_CREATE, self.logger("pool_create", False, False, (0x7A0488, POOL_NAME, 0x40000, 0x1000)), 0)
        m.hook(0x463D90, self.logger("g463d90", ecx=True, edx=False), 0)
        m.hook(0x44DBE0, self.names_only("flags_check"), 0)
        m.hook(0x476B10, view_create, 0)
        m.hook(0x47F1D0, self.names_only("resolution_apply"), 0)
        m.hook(0x456550, self.names_only("loading_screen_begin"), 0)
        m.hook(0x4565E0, self.logger("g4565e0", ecx=True, edx=False), 0)
        m.hook(0x4781D0, self.logger("g4781d0", ecx=True, edx=False), 0)
        m.hook(0x5173D3, self.logger("register_table", ecx=True, edx=False), 0)
        m.hook(0x476EA0, self.names_only("g476ea0"), 0)
        m.hook(0x600B80, self.names_only("free8_6009c0"), 0)
        def label_lookup(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            record = ["label_lookup", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                      _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                      _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8))]
            self.events.append(tuple(record))
            return self.label_ret

        def live_ecx_words(name, words):
            """Register values the target loads right before the call: read them live."""
            def hook(e):
                esp = e.mu.reg_read(UC_X86_REG_ESP)
                record = [name, _u32(e.mu.reg_read(UC_X86_REG_ECX)), _u32(e.mu.reg_read(UC_X86_REG_EDX))]
                record += [_u32(e.r32(esp + 4 + 4 * i)) for i in range(len(words))]
                self.events.append(tuple(record))
                return 0
            return hook

        m.hook(0x457300, live_ecx_words("g457300", ()), 0)   # ECX comes from [0x7a0488], zero after the clear
        m.hook(0x44BBA0, get_flag, 0)
        m.hook(0x4760A0, live_ecx_words("g4760a0", (0,)), 1)   # ECX is loaded from [0x7a0640] at the site
        m.hook(0x45AEA0, self.logger("g45aea0", ecx=True, edx=False), 0)
        for name, addr in (("clear_7a7470", 0x46D750), ("nop_473ce0", 0x473CE0), ("g46bf90", 0x46BF90)):
            m.hook(addr, self.names_only(name), 0)
        m.hook(0x40B380, label_lookup, 2)
        for name, addr in (("unit_tables_clear", 0x463C70), ("client_start_room", 0x474790),
                           ("g472320", 0x472320), ("chat_history_reset", 0x47BD30)):
            m.hook(addr, self.names_only(name), 0)

    def run_case(self, case):
        """Preset the globals, point the indirect calls at a hooked stub and call."""
        m = self.machine
        self.events.clear()
        stub = m.alloc(16)
        m.mu.mem_write(stub, b"\xC3\x90" * 8)
        m.hook(stub, lambda e: self._indirect(e), 0)
        m.w32(FN_POINTER, stub)
        for address in (VIEW_PTR,) + STORE_ADDRESSES + ENTRY_ZEROES:
            m.w32(address, DIRTY)
        m.mu.mem_write(CLEAR_START, b"\xA5" * CLEAR_SIZE)
        self.view_ret = case["view_ret"]
        self.flag_ret = case["flag_ret"]
        self.indirect_ret = case["indirect_ret"]
        self.label_ret = case["label_ret"]
        m.w32(TYPE_GATE, case["game_type"])
        m.w32(VIEW_PTR, case["view_initial"])
        # g4760a0 takes the view pointer in ECX at its call site; the hook reads it live
        self._view_now = case["view_initial"] if case["view_initial"] else _u32(case["view_ret"])
        result = m.call(FUNC, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.events), result

    def _indirect(self, e):
        self.events.append(("indirect",))
        return self.indirect_ret


def random_case(rng):
    return {
        "game_type": rng.choice((3, 6, 7, 8, 9, 12)),
        "view_initial": 0 if rng.getrandbits(1) else rng.randrange(1, 0x7FFFFFFF),
        "view_ret": rng.getrandbits(31) or 1,
        "flag_ret": rng.choice((0, 1, 0x1234)),
        "indirect_ret": rng.randrange(1, 0x7FFFFFFF),
        "label_ret": rng.randrange(1, 0x7FFFFFFF),
    }


def fixed_cases(preset_view):
    return [
        {"game_type": 6, "view_initial": 0, "view_ret": preset_view, "flag_ret": 1,      # the gate runs; the flag stores 1
         "indirect_ret": 0x12345678, "label_ret": 0xABCDEF},
        {"game_type": 9, "view_initial": preset_view, "view_ret": 0, "flag_ret": 0,      # the view stays; the flag stores 0
         "indirect_ret": 0x9ABCDEF0, "label_ret": 1},
        {"game_type": 3, "view_initial": 0, "view_ret": preset_view, "flag_ret": 0,      # the type is outside the gate set
         "indirect_ret": 7, "label_ret": 2},
    ]


def model(case, mutation=None):
    """The expected call log and store contents for one case."""
    events = [("memset", 0x7A0480, 0, 0x80),
              ("pool_create", 0x7A0488, POOL_NAME, 0x40000, 0x1000),
              ("g463d90", 0),
              ("flags_check",)]
    view_kept = case["view_initial"] != 0
    if not view_kept:
        events.append(("view_create",))
    events += [("resolution_apply",), ("loading_screen_begin",)]
    events.append(("g4565e0", 1))
    if case["game_type"] in (6, 7, 8, 9) and mutation != "type_gate_dropped":
        events.append(("g4781d0", 1))
    if mutation == "boot_order_swapped":            # view_create trades place with resolution_apply
        i = j = None
        for k, e in enumerate(events):
            if e[0] == "view_create":
                i = k
            elif e[0] == "resolution_apply":
                j = k
        if i is not None and j is not None:
            events[i], events[j] = events[j], events[i]
    events += [("register_table", FN_TABLE), ("g476ea0",), ("free8_6009c0",),
               ("g457300", 0, 1), ("get_7a0460",), ("indirect",)]
    if mutation != "indirect_second_skipped":
        events.append(("indirect",))
    view_now = _u32(case["view_initial"] if view_kept else case["view_ret"])
    events += [("g4760a0", view_now, 0, 0), ("g45aea0", 0), ("clear_7a7470",), ("nop_473ce0",),
               ("g46bf90",), ("label_lookup", 8, LBL_STR, 0x546, 0), ("unit_tables_clear",),
               ("client_start_room",), ("g472320",), ("chat_history_reset",)]

    stores = {a: 0 for a in ENTRY_ZEROES}
    stores[0x7A0524] = case["indirect_ret"]
    if mutation != "indirect_second_skipped":
        stores[0x7A05F8] = case["indirect_ret"]
    stores[0x7A0620] = 1 if (case["flag_ret"] and mutation != "flag_store_zeroed") else 0
    stores[0x7A0484] = DIRTY if mutation == "table_store_dropped" else 0x44C990
    stores[0x7A0498] = 0
    stores[0x7A0494] = 0
    stores[0x7A04FC] = 0
    stores[0x7A0638] = case["label_ret"]
    stores[VIEW_PTR] = view_now
    stores[0x7A0674] = 0
    stores[0x7A061C] = 0
    return events, stores


def expected_clear_range(want_stores):
    """The cleared range after the boot: zeros plus the later stores inside it."""
    image = bytearray(CLEAR_SIZE)
    for address in STORE_ADDRESSES + (VIEW_PTR,):
        if CLEAR_START <= address < CLEAR_START + CLEAR_SIZE:
            struct.pack_into("<I", image, address - CLEAR_START, _u32(want_stores[address]))
    return bytes(image)


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    m = rig.machine
    preset_view = m.alloc(0x100)
    for number in range(max(count, 6)):
        case = fixed_cases(preset_view)[number] if number < 3 else random_case(rng)
        want_events, want_stores = model(case, mutation)
        events, _ = rig.run_case(case)
        if events != want_events:
            return f"case {number}: calls {events} != expected {want_events}"
        for address in STORE_ADDRESSES + (VIEW_PTR,):
            got = _u32(m.r32(address))
            if got != want_stores[address]:
                return f"case {number}: [0x{address:07x}] = {got:#x} != expected {want_stores[address]:#x}"
        for address in ENTRY_ZEROES:
            if _u32(m.r32(address)) != 0:
                return f"case {number}: entry store [0x{address:07x}] not zeroed"
        got_range = bytes(m.mu.mem_read(CLEAR_START, CLEAR_SIZE))
        want_range = expected_clear_range(want_stores)
        if got_range != want_range:
            return f"case {number}: cleared range differs from the expected image"
    return None


MUTATIONS = [
    "flag_store_zeroed",         # [0x7a0620] takes 0 whatever get_7a0460 answered
    "indirect_second_skipped",   # the second call through [0x6cc260] does not run
    "boot_order_swapped",        # view_create trades place with resolution_apply
    "type_gate_dropped",         # game types 6..9 no longer call FUN_004781d0
    "table_store_dropped",       # 0x44c990 no longer reaches [0x7a0484]
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, 6)} runs of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()