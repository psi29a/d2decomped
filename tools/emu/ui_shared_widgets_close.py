# SPDX-License-Identifier: GPL-3.0-or-later
r"""ui_shared_widgets_close against game.exe (FUN_00453ee0).

    cd tools/emu && .venv/bin/python ui_shared_widgets_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00453ee0

FUN_00453ee0 (0x453ee0..0x453fb1, no arguments, plain RET) tears down the
panels' shared widget globals — ui-widgets.md:147's "the panels' shared button
and spinner objects destroyed as one shuts", npc-talk.md:156's step list. In
order over 0x7a279c..0x7a27b4: a non-zero word at 0x7a27b4 runs `ui_keyset_toggle`
(names.tsv 0046aa20) with ECX = EDX = 1 and clears it; the object at 0x7a27a8
gets its vtable slot 0x2c called (ECX the object) and the answer stored at
0x7a2a68 before anything is freed; a non-zero 0x7a27a0 runs FUN_004b8020 (the
box close every NPC-menu row of names.tsv calls) and clears it; then the four
objects at 0x7a27a4, 0x7a27a8, 0x7a27ac and 0x7a27b0 each take their vtable's
slot-0 destructor with argument 1 (`PUSH 1`; the caller never cleans up, so
the callee does) as they clear. The value at 0x7a27a8 is reloaded from memory
after every helper call in between — a handler that swaps it changes which
object gets destroyed. The tail is a signed selector on 0x7a279c: zero
tail-jumps to FUN_004a7a80, 1..4 to FUN_00489880, anything else (including
negative) just returns. Ten call sites measured by XrefsTo 2026-12-27: the
panel-close dispatcher `FUN_00455ae0` (four of them, menu.md's 0x19/0x1a
close), `FUN_00456d80`, two sites in `FUN_00454150` and three unnamed.

## Oracle

The eight globals are planted per case and the widget objects are small planted
vobjects: an object word pointing at a vtable whose slot 0 (and, for the
0x7a27a8 object, slot 0x2c) holds the address of a trampoline written into the
emulator's stub region, so the guest's virtual calls land in scripted hooks
that log their registers and stack words. One case has the box-close hook swap
the 0x7a27a8 global mid-run, which makes the reload after FUN_004b8020
observable. A pure Python model recomputes the event log, the final EAX (the
selector value on a plain return, the tail hooks' planned answer when one
fires), every global's post-run word and the register sentinels; fixed cases
cover the full chain, the mid-run swap, keyset-only, query-only, box-only, each
selector branch (0, 1..4, 5 and negative) and the empty run; eleven model-only
mutants diverge on those fixed cases, so each is caught at `--mutation-check`'s
default count and at `--count 1`.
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
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x453EE0              # ui_shared_widgets_close: no arguments, plain RET
G_B4, G_A8, G_A0 = 0x7A27B4, 0x7A27A8, 0x7A27A0
G_A4, G_AC, G_B0 = 0x7A27A4, 0x7A27AC, 0x7A27B0
G_9C, G_A68 = 0x7A279C, 0x7A2A68
PLANTED = (G_B4, G_A8, G_A0, G_A4, G_AC, G_B0, G_9C, G_A68)
KEYSET_F = 0x46AA20          # ui_keyset_toggle (names.tsv), fastcall ECX/EDX the flags
CLOSE_BOX_F = 0x4B8020       # the box close the NPC-menu rows call, fastcall ECX
TAIL_ZERO_F = 0x4A7A80       # the selector's zero target (tail jump)
TAIL_RANGE_F = 0x489880      # the selector's 1..4 target (tail jump)
VT_QUERY_OFF = 0x2C          # the query slot of the 0x7a27a8 object's vtable
VDT_BASE = 0x7F00C000        # trampoline addresses written into the stub region
D_ESI, D_EBX, D_EDI = 0xC1E51DE5, 0xB3E8C0DE, 0xD1DA24D0
TAIL_ANSWER = 0x77           # what the two tail hooks answer: never 0, so leaks show
CALL_LIMIT = 200


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class Rig:
    """One emulator running the shared-widget teardown with its helpers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.plan = None       # the current case's scripted answers and objects
        self.vdt_next = VDT_BASE
        machine.hook(KEYSET_F, self.on_keyset, 0)
        machine.hook(CLOSE_BOX_F, self.on_close_box, 0)
        machine.hook(TAIL_ZERO_F, lambda e: self.on_tail(TAIL_ZERO_F), 0)
        machine.hook(TAIL_RANGE_F, lambda e: self.on_tail(TAIL_RANGE_F), 0)

    def plant_vobject(self, tag, query=False):
        """A planted object whose vtable calls back into scripted hooks."""
        machine = self.machine
        obj = machine.alloc(0x40)
        vtable = machine.alloc(0x40)
        slot_zero = self.vdt_next
        self.vdt_next += 0x10
        # the guest pushes 1 before each destructor call and never cleans up: nstack 1
        machine.hook(slot_zero, lambda e: self.on_dtor(e, tag), 1)
        machine.mu.mem_write(vtable, dword(slot_zero))
        if query:
            slot_query = self.vdt_next
            self.vdt_next += 0x10
            machine.hook(slot_query, self.on_query, 0)   # no stack word before it
            machine.mu.mem_write(vtable + VT_QUERY_OFF, dword(slot_query))
        machine.mu.mem_write(obj, dword(vtable))
        return obj

    def prepare(self, case):
        """Plant this case's vobjects and globals; return the object addresses.
        The vobjects are read-only through a run, so one set is reused for every case."""
        machine = self.machine
        addrs = getattr(self, "vobjects", None)
        if addrs is None:
            addrs = {"a8": self.plant_vobject("a8", query=True),
                     "other": self.plant_vobject("other"),
                     "a4": self.plant_vobject("a4"),
                     "ac": self.plant_vobject("ac"),
                     "b0": self.plant_vobject("b0")}
            self.vobjects = addrs
        machine.w32(G_B4, case["b4"])
        machine.w32(G_A8, addrs["a8"] if case["a8"] else 0)
        machine.w32(G_A0, case["a0"])
        machine.w32(G_A4, addrs["a4"] if case["a4"] else 0)
        machine.w32(G_AC, addrs["ac"] if case["ac"] else 0)
        machine.w32(G_B0, addrs["b0"] if case["b0"] else 0)
        machine.w32(G_9C, case["nine_c"])
        machine.w32(G_A68, case["a68"])
        return addrs

    def run_case(self, prepared):
        """Call once on the planted globals and read the post-run facts."""
        machine = self.machine
        self.events = []
        self.plan = prepared
        machine.call(FUNC, limit=CALL_LIMIT,
                     regs={"esi": D_ESI, "ebx": D_EBX, "edi": D_EDI})
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        after = dict((name, machine.r32(name)) for name in PLANTED)
        return {"events": tuple(self.events), "after": after,
                "eax": machine.mu.reg_read(UC_X86_REG_EAX),
                "esi": machine.mu.reg_read(UC_X86_REG_ESI),
                "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
                "edi": machine.mu.reg_read(UC_X86_REG_EDI),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}

    def on_keyset(self, current):
        """ui_keyset_toggle: the two flags the function passes."""
        self.events.append(("keyset", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_close_box(self, current):
        """FUN_004b8020: ECX the box; a planned case swaps the 0x7a27a8 object."""
        self.events.append(("close_box", current.mu.reg_read(UC_X86_REG_ECX)))
        if self.plan["swap_objects"]:
            self.machine.w32(G_A8, self.plan["_other"])
        return 0

    def on_query(self, current):
        """The vtable slot 0x2c call: ECX the object."""
        self.events.append(("query", current.mu.reg_read(UC_X86_REG_ECX)))
        return self.plan["query_answer"]

    def on_dtor(self, current, tag):
        """A widget destructor: ECX the object, its one stack word the destruction flag."""
        self.events.append(("dtor", tag, current.mu.reg_read(UC_X86_REG_ECX), current.arg(0)))
        return 0

    def on_tail(self, target):
        """The selector's tail target."""
        self.events.append(("tail", target))
        return TAIL_ANSWER


def model(case, mutation=None):
    """What the real function must do on this case's planted inputs (or a mutant's wrong logic)."""
    events = []
    current_a8_tag = "a8" if case["a8"] else None
    swapped = bool(case["swap_objects"] and case["a0"])
    if case["b4"]:
        events.append(("keyset", *( (0, 0) if mutation == "keyset_args_wrong" else (1, 1))))
    query_fires = bool(case["a8"])
    a68 = case["a68"]
    box_fires = bool(case["a0"])
    query_events = [("query", case["_a8"])] if query_fires else []
    box_events = [("close_box", case["a0"])] if box_fires else []
    if mutation == "close_box_before_query":
        events.extend(box_events)
        events.extend(query_events)
    else:
        events.extend(query_events)
        events.extend(box_events)
    if query_fires and mutation != "query_not_stored":
        a68 = case["query_answer"]
    if swapped and mutation != "swap_ignored":
        current_a8_tag = "other"

    dtors = []
    arg = 0 if mutation == "dtor_arg_zero" else 1

    def dtor(tag):
        receiver = 0 if mutation == "dtor_receiver_null" else case["_objects"][tag]
        dtors.append(("dtor", tag, receiver, arg))

    if case["a4"]:
        dtor("a4")
    if current_a8_tag:
        dtor(current_a8_tag)
    if case["ac"]:
        dtor("ac")
    if case["b0"]:
        dtor("b0")
    if mutation == "dtor_order_swapped" and len(dtors) >= 2:
        dtors[0], dtors[1] = dtors[1], dtors[0]
    events.extend(dtors)

    selector = case["nine_c"] - (1 << 32) if case["nine_c"] >= (1 << 31) else case["nine_c"]
    if mutation == "plain_for_in_range":
        fires = False
    elif mutation == "nine_c_unsigned":
        fires = selector != 0
    else:
        fires = True if selector == 0 else 1 <= selector <= 4
    if fires:
        to_zero = (selector == 0) != (mutation == "tail_targets_swapped")
        events.append(("tail", TAIL_ZERO_F if to_zero else TAIL_RANGE_F))
        eax = TAIL_ANSWER
    else:
        eax = case["nine_c"]

    after = dict.fromkeys((G_B4, G_A8, G_A0, G_A4, G_AC, G_B0), 0)   # every gate clears
    after[G_9C] = case["nine_c"]                                      # the selector stays
    after[G_A68] = 0 if mutation == "a68_cleared" else a68
    return {"events": tuple(events), "after": after, "eax": eax}


def fixed_cases():
    def case(name, **over):
        base = dict(b4=0, a8=0, a0=0, a4=0, ac=0, b0=0, nine_c=0, a68=0x33330003,
                    query_answer=0x5A5A0005, swap_objects=False)
        base.update(over)
        return dict(name=name, **base)

    return [
        case("all_set", b4=1, a8=1, a0=0xA0000000, a4=1, ac=1, b0=1, nine_c=2),
        case("all_set_swap", b4=1, a8=1, a0=0xA0000000, a4=1, ac=1, b0=1, nine_c=2,
             swap_objects=True),
        case("only_keyset", b4=1),
        case("only_query", a8=1, nine_c=1),
        case("box_only", a0=0xA0000000, nine_c=3),
        case("selector_four", a4=1, nine_c=4),
        case("selector_five", b0=1, nine_c=5),
        case("selector_negative", ac=1, nine_c=0xFFFFFFFF),
        case("swap_without_box", b4=1, swap_objects=True),
        case("empty"),
    ]


def random_case(rng):
    return dict(name="random",
                b4=rng.randrange(2), a8=rng.randrange(2), a0=rng.choice((0, 0xA0000000)),
                a4=rng.randrange(2), ac=rng.randrange(2), b0=rng.randrange(2),
                nine_c=rng.choice((0, 1, 2, 3, 4, 5, 0xFFFFFFFF, rng.randrange(1 << 32))),
                a68=rng.randrange(1 << 32), query_answer=rng.randrange(1 << 32),
                swap_objects=rng.random() < 0.3)


MUTATIONS = [
    "keyset_args_wrong",          # the keyset toggle is expected to run with (0, 0)
    "query_not_stored",           # the query's answer never reaches 0x7a2a68
    "close_box_before_query",     # the box close runs before the query call
    "dtor_order_swapped",         # the first two destructors trade places
    "dtor_arg_zero",              # the destructors are expected to take 0 instead of 1
    "plain_for_in_range",         # a selector of 1..4 returns instead of tail-jumping
    "nine_c_unsigned",            # the selector compares unsigned: negative goes to the range tail
    "swap_ignored",               # the mid-run object swap is ignored by the model
    "a68_cleared",                # 0x7a2a68 is expected cleared after the run
    "dtor_receiver_null",         # the destructors are expected to get a null object
    "tail_targets_swapped",       # a zero selector and 1..4 trade their targets
]

FRAME = emu.STACK + emu.STACK_SIZE - 0x1000


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases; returns the first difference or None."""
    rng = random.Random(seed)
    cases = list(FIXED)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        addrs = rig.prepare(case)          # fresh vobjects and planted globals per run
        prepared = dict(case, _a8=addrs.get("a8", 0), _other=addrs.get("other", 0), _objects=addrs)
        want_model = model(prepared, mutation)
        got = rig.run_case(prepared)
        if got["events"] != want_model["events"]:
            return (f"case {number} ({case['name']}): events\n"
                    f"  got      {got['events']!r}\n  expected {want_model['events']!r}")
        for name, expected in want_model["after"].items():
            if got["after"][name] != expected:
                return (f"case {number} ({case['name']}): [{name:06x}] is "
                        f"{got['after'][name]:#x}, expected {expected:#x}")
        if got["eax"] != want_model["eax"]:
            return (f"case {number} ({case['name']}): EAX {got['eax']:#x}, "
                    f"expected {want_model['eax']:#x}")
        for name, sentinel in (("esi", D_ESI), ("ebx", D_EBX), ("edi", D_EDI)):
            if got[name] != sentinel:
                return (f"case {number} ({case['name']}): {name.upper()} came back "
                        f"{got[name]:#x}, expected {sentinel:#x}")
        if got["esp"] != FRAME:
            return f"case {number}: ESP {got['esp']:#x}, expected {FRAME:#x}"
    return None


FIXED = fixed_cases()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, default=None,
                        help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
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