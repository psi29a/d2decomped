# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's control_set_hidden FUN_004f9740 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python control_set_hidden.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004f9740

    004f9740  TEST ECX,ECX                     ; fastcall ECX a control, EDX the flag
    004f9742  JNZ 0x004f9763
    004f9744  PUSH 0x34c                       ; a null control: the internal-error path ...
    004f9749  CALL 0x00408090
    004f974e  PUSH EAX
    004f974f  PUSH 0x6cc837                    ; ... line 0x34c and the empty string
    004f9754  CALL 0x00408a60
    004f9759  ADD ESP,0xc
    004f975c  PUSH -0x1
    004f975e  CALL 0x00681e09                  ; and the process ends there
    004f9763  TEST EDX,EDX
    004f9765  JZ 0x004f9770
    004f9767  MOV EAX,[0x006ce270]             ; a nonzero flag ORs that mask in ...
    004f976c  OR dword ptr [ECX + 0x8],EAX
    004f976f  RET
    004f9770  MOV EDX,dword ptr [0x006ce2f0]   ; ... and a zero flag ANDs this other mask down
    004f9776  AND dword ptr [ECX + 0x8],EDX
    004f9779  RET

(`Disasm 004F9740..004F97B0`, 112 bytes, read on 2026-12-21; the entry ends at the `RET` of 0x4f9779
and the next function starts at 0x4f97b0.) The two masks are different globals: the set path reads
`DAT_006ce270`, which other constructors OR in beside `DAT_006ce268`, and the clear path reads
`DAT_006ce2f0`. names.tsv:1672 already carries this name; chatdlg.md:268 and screen-state-teardown.md:8
cite it as the hidden flag's setter, which is what the oracle checks.

Both masks are planted in game.exe's own data for every case and the control block is filled with
sentinels. The line getter `FUN_00408090` runs for real (`MOV EAX,[ESP]; RET`, so it answers with its
caller's return address); the diagnostic `FUN_00408a60` is hooked with the two words its caller pops,
and the exit hook stops the run where game.exe ends the process. Observables: what the diagnostic was
given and the exit code, every byte of the control block before and after, EAX (the mask that went in on
the set path), EDX (the clear mask by then), EBX/ECX/ESI/EDI/EBP/ESP/EIP.
`--mutation-check` plants one defect at a time in the model: `null_control_not_stopping`,
`flag_test_inverted`, `set_mask_read_from_the_other_global`, `clear_mask_read_from_the_other_global`,
`clear_uses_or_instead_of_and`, `clear_mask_bit_offset_wrong`, `flags_word_at_the_next_offset`,
`flags_left_untouched`, `diagnostic_line_wrong`, `exit_code_wrong`, `eax_left_as_it_came`,
`edx_clobbered`, `ecx_clobbered`, `ebx_clobbered`, `esi_clobbered`, `edi_clobbered` and
`stack_imbalanced`.

d2d has no counterpart of this setter compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F9740                     # control_set_hidden: fastcall ECX a control, EDX the flag
SET_MASK_GLOBAL = 0x6CE270          # the mask ORed in when the flag reads nonzero
CLEAR_MASK_GLOBAL = 0x6CE2F0        # and the one ANDed down when it reads nothing
NEIGHBOURS = 4                      # dwords read on either side of both globals
MASK_WINDOW_SIZE = 4 * (NEIGHBOURS * 2 + 1)
FLAGS_OFF = 8                       # the control's flag word, bit 2 of which this sets
CONTROL_SIZE = 0x40                 # a block with slack past that word

DIAGNOSTIC = 0x408A60               # two words its caller pops
EXIT = 0x681E09                     # ends the process in game.exe
DIAGNOSTIC_LINE = 0x34C
STRING_ADDRESS = 0x6CC837           # the empty string this diagnostic names
DIAGNOSTIC_RETURNS_TO = 0x4F974E    # FUN_00408090 answers with its caller's return address
EXIT_RETURNS_TO = 0x4F9763          # where a return from that exit call would land

# The registers a caller leaves behind. Nothing here saves any of them.
INCOMING_EAX = 0x9E3779B9
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x5A5A00
INCOMING_EDI = 0x17EB00D1
INCOMING_EBP = 0x7FFE0000
SET_MASK = 0x00000104               # what is planted at the set global for every case
CLEAR_MASK = 0xFFFFFFFB             # and at the clear one, so bit 2 comes back off

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
EXIT_ANSWER = 0xEAFACE01            # what the exit hook stands in with
CLOBBERED = 0xC1ABE7                # what a defect claims these registers hold at the end


def mask(value):
    return value & MASK32


class Case:
    """The flag in EDX and the control block's flag word before the call."""

    def __init__(self, flag=1, flags=0x80, null_control=False, set_mask=SET_MASK,
                 clear_mask=CLEAR_MASK):
        self.flag = mask(flag)
        self.flags = mask(flags)
        self.null_control = null_control
        self.set_mask = mask(set_mask)
        self.clear_mask = mask(clear_mask)

    def __repr__(self):
        control = "null" if self.null_control else f"{self.flags:#x}"
        return f"flag={self.flag:#x} control {control} masks {self.set_mask:#x}/{self.clear_mask:#x}"


class Rig:
    """One emulator; the diagnostic and the exit are hooked and both masks planted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        machine = self.machine
        # Two words for the diagnostic and nothing for the exit, which ends the process.
        machine.hook(DIAGNOSTIC, lambda current: self.on_diagnostic(current), 0)
        machine.hook(EXIT, lambda current: self.on_exit(current), 0)
        # The image's own bytes around both masks, read once before any case runs.
        self.window = (bytes(machine.read(SET_MASK_GLOBAL - NEIGHBOURS * 4, MASK_WINDOW_SIZE)),
                       bytes(machine.read(CLEAR_MASK_GLOBAL - NEIGHBOURS * 4, MASK_WINDOW_SIZE)))

    def on_diagnostic(self, machine):
        self.events += (("diagnostic", machine.arg(0), machine.arg(1), machine.arg(2)),)
        return 0

    def on_exit(self, machine):
        self.events += (("exit", mask(machine.arg(0))),)
        machine.mu.emu_stop()                 # game.exe ends the process here
        return EXIT_ANSWER

    def run(self, case):
        """Plant both masks and a sentinel control block, then call."""
        machine = self.machine
        self.events = ()
        machine.w32(SET_MASK_GLOBAL, case.set_mask)
        machine.w32(CLEAR_MASK_GLOBAL, case.clear_mask)
        control = 0 if case.null_control else machine.alloc(CONTROL_SIZE)
        before = block_bytes(case)
        if control:
            machine.mu.mem_write(control, before)

        eax = machine.call(FUNC, ecx=control, edx=case.flag, limit=CALL_LIMIT,
                           regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                 "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "events": self.events,
            "control": control,
            "before": before if control else b"",
            "after": bytes(machine.read(control, CONTROL_SIZE)) if control else b"",
            "masks": (bytes(machine.read(SET_MASK_GLOBAL - NEIGHBOURS * 4, MASK_WINDOW_SIZE)),
                      bytes(machine.read(CLEAR_MASK_GLOBAL - NEIGHBOURS * 4, MASK_WINDOW_SIZE))),
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


# No stack words of its own: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
# Where the stack stands at the exit call, still carrying the word it was given.
EXIT_SP = ENTRY_SP - 8
SET_MASK_SLOT = NEIGHBOURS * 4
RET_MAGIC_EIP = emu.RET_MAGIC


def block_bytes(case):
    """Sentinels over a whole control block with that flag word planted."""
    data = bytearray((0x5B + 0x1F * position) & 0xFF for position in range(CONTROL_SIZE))
    data[FLAGS_OFF: FLAGS_OFF + 4] = case.flags.to_bytes(4, "little")
    return bytes(data)


def window_with(rig, which, value):
    """One mask's window with the value planted in its slot."""
    data = bytearray(rig.window[which])
    data[SET_MASK_SLOT: SET_MASK_SLOT + 4] = mask(value).to_bytes(4, "little")
    return bytes(data)


def set_path(case, mutation=None):
    """Whether the flag test sends the run down the OR path rather than the AND one."""
    return case.flag == 0 if mutation == "flag_test_inverted" else case.flag != 0


def global_read(which, case, mutation=None):
    """The mask a global holds as this implementation reads it: the wrong global on a planted defect."""
    wrong = {"set_mask_read_from_the_other_global": CLEAR_MASK_GLOBAL,
             "clear_mask_read_from_the_other_global": SET_MASK_GLOBAL}
    if which == wrong.get(mutation):
        return case.clear_mask if which == SET_MASK_GLOBAL else case.set_mask
    return case.set_mask if which == SET_MASK_GLOBAL else case.clear_mask


def flags_after(case, mutation=None):
    """That control's flag word afterwards, or None when nothing is written."""
    if case.null_control and mutation != "null_control_not_stopping":
        return None
    if mutation == "flags_left_untouched":
        return case.flags
    if set_path(case, mutation):
        value = mask(case.flags | global_read(SET_MASK_GLOBAL, case, mutation))
    elif mutation == "clear_uses_or_instead_of_and":
        value = mask(case.flags | case.clear_mask)
    else:
        clear_mask = global_read(CLEAR_MASK_GLOBAL, case, mutation)
        if mutation == "clear_mask_bit_offset_wrong":
            clear_mask = (case.clear_mask << 1) & MASK32
        value = mask(case.flags & clear_mask)
    return value


def expected(case, got, mutation=None):
    """The observables for that flag and that control block."""
    data = bytearray(got["before"]) if got["before"] else bytearray()
    written = flags_after(case, mutation)
    if written is not None and data:
        position = FLAGS_OFF + 4 if mutation == "flags_word_at_the_next_offset" else FLAGS_OFF
        data[position: position + 4] = written.to_bytes(4, "little")

    if case.null_control and mutation != "null_control_not_stopping":
        line = DIAGNOSTIC_LINE + 1 if mutation == "diagnostic_line_wrong" else DIAGNOSTIC_LINE
        code = 0 if mutation == "exit_code_wrong" else mask(-1)     # PUSH -0x1 sign-extends
        return {
            "events": (("diagnostic", STRING_ADDRESS, mask(DIAGNOSTIC_RETURNS_TO), mask(line)),
                       ("exit", code)),
            "before": got["before"],
            "after": bytes(data),
            "masks": (window_with(got["rig"], 0, case.set_mask), window_with(got["rig"], 1,
                                                                             case.clear_mask)),
            # The exit hook stands in for the process ending; ECX and EDX are what they came in with.
            "eax": EXIT_ANSWER,
            "ecx": CLOBBERED if mutation == "ecx_clobbered" else got["control"],
            "edx": CLOBBERED if mutation == "edx_clobbered" else case.flag,
            "ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI, "ebp": INCOMING_EBP,
            "esp": EXIT_SP + (4 if mutation == "stack_imbalanced" else 0),
            "eip": EXIT_RETURNS_TO,
        }

    # The set path leaves the mask it loaded in EAX; the clear path leaves whatever came in there.
    eax = (INCOMING_EAX if mutation == "eax_left_as_it_came" else
           global_read(SET_MASK_GLOBAL, case, mutation) if set_path(case, mutation) else INCOMING_EAX)
    edx = case.flag if set_path(case, mutation) else global_read(CLEAR_MASK_GLOBAL, case, mutation)
    return {
        "events": (),
        "before": got["before"],
        "after": bytes(data),
        "masks": (window_with(got["rig"], 0, case.set_mask), window_with(got["rig"], 1, case.clear_mask)),
        "eax": mask(eax),
        "ecx": CLOBBERED if mutation == "ecx_clobbered" else got["control"],
        "edx": CLOBBERED if mutation == "edx_clobbered" else mask(edx),
        "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
        "esi": CLOBBERED if mutation == "esi_clobbered" else INCOMING_ESI,
        "edi": CLOBBERED if mutation == "edi_clobbered" else INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": RET_MAGIC_EIP,
    }


MUTATIONS = (
    "null_control_not_stopping", "flag_test_inverted", "set_mask_read_from_the_other_global",
    "clear_mask_read_from_the_other_global", "clear_uses_or_instead_of_and",
    "clear_mask_bit_offset_wrong", "flags_word_at_the_next_offset", "flags_left_untouched",
    "diagnostic_line_wrong", "exit_code_wrong", "eax_left_as_it_came", "edx_clobbered",
    "ecx_clobbered", "ebx_clobbered", "esi_clobbered", "edi_clobbered", "stack_imbalanced",
)

KEYS = ("events", "before", "after", "masks", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp",
        "eip")


def model(rig, got, case, mutation=None):
    """The expected observables for that flag and that control block."""
    want = expected(case, dict(got, rig=rig), mutation)
    return {key: want[key] for key in KEYS}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected_value in want.items():
        found = got.get(key)
        if isinstance(expected_value, bytes):
            length = min(len(found or b""), len(expected_value))
            position = next((offset for offset in range(length)
                             if found[offset] != expected_value[offset]), -1)
            if position < 0 and len(found or b"") != len(expected_value):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif isinstance(expected_value, tuple) and isinstance(found, tuple):
            if len(found) != len(expected_value):
                return f"{key}: got {len(found)} parts want {len(expected_value)}"
            for index, (found_part, want_part) in enumerate(zip(found, expected_value, strict=True)):
                inner = differs({f"{index}": found_part}, {f"{index}": want_part})
                if inner:
                    return f"{key} {inner}"
        elif found != expected_value:
            return f"{key}: got={found!r} want={expected_value!r}"
    return None


def fixed_cases():
    """A nonzero flag over flags without the bit, a zero flag over flags with it, both masks equal to
    what is already there, a null control and words that read as negative."""
    return (
        Case(1, 0x80),                                   # the bit set on flags that lack it
        Case(0, 0x84),                                   # and cleared where it was set
        Case(MASK32, 0x00),                              # a flag of all ones over clear flags
        Case(0, MASK32),                                 # and the reverse
        Case(1, 0x84, null_control=True),                # no control at all
        Case(SET_MASK, 0x80, set_mask=0),                # a mask that sets nothing
        Case(0, 0x80, clear_mask=MASK32),                # and one that clears everything
    )


def random_case(rng):
    """A flag drawn from the values near zero and two masks of any value."""

    def word():
        return rng.choice((0, 1, 4, MASK32, 0x80000000, rng.getrandbits(32)))

    return Case(word(), word(), rng.random() < 0.15, word(), word())


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(rig, got, case, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} control_set_hidden")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()