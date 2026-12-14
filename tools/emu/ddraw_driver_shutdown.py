# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00511b80 (ddraw_driver_shutdown) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ddraw_driver_shutdown.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00511b80

FUN_00511b80 (plain `RET`, no arguments, always answers 1) is the slot +0x08
of the software DirectDraw driver — video-drivers.md's slot map names it the
shut down entry. Behind the gate word `[0x881260]` ("start-up ran"), in order:

* `FUN_00511a80` (`direct3d_release`, names.tsv) runs first;
* each of the three driver objects at `[0x881290]`, `[0x881274]` and
  `[0x881270]`, when set, has its vtable slot +0x08 called with the object on
  the stack (`ECX` gets the vtable pointer) and its global then zeroed;
* `[0x7c9140]` is zeroed unconditionally inside the gate;
* a set critical-section pointer at `[0x7c9134]` goes through the kernel32
  `DeleteCriticalSection` import thunk at `[0x6cc1fc]`, then `FUN_0040b3c0`
  with line `0x125`, one zero word and the string `.\Src\ddCore.cpp` at
  `0x6de1a0`, then that global is zeroed;
* finally `FUN_005125b0` (`dd_debug_font_free`) runs and `[0x881260]` itself
  goes to 0. A closed driver returns 1 without touching anything.

## The oracle

Each driver object is a scratch block whose own fake vtable points its slot
+0x08 at the one-byte `RET` of `FUN_006115f0` (`stub_6115f0`, names.tsv); the
hook on that stub records which vtable answered, so the destroy order can be
compared, and the teardown never reads the pushed object word back. The three
object globals, the critical section, `FUN_0040b3c0` and both callees are
controlled per case; return value, every global afterwards and the call log
are all compared.

`--mutation-check` flips one formula per defect: `closed_still_releases`,
`deinit_late`, `cs_report_skipped`, `last_object_kept` and
`destroy_order_swapped`.

d2d has no counterpart of this driver shutdown (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x511B80            # the shutdown slot itself; plain RET, answer always 1
DEINIT = 0x511A80          # direct3d_release: no stack words, called with nothing pushed
OBJ_GLOBALS = (0x881290, 0x881274, 0x881270)   # the three driver objects, in call order
WORD_9140 = 0x7C9140       # zeroed unconditionally inside the gate
CS_GLOBAL = 0x7C9134       # the critical-section pointer
DSC_THUNK = 0x6CC1FC       # kernel32!DeleteCriticalSection's import slot; consumes its word
STUB_RET = 0x6115F0        # FUN_006115f0: one byte, RET — stands in for the destroy slots
ERR = 0x40B3C0             # line report on the critical-section path
FONT_FREE = 0x5125B0       # dd_debug_font_free: runs last inside the gate
GATE_WORD = 0x881260       # "start-up ran" gate; cleared at the end of a real shutdown
FILE_STR = b".\\Src\\ddCore.cpp"   # what EDX points at (DumpBytes 0x6de1a0, 2026-12-14)
ERR_LINE = 0x125           # the line word passed to FUN_0040b3c0
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00511b80 on game.exe with rigged driver globals and fake vtables."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per call of this case
        self.vtable_tags = {}      # fake vtable address -> object tag ("a", "b", "c")
        self.vtable_objects = {}   # fake vtable address -> its object pointer
        self.cs_pointer = 0        # the critical-section pointer the last case set

    def install(self):
        m = self.machine

        def deinit(e):
            self.events.append(("direct3d_release",))
            return 0

        def destroy_stub(e):
            vtable = _u32(e.mu.reg_read(UC_X86_REG_ECX))
            tag = self.vtable_tags.get(vtable)
            if tag is None:
                raise SystemExit(f"destroy slot ran with unknown vtable {vtable:#x}")
            if e.arg(0) != self.vtable_objects[vtable]:
                raise SystemExit(f"destroy slot for {tag} got object {e.arg(0):#x}, "
                                 f"want {self.vtable_objects[vtable]:#x}")
            self.events.append(("destroy", tag))
            return 0

        def delete_cs(e):
            cs_got = _u32(e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4))
            if cs_got != self.cs_pointer:
                raise SystemExit(f"DeleteCriticalSection got {cs_got:#x}, "
                                 f"want the critical section {self.cs_pointer:#x}")
            self.events.append(("delete_critical_section", cs_got))
            return 0, 1

        def err(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            tag = bytes(e.mu.mem_read(e.mu.reg_read(emu.UC_X86_REG_EDX), len(FILE_STR)))
            if tag != FILE_STR:
                raise SystemExit(f"report string {tag!r} is not {FILE_STR!r}")
            self.events.append(("line_report", _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8))))
            return 0

        def font_free(e):
            self.events.append(("dd_debug_font_free",))
            return 0

        m.hook(DEINIT, deinit, 0)
        # the stub never reads the pushed object word; a real driver slot consumes it
        m.hook(STUB_RET, destroy_stub, 1)
        # `CALL dword ptr [0x6cc1fc]` jumps to the IAT's stored pointer, so a jmp patch there
        # cannot work: register an import-style stub like Emu.__init__ does for its imports and
        # aim the slot at it (emu.STUB region, handler returns (eax, arg words)).
        a = emu.STUB + 16 * (len(m.slots) + 1)
        m.slots[a] = ("dsc_stub", delete_cs)
        m.w32(DSC_THUNK, a)
        m.hook(ERR, err, 2)
        m.hook(FONT_FREE, font_free, 0)

    def run_case(self, case):
        """Write the globals and fake vtables, call the slot and read everything back."""
        m = self.machine
        self.events.clear()
        self.vtable_tags = {}
        self.vtable_objects = {}
        objects = []
        for tag in "abc":
            if case[f"obj_{tag}"]:
                obj = m.alloc(0x40)
                vt = m.alloc(0x20)
                m.w32(obj, vt)                 # *object: the fake vtable
                m.w32(vt + 8, STUB_RET)        # slot +0x08: the RET stub
                objects.append((tag, obj))
                self.vtable_tags[_u32(vt)] = tag
                self.vtable_objects[_u32(vt)] = _u32(obj)
            else:
                objects.append((tag, 0))
        for (_tag, obj), addr in zip(objects, OBJ_GLOBALS, strict=True):
            m.w32(addr, _u32(obj) if obj else 0)
        cs = m.alloc(0x40) if case["cs_set"] else 0
        self.cs_pointer = _u32(cs)
        m.w32(CS_GLOBAL, _u32(cs))
        m.w32(GATE_WORD, _u32(case["gate"]))
        m.w32(WORD_9140, 7)                    # a word only the gate body touches
        written = [_u32(m.r32(a)) for a in OBJ_GLOBALS]   # what each global held before the call
        ret = m.call(FUNC, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        after = {
            "gate": _u32(m.r32(GATE_WORD)),
            "objects": [_u32(m.r32(a)) for a in OBJ_GLOBALS],
            "written": written,
            "cs": _u32(m.r32(CS_GLOBAL)),
            "word_9140": _u32(m.r32(WORD_9140)),
            "before": {"gate": _u32(case["gate"]), "objects": list(written),
                       "cs": _u32(cs), "word_9140": 7},
        }
        return _u32(ret), list(self.events), after


def expected_events(case, cs_pointer, mutation=None):
    """The call log a correct run produces; only the gate body appends anything."""
    if not case["gate"]:
        return ([("direct3d_release",)] if mutation == "closed_still_releases" else [])
    destroys = [("destroy", tag) for tag in "abc" if case[f"obj_{tag}"]]
    if mutation == "destroy_order_swapped" and case["obj_b"] and case["obj_c"]:
        destroys = ([("destroy", "a")] if case["obj_a"] else []) + [("destroy", "c"), ("destroy", "b")]
    deinit = [("direct3d_release",)]
    events = destroys + deinit if mutation == "deinit_late" else deinit + destroys
    if case["cs_set"]:
        events.append(("delete_critical_section", cs_pointer))     # the pointer the global held
        if mutation != "cs_report_skipped":
            events.append(("line_report", ERR_LINE, 0))
    events.append(("dd_debug_font_free",))
    return events


def expected_after(case, after, mutation=None):
    """The globals after the run; a closed driver leaves every word as written."""
    if not case["gate"]:
        gate = 0 if mutation == "gate_off_clears" else _u32(case["gate"])
        return {"gate": gate, "objects": after["before"]["objects"],
                "cs": after["before"]["cs"], "word_9140": after["before"]["word_9140"]}
    objects = [0 if case[f"obj_{tag}"] else after["written"][index] for index, tag in enumerate("abc")]
    if mutation == "last_object_kept":
        objects[2] = after["written"][2]        # the claim: [0x881270] survives its destroy slot
    return {"gate": 0, "objects": objects, "cs": 0, "word_9140": 0}


FIXED_CASES = [
    {"gate": 0, "obj_a": True, "obj_b": True, "obj_c": True, "cs_set": True},      # closed: nothing happens
    {"gate": 1, "obj_a": False, "obj_b": False, "obj_c": False, "cs_set": False},   # open but all null
    {"gate": 1, "obj_a": True, "obj_b": False, "obj_c": True, "cs_set": False},     # two destroys skip one slot
    {"gate": 1, "obj_a": False, "obj_b": False, "obj_c": False, "cs_set": True},    # critical section only
    {"gate": 1, "obj_a": True, "obj_b": True, "obj_c": True, "cs_set": True},       # the full teardown
]


def make_case(rng):
    return {
        "gate": rng.choice((0, 0, 1, 1)),
        "obj_a": rng.randrange(2) == 0,
        "obj_b": rng.randrange(2) == 0,
        "obj_c": rng.randrange(2) == 0,
        "cs_set": rng.randrange(2) == 0,
    }


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES)) + 20
    for number in range(total):
        case = FIXED_CASES[number] if number < len(FIXED_CASES) else make_case(rng)
        ret, events, after = rig.run_case(case)
        problems = []
        if ret != 1:
            problems.append(f"return {ret} != expected 1")
        want_events = expected_events(case, rig.cs_pointer, mutation)
        norm_got = [tuple(e) for e in events]
        if norm_got != want_events:
            problems.append(f"events {norm_got} != expected {want_events}")
        want_after = expected_after(case, after, mutation)
        for key, got_value in (("gate", after["gate"]), ("cs", after["cs"]), ("word_9140", after["word_9140"])):
            if got_value != want_after[key]:
                problems.append(f"{key} word {got_value:#x} != expected {want_after[key]:#x}")
        for index, tag in enumerate("abc"):
            if after["objects"][index] != want_after["objects"][index]:
                problems.append(f"object {tag.upper()} global {after['objects'][index]:#x} "
                                f"!= expected {want_after['objects'][index]:#x}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


MUTATIONS = [
    "closed_still_releases",  # direct3d_release would run even on a closed driver
    "deinit_late",           # direct3d_release would run after the object destroys
    "cs_report_skipped",     # the line report never runs for the critical section
    "last_object_kept",      # [0x881270] keeps its pointer after its destroy slot ran
    "destroy_order_swapped",  # objects b and c would destroy in each other's place
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES)) + 20} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()