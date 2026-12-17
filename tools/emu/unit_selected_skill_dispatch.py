# SPDX-License-Identifier: GPL-3.0-or-later
r"""unit_selected_skill_dispatch against game.exe (FUN_004d8520).

    cd tools/emu && .venv/bin/python unit_selected_skill_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d8520

FUN_004d8520 (131 bytes, `0x4d8520..0x4d85a3`, fastcall ECX a unit and EDX a
value both forwarded unchanged, plain RET) is `unit_selected_skill_dispatch`
(unit-selected-skill-dispatch.md). It takes the unit's selected skill node from
unit_skill_list (0x620250, ret 4), gates on the implicit-EAX type/mode test
(0x4d84c0: true for type 0 with mode 0x12 or type 1 with mode 0xe — collision.md
"batch 12"), reads the node's skill id through skill_node_id (0x643ce0, ret 0xc)
against the Skills.txt row count and table at [0x744304]+0xba0/+0xb98 (stride
0x23c), then dispatches on the row's +0x2e short: 'C' gates on skill_get_flags
(0x6446a0, ret 4) bit 0 into FUN_004c9990, 'L' calls FUN_004c9060 directly —
both SKILLS targets with (unit, value) in ECX/EDX and the literal 1 pushed. The
sole caller is the per-unit view draw-list helper FUN_004dc7b0 at 0x4dc9ca; its
sibling FUN_004d85c0 is the same code with line constant 0x4f and literal 0.

## Oracle

The six calls are hooks answering values planted per case (each with the ret n
the disassembly confirms: 4, plain, 0xc, 4, 4, 4). The model computes the event
order and arguments from the case before the call runs; EAX at the return is the
last executed callee's answer, which differs by exit path — the null node leaves
0, a failed gate its answer, a negative or out-of-range id itself, an unknown
kind the sign-extended row word, a clear flags bit 0 the flags answer. The fake
data table lives in emulated memory ([0x744304] points at it; the count bound and
row base are planted words), so the bound checks and the kind read run game.exe's
own code over it. A low page is mapped because the mutants' wrong-stride row
reads stay below 0x18000. Fixed cases cover each exit path plus random ones;
twelve planted defects — `line_word_wrong`, `gate_forwarded_node`,
`node_zero_still_gates`, `flags_gets_unit`, `cast_targets_swapped`,
`literal_zero`, `kind_not_sign_extended`, `stride_wrong`, `base_offset_wrong`,
`eax_from_list`, `flags_bit_ignored` and `count_field_wrong` — diverge on a fixed
case, so each is caught at the default count and at `--count 1`.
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
FUNC = 0x4D8520            # unit_selected_skill_dispatch: fastcall ECX unit, EDX value, plain RET
LIST = 0x620250            # unit_skill_list(unit), ret 4: the selected skill node, 0 for none
GATE = 0x4D84C0            # the type/mode gate, implicit EAX the unit, plain RET (collision.md)
NODE_ID = 0x643CE0         # skill_node_id(node, file, line), ret 0xc
GET_FLAGS = 0x6446A0       # skill_get_flags(skill), ret 4: +0xc's word, bit 0 gates 'C'
T_L = 0x4C9060             # the 'L' target — SKILLS module, not traced (ret 4)
T_C = 0x4C9990             # the gated 'C' target — SKILLS module, not traced (ret 4)
FILE_STR = 0x6DB944        # ".\UNIT\PlrSkills.cpp"
LINE_WORD = 0x26           # this function's debug line (the sibling passes 0x4f)
DATA_PTR = 0x744304        # the data-table global; Skills.txt count and base hang off it
CNT_OFF = 0xBA0            # [P+0xba0]: the row-count bound, compared unsigned
BASE_OFF = 0xB98           # [P+0xb98]: the row-table base, added to id x stride
HUGE_WORD_OFF = 0xBAC      # a word the count_field_wrong mutant reads instead of +0xba0
STRIDE = 0x23C             # the Skills.txt row size
KIND_OFF = 0x2E            # the row's type short: 0x43 'C', 0x4c 'L'
CNT_MAX = 320              # the count bound stays below this; rows and mutants fit the page below
NULL_PAGE_SIZE = 0x18000   # covers every address a mutant row read can reach
M32 = 0xFFFFFFFF
CALL_LIMIT = 400

D_EBX = 0xB3E8C0DE         # what the caller's registers hold; only EAX changes through the calls
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0


def _u32(v):
    return v & M32


def _s32(u):
    return struct.unpack("<i", struct.pack("<I", u))[0]


def _sext16(w):
    """MOVSX of a 16-bit word: bit 15 replicated into the upper half."""
    return w - 0x10000 if w & 0x8000 else w


def word_at(case, addr):
    """The row word at an address: 0 when the mutant's arithmetic leaves it outside mapped memory."""
    return case["_m"].r16(addr) if 0 <= addr < emu.STUB else 0


class Rig:
    """Runs FUN_004d8520 on game.exe with the six calls hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}

    def install(self):
        m = self.machine
        if m.cstr(FILE_STR) != ".\\UNIT\\PlrSkills.cpp":   # cstr decodes: a str, backslashes included
            raise SystemExit(f"{FILE_STR:#x} is not the PlrSkills file string")
        m.mu.mem_map(0, NULL_PAGE_SIZE, 7)   # the mutants' wrong row reads stay in this low page

        def list_hook(e):
            self.events.append(("list", e.arg(0)))
            return self.answers["node"]

        def gate_hook(e):
            self.events.append(("gate", e.mu.reg_read(UC_X86_REG_EAX)))
            return self.answers["gate"]

        def node_id_hook(e):
            self.events.append(("node_id", e.arg(0), e.arg(1), e.arg(2)))
            return self.answers["id"]

        def flags_hook(e):
            self.events.append(("flags", e.arg(0)))
            return self.answers["flags"]

        def target_hook(tag, key):
            def hook(e):
                self.events.append((tag, e.mu.reg_read(UC_X86_REG_ECX),
                                    e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
                return self.answers[key]
            return hook

        m.hook(LIST, list_hook, 1)           # ret 4 at 0x620285
        m.hook(GATE, gate_hook, 0)           # plain RET (five exits, all bare)
        m.hook(NODE_ID, node_id_hook, 3)     # ret 0xc at 0x643ceb
        m.hook(GET_FLAGS, flags_hook, 1)     # ret 4 at 0x6446ae/0x6446b4
        m.hook(T_L, target_hook("t_l", "tl"), 1)   # ret 4 at 0x4c9118
        m.hook(T_C, target_hook("t_c", "tc"), 1)   # ret 4 at 0x4c9b33

    def plan(self, case, rng):
        """Plant the unit pair, the fake data table and this case's hook answers."""
        m = self.machine
        case["_a"], case["_b"] = m.alloc(0x20), m.alloc(0x20)
        node = 0 if not case["node"] else rng.randrange(0x20000000, 0x7F000000)
        gate = 0 if not case["gate"] else rng.randrange(1, M32)
        count = rng.randrange(200, CNT_MAX)
        id_ = {"neg": -rng.randrange(1, 64), "zero": 0,
               "small": rng.randrange(0, count), "big": count + rng.randrange(1, 17)}[case["id_class"]]
        p = m.alloc(0xBB0)
        row_base = 0 if case.get("base_zero") else m.alloc(STRIDE * CNT_MAX + 0x40)
        m.w32(p + BASE_OFF, row_base)
        m.w32(p + CNT_OFF, count)
        m.w32(p + HUGE_WORD_OFF, M32 >> 1)   # the count_field_wrong mutant reads this instead
        if not case.get("base_zero") and 0 <= id_ < count:
            m.mu.mem_write(row_base + id_ * STRIDE + KIND_OFF, struct.pack("<H", case["type_word"] & 0xFFFF))
        flags = rng.randrange(1 << 20)
        flags &= ~1 if case["flags_bit"] == 0 else 1
        answer_tl, answer_tc = rng.sample(range(0x1000, M32), 2)
        self.answers = {"node": node, "gate": gate, "id": _u32(id_),
                        "flags": flags, "tl": answer_tl, "tc": answer_tc}
        m.w32(DATA_PTR, p)
        case.update({"_m": m, "_p": p, "_node": node, "_gate_answer": gate, "_count": count,
                     "_id": _u32(id_), "_flags": flags, "_tl": answer_tl, "_tc": answer_tc})


def model(case, mutation=None):
    """The events and the final EAX for one case; every mutant diverges here."""
    m = case["_m"]
    ev = [("list", case["_a"])]
    node, gate_answer = case["_node"], case["_gate_answer"]
    if not node:
        if mutation == "node_zero_still_gates":
            ev.append(("gate", case["_a"]))
            return {"events": ev, "eax": gate_answer}
        return {"events": ev, "eax": 0}                      # the null node leaves the list's 0 in EAX
    ev.append(("gate", node if mutation == "gate_forwarded_node" else case["_a"]))
    if not gate_answer:
        return {"events": ev, "eax": gate_answer}            # a failed gate keeps its answer
    ev.append(("node_id", node, FILE_STR, 0x4F if mutation == "line_word_wrong" else LINE_WORD))
    id_ = case["_id"]
    early = case["_node"] if mutation == "eax_from_list" else id_
    if _s32(id_) < 0:
        return {"events": ev, "eax": early}                  # JL exits with the negative id
    bound = (M32 >> 1) if mutation == "count_field_wrong" else case["_count"]
    if id_ >= bound:
        return {"events": ev, "eax": early}                  # JGE exits past the row count
    base = m.r32(case["_p"] + (HUGE_WORD_OFF if mutation == "base_offset_wrong" else BASE_OFF))
    stride = STRIDE + 4 if mutation == "stride_wrong" else STRIDE
    row = _u32(base + id_ * stride)
    if not row:
        return {"events": ev, "eax": 0}                      # the zero row exits with EAX 0
    word = word_at(case, row + KIND_OFF)
    kind = word if mutation == "kind_not_sign_extended" else _u32(_sext16(word))
    target = None
    if word == 0x43:                                         # 'C' gates on flags bit 0
        ev.append(("flags", case["_a"] if mutation == "flags_gets_unit" else node))
        if not (case["_flags"] & 1) and mutation != "flags_bit_ignored":
            return {"events": ev, "eax": case["_flags"]}     # a clear bit exits with the flags answer
        target = T_C
    elif word == 0x4C:                                       # 'L' goes straight to its target
        target = T_L
    else:
        return {"events": ev, "eax": kind}                   # an unknown kind exits sign-extended
    if mutation == "cast_targets_swapped":
        target = T_L if target == T_C else T_C
    literal = 0 if mutation == "literal_zero" else 1
    tag, answer = ("t_l", case["_tl"]) if target == T_L else ("t_c", case["_tc"])
    ev.append((tag, case["_a"], case["_b"], literal))
    return {"events": ev, "eax": answer}


def fixed_cases():
    return [
        {"node": False, "gate": True,  "id_class": "small", "type_word": 0x43,   "flags_bit": 1},  # the null node: no gate runs
        {"node": True,  "gate": False, "id_class": "small", "type_word": 0x43,   "flags_bit": 1},  # the gate answers 0
        {"node": True,  "gate": True,  "id_class": "neg",   "type_word": 0x43,   "flags_bit": 1},  # a negative id: JL exits
        {"node": True,  "gate": True,  "id_class": "big",   "type_word": 0x43,   "flags_bit": 1},  # an id past the count: JGE exits
        {"node": True,  "gate": True,  "id_class": "zero",  "base_zero": True,   "type_word": 0x43, "flags_bit": 1},  # the zero row
        {"node": True,  "gate": True,  "id_class": "small", "type_word": 0x43,   "flags_bit": 0},  # 'C' with flags bit 0 clear
        {"node": True,  "gate": True,  "id_class": "small", "type_word": 0x43,   "flags_bit": 1},  # the gated 'C' reaching t_c
        {"node": True,  "gate": True,  "id_class": "small", "type_word": 0x4C,   "flags_bit": 1},  # 'L' reaching t_l
        {"node": True,  "gate": True,  "id_class": "small", "type_word": 0xFFFE, "flags_bit": 1},  # an unknown kind word, negative when extended
    ]


def random_case(rng):
    case = {"node": rng.random() < 0.85, "gate": rng.random() < 0.8}
    if rng.random() < 0.6:
        case["id_class"] = "small"
        t = rng.random()
        case["type_word"] = 0x43 if t < 0.4 else 0x4C if t < 0.8 else rng.choice((0xFFFE, rng.randrange(0x10000)))
        case["flags_bit"] = rng.randrange(2)
    else:
        case["id_class"] = rng.choice(("big", "neg"))
        case["type_word"] = rng.randrange(0x10000)
        case["flags_bit"] = rng.randrange(2)
    case["base_zero"] = case["id_class"] == "zero" and rng.random() < 0.7
    return case


MUTATIONS = [
    "line_word_wrong",            # skill_node_id's pushed line is the sibling's 0x4f
    "gate_forwarded_node",        # the gate gets the skill node in EAX, not the unit
    "node_zero_still_gates",      # a null node still runs the gate
    "flags_gets_unit",            # skill_get_flags gets the unit pushed, not the node
    "cast_targets_swapped",       # 'C' and 'L' go to each other's targets
    "literal_zero",               # the dispatched call's literal is 0 (the sibling's), not 1
    "kind_not_sign_extended",     # the kind word is zero-extended, not sign-extended
    "stride_wrong",               # the row stride is 0x240 instead of 0x23c
    "base_offset_wrong",          # the row base comes from [P+0xbac], a word beside the count
    "eax_from_list",              # the id exits keep the list's node answer in EAX
    "flags_bit_ignored",          # a clear flags bit 0 still dispatches 'C'
    "count_field_wrong",          # the bound compares against the huge word at [P+0xbac]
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
    m.call(FUNC, ecx=case["_a"], edx=case["_b"], limit=CALL_LIMIT,
           regs={"ebx": D_EBX, "esi": D_ESI, "edi": D_EDI})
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