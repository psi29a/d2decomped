# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004c0d20 on game.exe 1.14d, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python item_update_apply.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004c0d20

`item_update_apply` (0x4c0d20..0x4c0eb7, RET 4, one stack word read
back at [EBP+8]) applies an item update (items.md "Remaining
UNIT/Item.cpp routines"):

    head         a null EDI block returns at once; else FUN_00629bb0
                 (ESI, 0x14) asks the item-type lookup (0x4c0d23..
                 0x4c0d37)
    type 0x14    the piece takes the gem path: [EDI] must be 4 or the
                 assert chain runs (line 0x30); the id is [ESI+4] when
                 ESI is set and -1 when null; FUN_006335f0(id) gives
                 the record line (0: line 0x32), the dword at line
                 +0xf0 the gem index, FUN_006372c0 the gem row (0: line
                 0x34), FUN_00629a40(EDI, 0) the gem-apply type, then
                 FUN_0065fec0(2, 0, ESI, row, apply) (0x4c0d5a..
                 0x4c0d9e)
    type 0x4a    with 0x14 unanswered, FUN_00629bb0(ESI, 0x4a): a hit
                 runs the rune path, the same shape with lines 0x3a /
                 0x3c / 0x3e and FUN_0065fec0(5, EDI, ESI, row, apply)
                 (0x4c0da0..0x4c0dfe); both misses run
                 FUN_00663cc0(EDI, ESI, 0, 0) (0x4c0e00..0x4c0e06)
    tail         FUN_006280a0(ESI, 0x4000, 0x48, "Item.cpp" at
                 0x6dab78); a nonzero answer returns. A [EDI] of 0
                 takes the recalc path, any other value the last path
                 (0x4c0e0b..0x4c0e27)
    recalc       FUN_0063bef0([EDI+0x60]) and FUN_006235a0(EDI) (0:
                 the last path); a local starts at 1 and drops to 0
                 when the answer differs from ESI and FUN_00629bb0(ESI,
                 0x2d) hits (0x4c0e29..0x4c0e59); then
                 FUN_006280a0(ESI, 0x100, 0x64, str) and, unless that
                 answer is nonzero with the stack word zero,
                 FUN_00627910(EDI, ESI, local) (0x4c0e60..0x4c0e82)
    last         FUN_006280a0(ESI, 0x100, 0x70, str), then the same
                 gate with FUN_00627910(EDI, ESI, 1) (0x4c0e8e..
                 0x4c0eae)

Fixtures per case: the EDI and ESI blocks go in as registers (EDI the
block with its mode word and +0x60, ESI the block with its id at +4
and a decoy at +0), the record-line block carries the gem index at
+0xf0 and a decoy at +0xf4, and the ten callees have scripted answers.
Each callee below this function is hooked as a recorder or a scripted
decider (the assert chain ends the case through the exit hook), so no
game code under it executes. The observables are the call log and
whether the case returned.

The fixed cases take both item-type paths, the set-item fallback, the
six assert lines, a null ESI, the early tail return, the recalc local
through a 0x2d hit and miss, both gate outcomes and the [EDI] values 0
and 5. `--mutation-check` plants one defect per run; a mutant must be
caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C0D20                  # item_update_apply
FN_LOOKUP = 0x629BB0             # FUN_00629bb0, item type, 2 words
FN_LINE = 0x6335F0               # FUN_006335f0, record line, 1 word
FN_GEM = 0x6372C0                # FUN_006372c0, gem row, 1 word
FN_APPLY_TYPE = 0x629A40         # FUN_00629a40, gem-apply type, 2 words
FN_MODS = 0x65FEC0               # FUN_0065fec0, item mods, 5 words
FN_SET = 0x663CC0                # FUN_00663cc0, set lists, 4 words
FN_CHECK = 0x6280A0              # FUN_006280a0, the four-word check
FN_PRIMARY = 0x63BEF0            # FUN_0063bef0, 1 word
FN_CLASS = 0x6235A0              # FUN_006235a0, 1 word
FN_STATS = 0x627910              # FUN_00627910, 3 words
ASSERT_ADDR = 0x408090           # assert_caller_address (cdecl, frame cleans)
FATAL = 0x408A60                 # the fatal report (cdecl, frame cleans)
EXIT = 0x681E09                  # the exit, which does not return
STR = 0x6DAB78                   # the .\UNIT\Item.cpp file string
TAG = 0x6CC837                   # the report tag
L30, L32, L34 = 0x30, 0x32, 0x34         # the gem-path assert lines
L3A, L3C, L3E = 0x3A, 0x3C, 0x3E         # the rune-path assert lines
EXIT_CODE = 0xFFFFFFFF           # PUSH -1 before the exit


class Exited(Exception):
    """The exit hook: the real chain does not return."""


def model(case, mutation=None):
    calls = []
    edi = case["edi_ptr"]
    esi = case["esi_ptr"]
    if not case["esi"]:
        id_val = 0 if mutation == "esr_null_id_zero" else 0xFFFFFFFF
    elif mutation == "id_offset_wrong":
        id_val = case["esi_decoy"]
    else:
        id_val = case["esi_id"]

    def bail(line):
        if mutation == "mode_assert_line_wrong" and line == L30:
            line = 0x31
        if mutation == "assert_line_pathB_wrong" and line == L3A:
            line = 0x3B
        calls.append(("assert", line))
        calls.append(("fatal", TAG, case["fatal_value"]))
        if mutation != "assert_not_called":
            calls.append(("exit", EXIT_CODE))
        return {"returned": mutation == "assert_not_called",
                "calls": list(calls)}

    def done():
        return {"returned": True, "calls": list(calls)}

    def gem_path(line_ok, row_ok, bad_line, kind_word, second):
        calls.append(("6335f0", id_val))
        if not line_ok:
            return bail(bad_line)
        idx = (case["line_decoy"] if mutation == "row_offset_wrong"
               else case["line_idx"])
        calls.append(("6372c0", idx))
        if not row_ok:
            return bail(bad_line + 2)
        calls.append(("629a40", edi, 0))
        apply = 0 if mutation == "gemapply_skipped" else case["apply"]
        calls.append(("65fec0", kind_word, second, esi, case["row"], apply))
        return None

    calls.append(("29bb0", esi, 0x14))
    if case["a14"]:
        if mutation != "mode_assert_skipped" and case["edi_word"] != 4:
            return bail(L30)
        out = gem_path(case["line_ok"], case["row_ok"], L32,
                       5 if mutation == "kind_swapped" else 2, 0)
        if out:
            return out
    else:
        calls.append(("29bb0", esi, 0x4A))
        if case["a4a"]:
            if mutation != "mode_assert_skipped" and case["edi_word"] != 4:
                return bail(L3A)
            out = gem_path(case["line_ok"], case["row_ok"], L3C,
                           2 if mutation == "kind_swapped" else 5,
                           0 if mutation == "apply_arg_zero" else edi)
            if out:
                return out
        elif mutation != "fallback_skipped":
            calls.append(("663cc0", edi, esi, 0, 0))

    if mutation != "tail_first_skipped":
        calls.append(("6280a0", esi, 0x4000, 0x48, STR))
        ans_a = case["ans_a"]
    else:
        ans_a = 0
    if ans_a:
        return done()

    def last_path(flag_val):
        calls.append(("6280a0", esi, 0x100, 0x70, STR))
        if case["ans_c"] and (case["arg"] != 0 if mutation == "b_gate_wrong"
                              else case["arg"] == 0):
            return done()
        calls.append(("627910", edi, esi, flag_val))
        return done()

    recalc = case["edi_word"] == 0
    if mutation == "tail_cmp_always":
        recalc = True
    if recalc:
        calls.append(("63bef0", case["edi60"]))
        calls.append(("6235a0", edi))
        if not case["ans_class"]:
            return last_path(1)
        local = 0 if mutation == "local_init_zero" else 1
        if case["bx"] and case["bx"] != esi:
            if mutation != "local_gate_wrong":
                calls.append(("29bb0", esi, 0x2D))
                if case["a2d"]:
                    local = 0
        calls.append(("6280a0", esi, 0x100,
                      0x65 if mutation == "tail_b_tag_wrong" else 0x64, STR))
        if case["ans_b"] and (case["arg"] != 0 if mutation == "b_gate_wrong"
                              else case["arg"] == 0):
            return done()
        calls.append(("627910", edi, esi, local))
        return done()

    return last_path(0 if mutation == "c_flag_zero" else 1)


MUTATIONS = ("mode_assert_skipped", "mode_assert_line_wrong",
             "assert_line_pathB_wrong", "assert_not_called",
             "esr_null_id_zero", "id_offset_wrong", "row_offset_wrong",
             "kind_swapped", "apply_arg_zero", "gemapply_skipped",
             "fallback_skipped", "tail_first_skipped", "tail_cmp_always",
             "local_init_zero", "local_gate_wrong", "b_gate_wrong",
             "c_flag_zero", "tail_b_tag_wrong")

OBSERVABLES = ("returned", "calls")


class Rig:
    """One emulator; each case builds the EDI and ESI blocks, the record
    line and the scripted answers. The ten callees and the three assert
    helpers are hooked, so no game code below FUN_004c0d20 executes."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.answers = {}
        self.fatal_value = 0
        self.bx = 0
        m = self.machine
        m.hook(FN_LOOKUP, self.on_lookup, 2)
        m.hook(FN_LINE, self.on_line, 1)
        m.hook(FN_GEM, self.on_gem, 1)
        m.hook(FN_APPLY_TYPE, self.on_apply_type, 2)
        m.hook(FN_MODS, self.on_mods, 5)
        m.hook(FN_SET, self.on_set, 4)
        m.hook(FN_CHECK, self.on_check, 4)
        m.hook(FN_PRIMARY, self.on_primary, 1)
        m.hook(FN_CLASS, self.on_class, 1)
        m.hook(FN_STATS, self.on_stats, 3)
        m.hook(ASSERT_ADDR, self.on_assert, 0)
        m.hook(FATAL, self.on_fatal, 0)
        m.hook(EXIT, self.on_exit, 0)

    def on_lookup(self, e):
        kind = e.arg(1)
        self.calls.append(("29bb0", e.arg(0), kind))
        return {0x14: self.answers["a14"], 0x4A: self.answers["a4a"],
                0x2D: self.answers["a2d"]}.get(kind, 0)

    def on_line(self, e):
        self.calls.append(("6335f0", e.arg(0)))
        return self.answers["line_ptr"]

    def on_gem(self, e):
        self.calls.append(("6372c0", e.arg(0)))
        return self.answers["row"]

    def on_apply_type(self, e):
        self.calls.append(("629a40", e.arg(0), e.arg(1)))
        return self.answers["apply"]

    def on_mods(self, e):
        self.calls.append(("65fec0", e.arg(0), e.arg(1), e.arg(2),
                           e.arg(3), e.arg(4)))
        return 0

    def on_set(self, e):
        self.calls.append(("663cc0", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def on_check(self, e):
        size, tag = e.arg(1), e.arg(2)
        self.calls.append(("6280a0", e.arg(0), size, tag, e.arg(3)))
        if size == 0x4000:
            return self.answers["ans_a"]
        if tag == 0x64:
            return self.answers["ans_b"]
        return self.answers["ans_c"]

    def on_primary(self, e):
        self.calls.append(("63bef0", e.arg(0)))
        return self.bx

    def on_class(self, e):
        self.calls.append(("6235a0", e.arg(0)))
        return self.answers["ans_class"]

    def on_stats(self, e):
        self.calls.append(("627910", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return self.fatal_value

    def on_fatal(self, e):
        self.calls.append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def on_exit(self, e):
        self.calls.append(("exit", e.arg(0)))
        raise Exited()

    def setup(self, case):
        m = self.machine
        self.calls = []
        self.answers = {key: case[key] for key in
                        ("a14", "a4a", "a2d", "apply", "ans_a",
                         "ans_b", "ans_c", "ans_class")}
        self.answers["row"] = case["row"] if case["row_ok"] else 0
        self.fatal_value = case["fatal_value"]
        edi = m.alloc(0x80)
        m.w32(edi, case["edi_word"])
        m.w32(edi + 0x60, case["edi60"])
        esi = m.alloc(0x20) if case["esi"] else 0
        if esi:
            m.w32(esi, case["esi_decoy"])
            m.w32(esi + 4, case["esi_id"])
        line = m.alloc(0x100)
        m.w32(line + 0xF0, case["line_idx"])
        m.w32(line + 0xF4, case["line_decoy"])
        self.answers["line_ptr"] = 0 if not case["line_ok"] else line
        if case["bx_mode"] == 0:
            self.bx = 0
        elif case["bx_mode"] == 1:
            self.bx = esi
        else:
            self.bx = (esi or 0) + 0x10000
        return dict(case, edi_ptr=edi, esi_ptr=esi, bx=self.bx)

    def run(self, case):
        m = self.machine
        returned = True
        regs = {"EDI": case["edi_ptr"], "ESI": case["esi_ptr"]}
        try:
            m.call(FUNC, case["arg"], limit=CALL_LIMIT, regs=regs)
        except Exited:
            returned = False
        if returned and m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        return returned

    def observe(self, returned):
        return {"returned": returned, "calls": list(self.calls)}


CALL_LIMIT = 100000


def case(**over):
    base = {"edi_word": 4, "edi60": 0x55AA0000, "esi": 1, "esi_id": 0x1234,
            "esi_decoy": 0x77770000, "arg": 0, "a14": 1, "a4a": 0,
            "a2d": 0, "line_ok": 1, "line_idx": 3, "line_decoy": 9,
            "row_ok": 1, "row": 0x22220000, "apply": 7, "ans_a": 0,
            "ans_b": 0, "ans_c": 0, "ans_class": 0, "bx_mode": 0,
            "fatal_value": 0x32000000}
    base.update(over)
    return base


def fixed_cases():
    """Both item-type paths, the fallback, the six assert lines, a null
    ESI, the early tail return, the recalc local and both gates."""
    return [
        case(),                                   # f1 gem path, tail 0x70
        case(a14=0, a4a=1),                       # f2 rune path
        case(a14=0, a4a=0, edi_word=0, bx_mode=1),  # f3 fallback recalc
        case(a14=0, a4a=0, edi_word=0),           # f4 fallback, class 0
        case(edi_word=7),                         # f5 assert 0x30
        case(line_ok=0),                          # f6 assert 0x32
        case(row_ok=0),                           # f7 assert 0x34
        case(a14=0, a4a=1, line_ok=0),            # f8 assert 0x3c
        case(a14=0, a4a=1, row_ok=0),             # f9 assert 0x3e
        case(esi=0),                              # f10 null ESI, id -1
        case(ans_a=1),                            # f11 early tail return
        case(a14=0, a4a=0, edi_word=0, bx_mode=2,
             ans_class=1, a2d=1),                 # f12 local drops to 0
        case(a14=0, a4a=0, edi_word=0, bx_mode=2,
             ans_class=1, a2d=0, ans_b=1),        # f13 gate: word 0 runs
        case(a14=0, a4a=0, edi_word=0, bx_mode=0,
             ans_class=1),                        # f14 bx 0 skips 0x2d
        case(edi_word=5, ans_c=1, arg=1, a14=0, a4a=0),  # f15 last path gate
        case(a14=0, a4a=0, edi_word=0, bx_mode=2,
             ans_class=1, a2d=1, ans_b=1, arg=1),  # f16 recalc gate runs
        case(a14=0, a4a=0, edi_word=5),           # f17 [EDI] 5, last path
        case(a14=0, a4a=1, edi_word=9),           # f18 assert 0x3a
    ]


def random_case(rng):
    return case(
        edi_word=rng.choice([0, 4, 4, 4, 7, 9, 0x20]),
        edi60=rng.getrandbits(32),
        esi=rng.randrange(2),
        esi_id=rng.getrandbits(32),
        esi_decoy=rng.getrandbits(32),
        arg=rng.randrange(2),
        a14=rng.randrange(2),
        a4a=rng.randrange(2),
        a2d=rng.randrange(2),
        line_ok=rng.randrange(4) != 0,
        line_idx=rng.getrandbits(8),
        line_decoy=rng.getrandbits(32),
        row_ok=rng.randrange(4) != 0,
        row=0x20000000 + rng.getrandbits(24),
        apply=rng.getrandbits(32),
        ans_a=rng.randrange(2),
        ans_b=rng.randrange(2),
        ans_c=rng.randrange(2),
        ans_class=rng.randrange(2),
        bx_mode=rng.randrange(3),
        fatal_value=rng.getrandbits(32),
    )


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case_spec in enumerate(cases):
        enriched = rig.setup(case_spec)
        returned = rig.run(enriched)
        got = rig.observe(returned)
        want = model(enriched, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={case_spec!r} "
                        f"{name}: got={brief(got[name])} "
                        f"want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} item_update_apply")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()