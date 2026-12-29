#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00514780 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python music_sample_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00514780

`FUN_00514780` (0x514780..0x5147a9, 39 bytes, bare `RET`, no saved registers),
the music-sample step `sound_init` runs at the end of its success path:

    00514780  MOV dword ptr [0x008817a0],ECX   ; the argument, stored first
    00514786  CALL 0x00513b50                  ; DAT_00881768, the DirectSound object
    0051478b  PUSH EAX                         ; a1, the object
    0051478c  CALL 0x00415ee0                  ; (value; ret 4)
    00514791  MOV EDX,dword ptr [0x008817a0]   ; the argument comes back
    00514797  MOV ECX,0x1                      ; the flags
    0051479c  CALL 0x00515530                  ; sample_create
    005147a1  MOV [0x00881794],EAX             ; the music sample
    005147a6  RET

`FUN_00513b50` is the bare `MOV EAX,[0x881768]` / `RET` that reads the
DirectSound object `sound_init` creates (frontier-ring.md's `sound_init` row).
`FUN_00415ee0` is the Storm api-table setter storm-file.md:234 documents: a zero
value raises error 0x57 through `FUN_0041c340` and answers 0, otherwise it
stores the value at `DAT_00778f20` and answers 1. `FUN_00515530` is
`sample_create` (src-frontier.md:196, verified by tools/emu/sample_create.py):
ECX the flags, EDX a payload stored at `DAT_00881804`, and the sample it
answers with. So this function stores its argument at `DAT_008817a0`, hands the
DirectSound object to the api-table setter, then creates a flags-1 sample whose
payload is the original argument and keeps that sample in `DAT_00881794` — the word `music_playing`
(`FUN_00514840`) tests and the Ctrl+M path clears (d2win-messages.md:167). The
api-table setter's own write of `DAT_00778f20` belongs to it, not here: this
function ignores its answer.

The three callees are hooked, so what this claims is the order of the three
calls, the word each receives and the two globals the function writes. The
argument arrives in ECX, as `sound_init` passes it at 0x514434 (`MOV ECX,
[DAT_008816dc]`, then the call at 0x51443a); `XrefsTo 0x514780` on 2026-12-19
lists that one site. Observables: EAX, `DAT_008817a0`, `DAT_00881794`
and the ordered callee log. `--mutation-check` plants one defect
at a time in the model.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x514780
NAME = "music_sample_init"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

DIRECT_SOUND_GET = 0x513B50                     # MOV EAX,[0x881768]; RET
API_TABLE_SET = 0x415EE0                        # (value; ret 4): storm-file.md:234
SAMPLE_CREATE = 0x515530                        # sample_create: ECX flags, EDX payload

G_ARGUMENT = 0x8817A0                           # the argument word
G_MUSIC_SAMPLE = 0x881794                       # the sample this function keeps
PRESET = 0xDEADBEEF


def model(argument, direct_sound, api_answer, sample, mutation=None):
    """What the disassembly says the case answers, with one defect planted."""
    argument &= MASK
    log = []
    if mutation != "direct_sound_skipped":
        log.append(("direct_sound",))
    stored = argument
    if mutation == "argument_off":
        stored = (argument + 1) & MASK
    payload = direct_sound
    if mutation == "payload_is_the_argument":
        payload = argument
    elif mutation == "payload_off":
        payload = (payload + 1) & MASK
    elif mutation == "payload_is_zero":
        payload = 0
    if mutation != "api_set_skipped":
        log.append(("api_set", payload))
    flags = 1
    if mutation == "flags_zero":
        flags = 0
    elif mutation == "flags_two":
        flags = 2
    sample_payload = argument
    if mutation == "sample_payload_is_direct_sound":
        sample_payload = direct_sound
    elif mutation == "sample_payload_off":
        sample_payload = (argument + 1) & MASK
    if mutation != "sample_create_skipped":
        log.append(("sample_create", flags, sample_payload))
    kept = sample
    if mutation == "kept_is_the_argument":
        kept = argument
    elif mutation == "kept_is_one":
        kept = 1
    eax = kept
    if mutation == "eax_off":
        eax ^= 1
    elif mutation == "eax_zero":
        eax = 0
    return {"eax": eax & MASK, "argument": stored & MASK, "music_sample": kept & MASK,
            "log": log}


class Rig:
    """One emulator; the hooks stay planted and each case primes the globals,
    arms the two callee answers and calls FUN_00514780 with its argument."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.direct_sound = 0
        self.api_answer = 0
        self.sample = 0
        machine = self.machine
        machine.hook(DIRECT_SOUND_GET, self._direct_sound, 0)
        machine.hook(API_TABLE_SET, self._api_set, 1)
        machine.hook(SAMPLE_CREATE, self._sample_create, 0)

    def _direct_sound(self, machine):
        self.log.append(("direct_sound",))
        return self.direct_sound

    def _api_set(self, machine):
        # the entry pushes its word: the callee's argument sits at [ESP+4]
        self.log.append(("api_set", machine.arg(0)))
        return self.api_answer

    def _sample_create(self, machine):
        self.log.append(("sample_create", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.sample

    def run(self, case):
        """(argument, direct_sound, api_answer, sample): call and return EAX,
        the three globals and the ordered callee log."""
        argument, direct_sound, api_answer, sample = case
        machine = self.machine
        machine.w32(G_ARGUMENT, PRESET)
        machine.w32(G_MUSIC_SAMPLE, PRESET)
        self.log = []
        self.direct_sound = direct_sound & MASK
        self.api_answer = api_answer & MASK
        self.sample = sample & MASK
        answer = machine.call(FUNC, ecx=argument & MASK, limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return {"eax": answer & MASK, "argument": machine.r32(G_ARGUMENT),
                "music_sample": machine.r32(G_MUSIC_SAMPLE), "log": list(self.log)}


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


CHECK_MUTATIONS = ("eax_off", "eax_zero", "log_truncated", "log_reversed")

MUTATIONS = (
    "argument_off",
    "direct_sound_skipped",
    "payload_is_the_argument",
    "payload_off",
    "payload_is_zero",
    "api_set_skipped",
    "flags_zero",
    "flags_two",
    "sample_create_skipped",
    "sample_payload_is_direct_sound",
    "sample_payload_off",
    "kept_is_the_argument",
    "kept_is_one",
    "eax_off",
    "eax_zero",
    "log_truncated",
    "log_reversed",
)


def fixed_cases():
    """The hand-picked cases: the ordinary call, a null DirectSound object, a
    zero api answer, a null sample and the word shapes the globals take."""
    return [
        (0x20010000, 0x20020000, 1, 0x20030000),     # the ordinary call
        (0, 0x20020000, 1, 0x20030000),              # a null argument
        (0x20010000, 0, 1, 0x20030000),              # no DirectSound object
        (0x20010000, 0x20020000, 0, 0x20030000),     # the api setter refuses
        (0x20010000, 0x20020000, 1, 0),              # sample_create refuses
        (MASK, MASK, MASK, MASK),                    # each word at its top
        (1, 2, 3, 4),                                # small words
    ]


def random_case(rng):
    argument = rng.choice([0, 1, rng.randrange(0, 0x100000000)])
    direct_sound = rng.choice([0, rng.randrange(0, 0x100000000)])
    api_answer = rng.choice([0, 1, rng.randrange(0, 0x100000000)])
    sample = rng.choice([0, rng.randrange(0, 0x100000000)])
    return (argument, direct_sound, api_answer, sample)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        bent = None if mutation in CHECK_MUTATIONS else mutation
        want = model(*case, bent)
        if mutation == "eax_off":
            want["eax"] ^= 1
        elif mutation == "eax_zero":
            want["eax"] = 0
        elif mutation == "log_truncated":
            want["log"] = want["log"][:-1]
        elif mutation == "log_reversed":
            want["log"] = want["log"][::-1]
        for key in ("eax", "argument", "music_sample", "log"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":

    main()