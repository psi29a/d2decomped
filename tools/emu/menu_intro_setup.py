# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00433640 (menu_intro_setup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python menu_intro_setup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00433640

FUN_00433640 takes no argument and a plain RET returns what FUN_0042fb20
(title_screen_build) returned. It calls FUN_004317d0 (the enumeration helper
cinematic_play calls too), then FUN_0040eb10, a stub that answers 0 in this
build (XOR EAX,EAX; RET). With 0 back it copies the inline string at
0x6d421c ("640x292") into a stack pair and keeps mode 0; with a non-zero
answer it copies the string at 0x6d4214 ("640x146") and takes mode 2. EDI
points at the pair, EBX is 0x6d48b4 (the format "%s\\video\\%s\\d2intro%s.bik")
and ESI a 0x110-byte stack buffer when it calls FUN_0042fd10 (the localized
video path fallback, language.md "Videos"). Then FUN_004f5d90
(d2d_renderer_cutscene_setup, stdcall RET 0xc) gets that buffer, the mode and
0, and FUN_0042fb20 runs last. Caller FUN_00435230 (0x4352dd).

The oracle hooks the five calls and the model, from the case inputs (the
stub's answer, the two strings, the build's answer), predicts the call order,
the format pointer, the copied string, the mode and third argument of the
cutscene setup, that the setup's path argument is the buffer the fallback
filled (the hook plants a marker there), and the return.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x433640               # menu_intro_setup itself
ENUM = 0x4317d0               # the enumeration helper, called first (cinematic_play uses it too)
EB10 = 0x40eb10               # the stub: XOR EAX,EAX; RET in this build
PATH_FALLBACK = 0x42fd10      # the localized video path (language.md); EDI the string, EBX the format, ESI the buffer
CUTSCENE_SETUP = 0x4f5d90     # d2d_renderer_cutscene_setup, stdcall RET 0xc (video-drivers.md)
TITLE_BUILD = 0x42fb20        # title_screen_build; its answer is the return
RES_WIDE = 0x6d4214           # the inline string "640x146", copied when EB10 answers non-zero
RES_CLASSIC = 0x6d421c        # the inline string "640x292", copied when EB10 answers 0
FMT = 0x6d48b4                # "%s\video\%s\d2intro%s.bik"
MARKER = b"PATHMARK"          # what the path hook plants in the buffer
LIMIT = 2000
DEFAULT_WIDE = b"640x146"
DEFAULT_CLASSIC = b"640x292"


class Rig:
    """One case: the five call hooks, recording into self.calls."""

    def __init__(self, machine, case):
        self.calls = []
        self.case = case
        machine.hook(ENUM, self.on_enum, 0)
        machine.hook(EB10, self.on_eb10, 0)
        machine.hook(PATH_FALLBACK, self.on_path, 0)
        machine.hook(CUTSCENE_SETUP, self.on_setup, 3)   # stdcall RET 0xc: three arguments
        machine.hook(TITLE_BUILD, self.on_build, 0)

    def reset(self, case):
        self.calls = []
        self.case = case

    def on_enum(self, e):
        self.calls.append([ENUM])
        return 0

    def on_eb10(self, e):
        self.calls.append([EB10])
        return self.case["eb10_ret"]

    def on_path(self, e):
        fmt = e.mu.reg_read(UC_X86_REG_EBX)
        out = e.mu.reg_read(UC_X86_REG_ESI)
        res = e.mu.reg_read(UC_X86_REG_EDI)
        e.mu.mem_write(out, MARKER)
        self.calls.append([PATH_FALLBACK, fmt, out, res])
        return 1

    def on_setup(self, e):
        self.calls.append([CUTSCENE_SETUP, e.arg(0), e.arg(1), e.arg(2)])
        return 0

    def on_build(self, e):
        self.calls.append([TITLE_BUILD])
        return self.case["build_ret"]


def build_case(machine, case):
    """Write the two resolution strings over the image's own."""
    for value in (case["res_wide"], case["res_classic"]):
        if len(value) > 7:
            raise SystemExit("the resolution strings fit 8 bytes with the NUL")
    machine.mu.mem_write(RES_WIDE, case["res_wide"].ljust(8, b"\0"))
    machine.mu.mem_write(RES_CLASSIC, case["res_classic"].ljust(8, b"\0"))


def predict(case, bend=None):
    """The expected order, pointers, strings, mode, third argument, buffer flow and return.

    ``bend`` distorts the model; each bend must diverge somewhere.
    """
    wide = case["eb10_ret"] != 0
    if bend == "eb10_result_ignored":
        wide = False
    res = case["res_wide"] if wide else case["res_classic"]
    if bend == "res_strings_swapped":
        res = case["res_classic"] if wide else case["res_wide"]
    mode = 2 if wide else 0
    if bend == "wide_mode_is_one" and wide:
        mode = 1
    if bend == "classic_mode_is_two" and not wide:
        mode = 2
    if bend == "setup_mode_arg_zero":
        mode = 0
    order = [ENUM, EB10, PATH_FALLBACK, CUTSCENE_SETUP, TITLE_BUILD]
    if bend == "path_before_eb10":
        order = [ENUM, PATH_FALLBACK, EB10, CUTSCENE_SETUP, TITLE_BUILD]
    if bend == "enum_skipped":
        order = order[1:]
    if bend == "setup_skipped":
        order = [one for one in order if one != CUTSCENE_SETUP]
    if bend == "build_skipped":
        order = [one for one in order if one != TITLE_BUILD]
    third = 1 if bend == "setup_third_arg_one" else 0
    fmt = RES_WIDE if bend == "fmt_is_res_wide" else FMT
    buffer_flow = bend != "buffer_not_forwarded"
    ret = case["build_ret"]
    if bend == "return_from_path":
        ret = 1
    return {"order": order, "fmt": fmt, "res": res, "mode": mode, "third": third,
            "buffer_flow": buffer_flow, "ret": ret}


MUTATIONS = {
    "eb10_result_ignored": "the model takes the classic branch whatever the stub answered",
    "res_strings_swapped": "the branches copy each other's string",
    "wide_mode_is_one": "the non-zero branch passes mode 1",
    "classic_mode_is_two": "the zero branch passes mode 2",
    "setup_mode_arg_zero": "the cutscene setup's mode argument is 0 in both branches",
    "setup_third_arg_one": "the cutscene setup's third argument is 1",
    "path_before_eb10": "the path fallback runs before the stub call",
    "enum_skipped": "the enumeration helper is not called",
    "setup_skipped": "the cutscene setup is not called",
    "build_skipped": "title_screen_build is not called",
    "buffer_not_forwarded": "the setup's path argument is a buffer other than the fallback's",
    "return_from_path": "the return is the path fallback's 1, not title_screen_build's answer",
    "fmt_is_res_wide": "the format pointer is 0x6d4214 instead of 0x6d48b4",
}


STRINGS = [DEFAULT_WIDE, DEFAULT_CLASSIC, b"640x480", b"800x600", b"", b"A1", b"z"]


def make_case(rng):
    return {
        "eb10_ret": rng.choice([0, 0, 1, rng.randrange(1, 0x10000)]),
        "res_wide": rng.choice(STRINGS),
        "res_classic": rng.choice(STRINGS),
        "build_ret": rng.choice([0, 1, rng.randrange(0, 0x100000000)]),
    }


FIXED_CASES = [
    # the stub answers 0: the classic string "640x292", mode 0
    {"eb10_ret": 0, "res_wide": DEFAULT_WIDE, "res_classic": DEFAULT_CLASSIC, "build_ret": 0x2AB},
    # the stub answers 1: the wide string "640x146", mode 2
    {"eb10_ret": 1, "res_wide": DEFAULT_WIDE, "res_classic": DEFAULT_CLASSIC, "build_ret": 0},
    # a wide non-zero answer: the same branch, mode 2
    {"eb10_ret": 0xDEADBEEF, "res_wide": DEFAULT_WIDE, "res_classic": DEFAULT_CLASSIC, "build_ret": 7},
    # custom strings, non-zero answer: the wide one is copied
    {"eb10_ret": 3, "res_wide": b"640x480", "res_classic": b"800x600", "build_ret": 0x11},
    # custom strings, zero answer: the classic one is copied
    {"eb10_ret": 0, "res_wide": b"640x480", "res_classic": b"800x600", "build_ret": 0x22},
    # the wide string is empty: the fallback gets an empty string
    {"eb10_ret": 9, "res_wide": b"", "res_classic": DEFAULT_CLASSIC, "build_ret": 0},
    # the classic string is empty
    {"eb10_ret": 0, "res_wide": DEFAULT_WIDE, "res_classic": b"", "build_ret": 0},
    # a 7-character string and a wide return value
    {"eb10_ret": 0x100, "res_wide": b"ABCDE12", "res_classic": DEFAULT_CLASSIC, "build_ret": 0xFFFFFFFF},
]


def observe(machine, rig, ret):
    """What the run left: the call order, the pointers, the string, the mode, the return."""
    path = next(one for one in rig.calls if one[0] == PATH_FALLBACK)
    setup = next(one for one in rig.calls if one[0] == CUTSCENE_SETUP)
    return {
        "order": [one[0] for one in rig.calls],
        "fmt": path[1],
        "res": machine.cstr(path[3]).encode("latin-1"),   # cstr decodes latin-1; the model keeps bytes
        "mode": setup[2],
        "third": setup[3],
        "buffer_flow": setup[1] == path[2] and machine.read(setup[1], len(MARKER)) == MARKER,
        "ret": ret,
    }


def first_diff(want, got):
    for key in want:
        if want[key] != got[key]:
            return f"{key}: the model says {want[key]!r}, the function gives {got[key]!r}"
    return None


def rig_for(machine, case):
    """One Rig per emulator: its five hooks are installed once."""
    rig = getattr(machine, "_menu_intro_setup_rig", None)
    if rig is None:
        rig = machine._menu_intro_setup_rig = Rig(machine, case)
    rig.reset(case)
    return rig


def run_case(machine, case):
    build_case(machine, case)
    rig = rig_for(machine, case)
    ret = machine.call(FUNC, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return observe(machine, rig, ret)


def check_case(machine, case):
    got = run_case(machine, case)
    want = predict(case)
    diff = first_diff(want, got)
    if diff is not None:
        raise SystemExit(f"case {case}: {diff}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    got = run_case(machine, case)
    want = predict(case, bend=name)
    diff = first_diff(want, got)
    if diff is not None:
        return diff
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} menu_intro_setup")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()