# SPDX-License-Identifier: GPL-3.0-or-later
r"""unit_shadow_layer_count against game.exe (FUN_004dbd30).

    cd tools/emu && .venv/bin/python unit_shadow_layer_count.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dbd30

FUN_004dbd30 (0x4dbd30..0x4dbe18, the unit in ECX and the layer list in EDX
plus four stack words, RET 0x10) counts how many of a unit's layers built a
cel: lighting.md:584 lists it as "how many of a unit's layers have a cel, for
the shadow draw to go on", and both callers (FUN_00471bd0 at 0x471e08,
FUN_00471620 at 0x471953; XrefsTo 2026-12-27) pass a zeroed word as the max
out-pointer. It reads the layer count from the byte at [EDX], walks the layer
type bytes at stack word 1, and for each byte below 0x10 (a byte at or above
is fatal on line 0x59d) zeroes a 0x48-byte struct, sets its +0 to stack word
4, its +5 to the layer byte, its +0x34 to 0 and its +0x40 to stack word 3,
then runs cof_build_params (FUN_004db7b0, names.tsv 004dbb80) on it with an
item-class out pointer pushed just past the struct and the unit in EDX, -1
in EAX. A zero answer skips the layer; so does a zero
answer from the cel parse FUN_006001f0(struct, 0, 1), and so does a zero word
at struct +0x3c afterwards. Otherwise it takes the offset_y getter
FUN_00601950 on that word minus FUN_0045afd0() plus FUN_006206b0(unit) and,
when the signed sum beats the word at stack word 2, stores it there; each
surviving layer adds one to the answer. The count comes back in EAX with
ESI/EDI/EBX restored on every path.

## Oracle

The stock code runs with its five helpers and the fatal triple hooked as
scripted black boxes: each hook logs its registers or stack words and answers
a planned value, and the parse hook writes a planned word into struct +0x3c so
the offset_y read is observable. A pure Python model recomputes the event log,
EAX (the count), the final max word, the ESI/EDI/EBX sentinels and ESP; the
fatal cases expect the assert line word and no return. Fixed cases cover the
empty list, each skip stage, a negative sum against a positive max word,
several layers mixing skips with hits, the 0x0f/0x10 boundary and a fatal
mid-walk; ten model-only mutants diverge on those fixed cases, so each is
caught at `--mutation-check`'s default count and at `--count 1`.
"""
import argparse
import hashlib
import random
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
FUNC = 0x4DBD30              # unit_shadow_layer_count: ECX the unit, EDX the list, RET 0x10
COF_F = 0x4DB7B0             # cof_build_params (names.tsv); RET 4: the item-class out pointer
PARSE_F = 0x6001F0           # the cel parse, three stack words (cited_core.py)
OFFY_F = 0x601950            # the cel's offset_y getter, RET 4 (cels.md:15)
SUBY_F = 0x45AFD0            # the view's sub-y helper, plain RET (cursor_perspective_adjust.py)
POSY_F = 0x6206B0            # the unit's screen y getter, RET 4 (automap.md:91)
LINE_NO = 0x408090           # the assert line in, site dword out (belt_record_copy.py)
REPORT = 0x408A60            # the reporter; the caller's ADD ESP does the cleanup
FATAL_EXIT = 0x681E09        # exit(-1)
FATAL_LINE = 0x59D           # the line word pushed at 0x4dbdfa
D_ESI, D_EBX, D_EDI = 0xC1E51DE5, 0xB3E8C0DE, 0xD1DA24D0
CALL_LIMIT = 5000            # the stub slots cost instructions; a run never loops


class FatalStop(Exception):
    """Raised inside the exit(-1) hook, which the real code does not pass."""


def signed32(value):
    """The word as a signed int, the way x86 compares it."""
    return value - (1 << 32) if value >= (1 << 31) else value


class Rig:
    """One emulator running the layer scan with its helpers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.plan = None       # the current case's scripted answers and pointers
        self.layer_base = machine.alloc(64)
        self.list_word = machine.alloc(1 + 64)
        self.max_word = machine.alloc(4)
        machine.hook(COF_F, self.on_cof, 1)
        machine.hook(PARSE_F, self.on_parse, 3)
        machine.hook(OFFY_F, self.on_offy, 1)
        machine.hook(SUBY_F, self.on_suby, 0)
        machine.hook(POSY_F, self.on_posy, 1)
        machine.hook(LINE_NO, self.on_line, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 1)

    def prepare(self, case):
        """Plant the layer list and the max word; the blocks are reused across runs."""
        machine = self.machine
        machine.w32(self.max_word, case["max_initial"])
        machine.mu.mem_write(self.list_word, bytes((len(case["layers"]),)))
        for index, kind in enumerate(case["layers"]):
            machine.mu.mem_write(self.layer_base + index, bytes((kind & 0xFF,)))

    def run_case(self, case):
        """Call once on the planted state and read the post-run facts."""
        machine = self.machine
        self.events = []
        self.plan = dict(case, cof_answers=list(case["cof_answers"]),
                         parse_answers=list(case["parse_answers"]),
                         offy_answers=list(case["offy_answers"]))
        fatal = False
        try:
            answer = machine.call(FUNC, self.layer_base, self.max_word,
                                  case["word3"], case["word4"], limit=CALL_LIMIT,
                                  ecx=case["unit"], edx=self.list_word,
                                  regs={"esi": D_ESI, "ebx": D_EBX, "edi": D_EDI})
        except FatalStop:
            fatal = True
            answer = None
        if not fatal and machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        result = {"events": tuple(self.events), "fatal": fatal, "max_word": machine.r32(self.max_word)}
        if not fatal:
            result.update(eax=answer,
                          esi=machine.mu.reg_read(UC_X86_REG_ESI),
                          ebx=machine.mu.reg_read(UC_X86_REG_EBX),
                          edi=machine.mu.reg_read(UC_X86_REG_EDI),
                          esp=machine.mu.reg_read(UC_X86_REG_ESP))
        return result

    def on_cof(self, current):
        """cof_build_params: ECX the struct, EDX the unit, EAX the -1 mode override."""
        base = current.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("cof", current.mu.reg_read(UC_X86_REG_EDX),
                            current.mu.reg_read(UC_X86_REG_EAX),
                            current.r32(base), current.mu.mem_read(base + 5, 1)[0],
                            current.r32(base + 0x40)))
        answers = self.plan["cof_answers"]
        return answers.pop(0) if answers else self.plan["cof_default"]

    def on_parse(self, current):
        """The cel parse: the struct pointer plus the constants 0 and 1."""
        base = current.arg(0)
        self.events.append(("parse", current.r32(base),
                            current.mu.mem_read(base + 5, 1)[0],
                            current.arg(1), current.arg(2)))
        answers = self.plan["parse_answers"]
        answer = answers.pop(0) if answers else self.plan["parse_default"]
        if answer:
            current.w32(base + 0x3C, self.plan["cell_word"])
        return answer

    def on_offy(self, current):
        """The offset_y getter: its word is the struct's +0x3c."""
        self.events.append(("offy", current.arg(0)))
        answers = self.plan["offy_answers"]
        return answers.pop(0) if answers else self.plan["offy_default"]

    def on_suby(self, current):
        """The view's sub-y helper."""
        self.events.append(("suby",))
        return self.plan["suby_answer"]

    def on_posy(self, current):
        """The screen y getter: its stack word is the incoming ECX."""
        self.events.append(("posy", current.arg(0)))
        return self.plan["posy_answer"]

    def on_line(self, current):
        """The assert line number of the fatal path."""
        self.events.append(("line", current.arg(0)))
        return 0

    def on_report(self, current):
        """The reporter; its words stay for the caller's ADD ESP, 0xc."""
        self.events.append(("report",))
        return 0

    def on_exit(self, current):
        """exit(-1): no code after it runs."""
        raise FatalStop


def model(case, mutation=None):
    """What the real function must do on this case's planted inputs (or a mutant's wrong logic)."""
    events = []
    count = 0
    max_word = case["max_initial"] & 0xFFFFFFFF   # one representation: the word in memory
    cof_answers = list(case["cof_answers"])
    parse_answers = list(case["parse_answers"])
    offy_answers = list(case["offy_answers"])
    for kind in case["layers"]:
        if kind >= 0x10:
            if mutation == "fatal_passes":
                continue
            events.append(("line", FATAL_LINE))
            events.append(("report",))
            return {"events": tuple(events), "fatal": True}
        cof_word4 = case["word3"] if mutation == "struct_args_swapped" else case["word4"]
        cof_word3 = case["word4"] if mutation == "struct_args_swapped" else case["word3"]
        mode = 0 if mutation == "cof_mode_zero" else 0xFFFFFFFF
        events.append(("cof", case["unit"], mode, cof_word4, kind, cof_word3))
        cof_answer = cof_answers.pop(0) if cof_answers else case["cof_default"]
        if not cof_answer:
            continue
        flags = (1, 0) if mutation == "parse_flags_swapped" else (0, 1)
        events.append(("parse", cof_word4, kind, *flags))
        parse_answer = parse_answers.pop(0) if parse_answers else case["parse_default"]
        if not parse_answer:
            if mutation == "skip_counts_anyway":
                count += 1
            continue
        cell_word = case["cell_word"]
        if not cell_word and mutation == "cell_zero_ignored":
            cell_word = 1
        if not cell_word:
            continue
        offy_arg = 0 if mutation == "offy_arg_wrong" else cell_word
        events.append(("offy", offy_arg))
        offy = offy_answers.pop(0) if offy_answers else case["offy_default"]
        events.append(("suby",))
        suby = case["suby_answer"]
        posy_unit = 0 if mutation == "posy_unit_wrong" else case["unit"]
        events.append(("posy", posy_unit))
        candidate = (case["posy_answer"] + offy - suby) & 0xFFFFFFFF
        if mutation == "max_unsigned":
            beats = candidate > max_word
        else:
            beats = signed32(candidate) > signed32(max_word)
        if beats:
            max_word = candidate
        if mutation != "count_never_hits":
            count += 1
    return {"events": tuple(events), "fatal": False, "eax": count, "max_word": max_word}


def fixed_cases():
    def case(name, **over):
        base = dict(name=name, unit=0x55000001, layers=(), word3=0x77000003,
                    word4=0x88000004, max_initial=0, cell_word=0x99000009,
                    cof_default=0, parse_default=0, offy_default=0,
                    suby_answer=0, posy_answer=0,
                    cof_answers=[], parse_answers=[], offy_answers=[])
        base.update(over)
        return base

    return [
        case("empty_list"),
        case("cof_fails", layers=(3,), cof_default=0),
        case("parse_fails", layers=(3, 4), cof_default=1, parse_default=0),
        case("cell_zero", layers=(5,), cof_default=1, parse_default=1, cell_word=0),
        case("one_hit_raises_max", layers=(2,), cof_default=1, parse_default=1,
             offy_answers=(6,), suby_answer=1, posy_answer=10),
        case("max_not_raised", layers=(2,), cof_default=1, parse_default=1,
             max_initial=100, offy_answers=(6,), suby_answer=1, posy_answer=10),
        case("negative_sum", layers=(2,), cof_default=1, parse_default=1,
             max_initial=2, offy_answers=(-8,), suby_answer=4, posy_answer=1),
        case("boundary_fifteen_passes", layers=(0x0F,), cof_default=1, parse_default=1,
             offy_answers=(1,), suby_answer=0, posy_answer=2),
        case("mixed_walk", layers=(1, 2, 3), word3=0x11, word4=0x22,
             cof_answers=(1, 0, 1), parse_answers=(1, 1, 1),
             offy_answers=(5, 6), suby_answer=2, posy_answer=20, max_initial=-50),
        case("fatal_first", layers=(0x10, 3)),
        case("fatal_mid_walk", layers=(3, 4, 0x11), cof_default=1, parse_default=1,
             offy_answers=(7,), suby_answer=0, posy_answer=8),
    ]


def random_case(rng):
    kinds = [rng.randrange(0x10) for _ in range(rng.randrange(6))]
    if rng.random() < 0.25:
        kinds.append(rng.choice((0x10, 0x11, 0xFF)))
    kinds.extend(rng.randrange(0x10) for _ in range(rng.randrange(3)))
    rng.shuffle(kinds)
    return dict(name="random", unit=rng.randrange(1 << 32), layers=tuple(kinds),
                word3=rng.choice((0, 1, 0x77000003, rng.randrange(1 << 32))),
                word4=rng.choice((0, 1, 0x88000004, rng.randrange(1 << 32))),
                max_initial=rng.choice((0, -1, -50, 7, 0x7FFFFFFF, rng.randrange(1 << 32))),
                cell_word=rng.choice((0, 1, 0x99000009, rng.randrange(1 << 32))),
                cof_default=rng.choice((0, 1)), parse_default=rng.choice((0, 1)),
                offy_default=rng.choice((-4, 0, 6, rng.randrange(1 << 32))),
                suby_answer=rng.choice((-2, 0, 1, rng.randrange(1 << 32))),
                posy_answer=rng.choice((-9, 0, 10, rng.randrange(1 << 32))),
                cof_answers=[rng.choice((0, 1)) for _ in range(rng.randrange(4))],
                parse_answers=[rng.choice((0, 1)) for _ in range(rng.randrange(4))],
                offy_answers=[rng.choice((-4, 6, rng.randrange(1 << 32))) for _ in range(rng.randrange(4))])


MUTATIONS = [
    "fatal_passes",           # a layer byte at or above 0x10 is skipped instead of fatal
    "cof_mode_zero",          # cof_build_params is expected to get mode 0 instead of -1
    "struct_args_swapped",    # the two pass-through words swap places in the struct
    "skip_counts_anyway",     # a layer whose parse fails still counts
    "cell_zero_ignored",      # a zero cell word still takes the offset_y read and counts
    "offy_arg_wrong",         # the offset_y getter is expected to read 0 instead of the cell word
    "posy_unit_wrong",        # the screen y getter is expected to get 0 instead of the unit
    "max_unsigned",           # the max comparison is unsigned: a negative sum beats a small positive one
    "count_never_hits",       # a surviving layer updates the max but does not count
    "parse_flags_swapped",    # the cel parse is expected to get 1, 0 instead of 0, 1
]

FRAME = emu.STACK + emu.STACK_SIZE - 0x1000


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases; returns the first difference or None."""
    rng = random.Random(seed)
    cases = list(FIXED)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        rig.prepare(case)
        want_model = model(case, mutation)
        got = rig.run_case(case)
        if got["events"] != want_model["events"]:
            return (f"case {number} ({case['name']}): events\n"
                    f"  got      {got['events']!r}\n  expected {want_model['events']!r}")
        if got["fatal"] != want_model["fatal"]:
            return f"case {number} ({case['name']}): fatal {got['fatal']}, expected {want_model['fatal']}"
        if not want_model["fatal"]:
            if got["eax"] != want_model["eax"]:
                return (f"case {number} ({case['name']}): EAX {got['eax']:#x}, "
                        f"expected {want_model['eax']:#x}")
            if got["max_word"] != want_model["max_word"]:
                return (f"case {number} ({case['name']}): max word {got['max_word']:#x}, "
                        f"expected {want_model['max_word']:#x}")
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