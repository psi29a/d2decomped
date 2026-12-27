# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004431b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chatdlg_maxplayer_box_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004431b0

`chatdlg_maxplayer_box_set` loads the registry's Diablo II\\MAX_PLAYER and
puts it as text into the max-players edit box (0x4431b0..0x44321f, no
arguments, plain RET; chatdlg.md: DAT_00798c38 takes 1..8, a missing value
is stored as 4):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x8
    PUSH &[EBP-0x8] ; PUSH 0 ; PUSH 0x6d57c0 ; PUSH 0x6cc8b8
    MOV dword ptr [EBP-0x8],0x4             ; the output slot is preset to 4
    CALL FUN_00414f10                       ; registry read, ret 0x10:
                                            ; ("Diablo II", "MAX_PLAYER", 0, &slot)
    TEST EAX,EAX ; JNZ 0x4431ea             ; only when the read returned 0:
      MOV ECX,[EBP-0x8] ; PUSH ECX ; PUSH EAX(0) ; PUSH 0x6d57c0 ; PUSH 0x6cc8b8
      CALL FUN_004150e0                     ; registry write, ret 0x10:
                                            ; ("Diablo II", "MAX_PLAYER", 0, value);
                                            ; its answer is not read afterwards
    MOV EAX,[EBP-0x8] ; CMP EAX,9 ; MOV word ptr [EBP-0x4],0x34 ("4\\0")
    JGE end ; TEST EAX,EAX ; JLE end        ; only 1..8 (signed) goes on
      PUSH EAX ; LEA EDX,[EBP-0x4] ; PUSH 0x6d57bc ; PUSH EDX
      CALL 0x6823fd                         ; the "%d" formatter; cdecl: the
                                            ; caller cleans up (ADD ESP,0xc)
      MOV ECX,dword ptr [0x00798c38]        ; the max-players box
      LEA EDX,[EBP-0x4]
      CALL FUN_004ffe10                     ; editbox_set_narrowA (names.tsv):
                                            ; ECX the box, EDX the text, plain RET
    end: MOV ESP,EBP ; POP EBP ; RET

The strings are read from the exe: 0x6cc8b8 "Diablo II", 0x6d57c0
"MAX_PLAYER", 0x6d57bc "%d". The registry pair ends in `ret 0x10` (measured
exits 0x414f74 and 0x414ff6 for FUN_00414f10, 0x415117 and 0x415130 for
FUN_004150e0); the formatter at 0x6823fd is the cdecl one whose callers
clean up (loader_slot_strings.md quotes it as a sprintf-style writer), and
FUN_004ffe10 is editbox_set_narrowA, plain RET at 0x4ffe4e. Sole caller
FUN_00445ff0 at 0x44642b; out-of-scope.tsv line 214 lists it under
Battle.net (chatdlg.md) and the entry is noted as for H306 and H308.

The oracle hooks all four callees and records what each was handed: the two
registry word sets (both strings dereferenced), the formatter's arguments
with its format string, and the box pointer with its text; it also pre-fills
the eight frame bytes under [EBP-8] so a skipped store stays visible. The
observables are the ordered call log, those eight bytes afterwards (the
output slot, the buffer word and the untouched fill) and the returned EAX -
which on a skipped range check still holds the stored word, and otherwise
is editbox_set_narrowA's answer.

The fixed cases cover a stored value in range, the missing read (default 4
written back and formatted), zero, nine, a negative word, a failing write
whose result the function never reads, and both bounds in range; every
mutant is caught by a fixed case, so `--count 1` proves the same as the
full run. The mutants: read_arguments_swapped, read_flags_one,
missing_value_not_written, write_type_is_one, preset_is_zero,
default_written_as_eight, write_failure_skips_the_box, zero_included,
nine_included, format_pads_to_two_digits, format_uses_preinit_four,
editbox_registers_swapped, box_pointer_from_level_global.

`d2d` has no port of this yet (0 porté).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4431B0                  # chatdlg_maxplayer_box_set
REG_READ = 0x414F10              # registry read, ret 0x10
REG_WRITE = 0x4150E0             # registry write, ret 0x10
FORMAT_INT = 0x6823FD            # the "%d" formatter, cdecl (caller cleans)
EDITBOX_SET_NARROW = 0x4FFE10    # editbox_set_narrowA: ECX box, EDX text
ROOT = 0x6CC8B8                  # "Diablo II"
NAME = 0x6D57C0                  # "MAX_PLAYER"
FORMAT = 0x6D57BC                # "%d"
BOX_GLOBAL = 0x798C38            # the max-players box (chatdlg.md)
LEVEL_GLOBAL = 0x798C3C          # the level-difference box beside it
DEFAULT = 4                      # preset and default written when missing
FRAME_FILL = bytes(range(0xF0, 0xF8))   # pre-fill under the frame locals
CALL_LIMIT = 100000

STRINGS = {ROOT: "Diablo II", NAME: "MAX_PLAYER", FORMAT: "%d"}


def signed_word(word):
    return word - 0x100000000 if word >= 0x80000000 else word


class Rig:
    """One emulator; each case presets the two box globals, and the four
    hooks record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.spec = None
        m = self.machine
        m.hook(REG_READ, self.on_read, 4)
        m.hook(REG_WRITE, self.on_write, 4)
        m.hook(FORMAT_INT, self.on_format, 0)
        m.hook(EDITBOX_SET_NARROW, self.on_set_text, 0)

    def on_read(self, c):
        root, name, flags, out = c.arg(0), c.arg(1), c.arg(2), c.arg(3)
        self.calls.append(("registry_read", root, name, flags, out,
                           c.cstr(root), c.cstr(name)))
        if self.spec["read_ret"]:
            c.w32(out, self.spec["stored"] & 0xFFFFFFFF)
        return self.spec["read_ret"]

    def on_write(self, c):
        root, name, kind, value = c.arg(0), c.arg(1), c.arg(2), c.arg(3)
        self.calls.append(("registry_write", root, name, kind, value,
                           c.cstr(root), c.cstr(name)))
        return self.spec["write_ret"]

    def on_format(self, c):
        dst, fmt, value = c.arg(0), c.arg(1), c.arg(2)
        text = f"{signed_word(value)}".encode("ascii")
        self.calls.append(("format_int", dst, fmt, value, c.cstr(fmt)))
        c.mu.mem_write(dst, text + b"\x00")   # what "%d" writes; the answer is unused
        return len(text)

    def on_set_text(self, c):
        self.calls.append(("editbox_set_narrowA",
                           c.mu.reg_read(UC_X86_REG_ECX),
                           c.cstr(c.mu.reg_read(UC_X86_REG_EDX))))
        return self.spec["set_ret"]

    def setup(self, spec):
        """Materialize the case: fill the frame locals with known bytes and
        point both box globals at fresh zeroed buffers."""
        m = self.machine
        self.calls = []
        m.mu.mem_write(emu.STACK + emu.STACK_SIZE - 0x1000 - 16, FRAME_FILL)
        box = m.alloc(16)
        level_box = m.alloc(16)
        m.w32(BOX_GLOBAL, box)
        m.w32(LEVEL_GLOBAL, level_box)
        self.spec = dict(spec, box=box, level_box=level_box)
        return self.spec

    def run(self):
        m = self.machine
        answer = m.call(FUNC, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        self.answer = answer

    def observe(self):
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        return {"calls": list(self.calls),
                "frame_tail": self.machine.read(base - 16, 8),
                "state": (self.answer,)}


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    frame = base - 8                          # EBP once PUSH EBP has run
    out_slot = frame - 8                      # [EBP-0x8]: the stored word's home
    buf = frame - 4                           # [EBP-0x4]: "4", then "%d"'s text

    calls = []
    preset = DEFAULT
    if mutation == "preset_is_zero":
        preset = 0
    elif mutation == "default_written_as_eight":
        preset = 8
    out_word = preset & 0xFFFFFFFF

    root = NAME if mutation == "read_arguments_swapped" else ROOT
    name = ROOT if mutation == "read_arguments_swapped" else NAME
    flags = 1 if mutation == "read_flags_one" else 0
    calls.append(("registry_read", root, name, flags, out_slot,
                  STRINGS[root], STRINGS[name]))

    wrote = False
    if case["read_ret"]:
        out_word = case["stored"] & 0xFFFFFFFF
    elif mutation != "missing_value_not_written":
        kind = 1 if mutation == "write_type_is_one" else 0
        calls.append(("registry_write", ROOT, NAME, kind, out_word,
                      STRINGS[ROOT], STRINGS[NAME]))
        wrote = True

    stopped_early = (mutation == "write_failure_skips_the_box" and wrote
                     and case["write_ret"] == 0)
    signed_value = signed_word(out_word)
    low_ok = signed_value >= 0 if mutation == "zero_included" else signed_value > 0
    high_limit = 10 if mutation == "nine_included" else 9
    in_range = low_ok and signed_value < high_limit

    if in_range and not stopped_early:
        if mutation == "format_uses_preinit_four":
            text, tail_word = "4", b"4\x00"   # the pre-init word, never formatted
        else:
            text = (f"{signed_value:02d}"
                    if mutation == "format_pads_to_two_digits"
                    else str(signed_value))
            calls.append(("format_int", buf, FORMAT, out_word, STRINGS[FORMAT]))
            tail_word = (text + "\x00").encode("ascii")[:2]
        box = case["level_box"] if mutation == "box_pointer_from_level_global" else case["box"]
        if mutation == "editbox_registers_swapped":
            calls.append(("editbox_set_narrowA", buf, ""))   # cstr of the zeroed box buffer
        else:
            calls.append(("editbox_set_narrowA", box, text))
        state = (case["set_ret"],)           # editbox_set_narrowA's answer
    elif stopped_early:
        tail_word = FRAME_FILL[4:6]          # the pre-init word never ran
        state = (case["write_ret"],)         # the writer's answer is what EAX holds
    else:
        tail_word = b"4\x00"                 # the pre-init word, box untouched
        state = (out_word,)                  # EAX still holds [EBP-0x8]

    return {"calls": calls,
            "frame_tail": out_word.to_bytes(4, "little") + tail_word + FRAME_FILL[6:8],
            "state": state}


MUTATIONS = ("read_arguments_swapped", "read_flags_one",
             "missing_value_not_written", "write_type_is_one",
             "preset_is_zero", "default_written_as_eight",
             "write_failure_skips_the_box", "zero_included", "nine_included",
             "format_pads_to_two_digits", "format_uses_preinit_four",
             "editbox_registers_swapped", "box_pointer_from_level_global")

OBSERVABLES = ("calls", "frame_tail", "state")


def case(read_ret=1, stored=7, write_ret=1, set_ret=0x5A5A):
    return {"read_ret": read_ret, "stored": stored, "write_ret": write_ret,
            "set_ret": set_ret}


def fixed_cases():
    """A stored value in range; the missing read (default 4 written back and
    formatted); zero below the range; nine above it; a negative word; a
    failing writer whose result stays unused; both bounds in range."""
    return [
        case(),                                        # stored 7, in range
        case(read_ret=0),                              # missing: write 4, box "4"
        case(stored=0),                                # zero: below 1..8
        case(stored=9),                                # nine: above 1..8
        case(stored=-1),                               # a negative word
        case(read_ret=0, write_ret=0),                 # writer fails, unused
        case(stored=8),                                # upper bound in range
        case(stored=1),                                # lower bound in range
    ]


def random_case(rng):
    """A read that succeeds with a stored word around and past the bounds or
    fails; a writer answer of either kind; an arbitrary box answer."""
    read_ret = rng.choice((1, 1, 1, 0))
    stored = rng.choice((-16, -3, -1, 0, 1, 2, 7, 8, 9, 10, 99,
                         0x7FFFFFFF, 0x80000000, 0xFFFFFFFE))
    return case(read_ret=read_ret, stored=stored,
                write_ret=rng.choice((0, 1, 1)),
                set_ret=rng.getrandbits(32) & 0xFFFFFFFF)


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
    for number, spec in enumerate(cases):
        try:
            filled = rig.setup(spec)
            rig.run()
            got = rig.observe()
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(filled, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} chatdlg_maxplayer_box_set")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()