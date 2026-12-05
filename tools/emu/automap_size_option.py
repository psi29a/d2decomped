# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_0045a720 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_size_option.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045a720

`FUN_0045a720` (`0x45a720..0x45a757`, 56 bytes, 12 instructions) takes the new
automap size option in `ECX` and stores it when it differs from the one held:

    MOV EAX,ECX
    CMP EAX,[0x007a5150]          ; the option held on entry
    JZ  0x0045a757                ; equal: RET, with ECX and EAX as they came in
    MOV [0x007a5150],EAX
    SUB EAX,0x1                   ; the option minus one, in the flags and in EAX
    MOV dword ptr [0x00711254],0xa
    JNZ 0x0045a748                ; taken while the option was not 1
    MOV dword ptr [0x00711254],0x14
    CALL 0x0045a2b0               ; EAX = the option minus one
    MOV ECX,0x1
    JMP 0x00457640                ; a tail jump: that function's RET answers

So `DAT_007a5150` takes `ECX`, `DAT_00711254` takes 0x14 while the option is 1
and 0xa otherwise (0xa is stored first, then 0x14 on top of it), `0x45a2b0` runs
on the option minus one, and the tail jump to `0x457640` leaves its answer in
`EAX` with `ECX` = 1. On the equal path nothing is stored and nothing is called:
`EAX` is the option itself.

The two callees are hooked, both plain `RET` (no stack word popped), and each
answers a fresh per-case dword; the `0x45a2b0` hook records the `EAX` it is
entered with and the `0x457640` hook records the `ECX`, which is how the
argument and the tail register become observables. What a case shows is the two
hook events (name, site, the `ESP` offset under the entry `ESP`, that register; the
cel call also records the option and divisor dwords in memory when it is entered,
0x14 for the option 1 and 0xa otherwise, so a store delayed past the call shows),
the block holding `DAT_007a5150` and the block holding `DAT_00711254`, each with
a guard on both sides and the dword preset, the stack region around the frame
(the `CALL`'s return word at `0x45a74d` sits under the entry `ESP`, `RET_MAGIC`
at it), and `EAX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBX`, `EBP`, `ESP`,
`EIP == emu.RET_MAGIC`.

The fixed cases put the option at 0, 1, 2, 0x7fffffff, 0x80000000 and 0xffffffff
with the option held equal to it and one below or above it, so the equal test and
the `SUB`/`JNZ` boundary are on both sides. `--mutation-check` plants one defect
at a time in the model, and `mutations()` lists them.

`d2d` keeps the automap size option in its own settings (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x45A720
CEL, BOX = 0x45A2B0, 0x457640           # the cel-file call, the tail jump
CALL_SITE = 0x45A74D                    # the word the CALL at 0x45a748 pushes
OPTION, DIVISOR = 0x7A5150, 0x711254    # the size option, the divisor
SMALL, BIG = 0x14, 0xA                  # the divisor for the option 1, otherwise
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4                 # RET_MAGIC at [ESP], no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4           # the return word popped, no `ret n`
GUARD = 0x40                            # bytes on each side nothing may touch
LOW_OPTION, LOW_DIVISOR = OPTION - GUARD, DIVISOR - GUARD
BLOCK = GUARD + 4 + GUARD
BELOW, ABOVE = 0x40, 0x40               # stack bytes watched under and above
FRAME = BELOW + 4 + ABOVE
OFF_CALL, OFF_RET = BELOW - 4, BELOW    # the CALL's return word, RET_MAGIC
WORD = 0xFFFFFFFF
CALL_LIMIT = 100000
VALUES = (0, 1, 2, 0x7FFFFFFF, 0x80000000, WORD)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value, width=4):
    """One little-endian word (width 2) or dword (width 4) at offset of an image."""
    data[offset:offset + width] = struct.pack('<I' if width == 4 else '<H',
                                              value & (WORD if width == 4 else 0xFFFF))


def mask(value):
    return value & WORD


class Rig:
    """One emulator; each case refills the two globals' blocks and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = None
        self.cel_answer = None
        self.box_answer = None
        for address, handler in ((CEL, self.on_cel), (BOX, self.on_box)):
            self.machine.hook(address, handler, 0)

    def esp(self):
        return self.machine.mu.reg_read(UC_X86_REG_ESP)

    def on_cel(self, e):
        """The 0x45a2b0 hook: records the EAX it is entered with and the option and
        divisor dwords it finds in memory, answers a case word."""
        self.events.append(("cel", CALL_SITE, self.esp() - ENTRY_ESP,
                            self.machine.mu.reg_read(UC_X86_REG_EAX),
                            self.machine.r32(OPTION), self.machine.r32(DIVISOR)))
        return self.cel_answer

    def on_box(self, e):
        """The 0x457640 hook, reached by the tail jump: records ECX, answers a case word."""
        self.events.append(("box", None, self.esp() - ENTRY_ESP,
                            self.machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.box_answer

    def run(self, case):
        """(option, held, divisor held, answers, seed): fill the memory, call the
        function, return what it did and left behind."""
        (value, held, divisor_in, cel_answer, box_answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.cel_answer, self.box_answer = [], cel_answer, box_answer
        machine.mu.mem_write(LOW_OPTION, pattern(BLOCK, seed & 0x7F))
        machine.w32(OPTION, held)
        machine.mu.mem_write(LOW_DIVISOR, pattern(BLOCK, (seed + 3) & 0x7F))
        machine.w32(DIVISOR, divisor_in)
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(ADDR, ecx=value, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "option": bytes(machine.read(LOW_OPTION, BLOCK)),
            "divisor": bytes(machine.read(LOW_DIVISOR, BLOCK)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def takes_store(case, mutation=None):
    """Whether the function stores: ECX against DAT_007a5150 on entry."""
    (value, held, _divisor_in, _cel, _box, _seed) = case
    equal = value == held
    if mutation == "test_inverted":
        equal = not equal
    return not equal


def option_image(case, mutation=None):
    """The DAT_007a5150 block: the pattern with the option stored when it differs
    from the one held, the held value kept otherwise."""
    (value, held, _divisor_in, _cel, _box, seed) = case
    data = bytearray(pattern(BLOCK, seed & 0x7F))
    if takes_store(case, mutation):
        stored = {"store_dropped": held, "store_is_zero": 0,
                  "store_is_minus_one": mask(value - 1)}.get(mutation, value)
    else:
        stored = held
    put(data, GUARD + (4 if mutation == "store_off_by_four" else 0), stored,
        2 if mutation == "store_is_word" else 4)
    if mutation == "guard_written":
        put(data, GUARD // 2, 0)
    return bytes(data)


def divisor_image(case, mutation=None):
    """The DAT_00711254 block: 0x14 while the option is 1, 0xa otherwise; the
    divisor held on entry is kept when the function stores nothing."""
    (value, _held, divisor_in, _cel, _box, seed) = case
    data = bytearray(pattern(BLOCK, (seed + 3) & 0x7F))
    small = value == 1
    if mutation == "divisor_test_inverted":
        small = not small
    elif mutation == "divisor_always_big":
        small = False
    elif mutation == "divisor_always_small":
        small = True
    held_word = SMALL if small else BIG
    if takes_store(case, mutation):
        stored = {"divisor_store_dropped": divisor_in, "divisor_is_option": value,
                  "divisor_off_by_one": mask(held_word + 1)}.get(mutation, held_word)
    else:
        stored = divisor_in
    put(data, GUARD + (4 if mutation == "divisor_off_by_four" else 0), stored,
        2 if mutation == "divisor_is_word" else 4)
    if mutation == "divisor_guard_written":
        put(data, GUARD // 2, 0)
    return bytes(data)


def frame_image(case, mutation=None):
    """The stack region: the pattern with RET_MAGIC at the entry ESP and, when the
    function stores, the CALL's return word under it."""
    (_value, _held, _divisor_in, _cel, _box, seed) = case
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    put(data, OFF_RET, emu.RET_MAGIC)
    if takes_store(case, mutation) and mutation != "call_word_dropped":
        put(data, OFF_CALL, CALL_SITE + 4 if mutation == "call_site_wrong" else CALL_SITE)
    if mutation == "call_word_on_equal_path":
        put(data, OFF_CALL, CALL_SITE)
    if mutation == "frame_word_written":
        put(data, BELOW - 0x20, 0)
    return bytes(data)


def events_model(case, mutation=None):
    """The hook events on the storing path: 0x45a2b0 on the option minus one, then
    the tail jump to 0x457640 with ECX = 1. The equal path calls nothing."""
    (value, held, divisor_in, _cel, _box, _seed) = case
    if not takes_store(case, mutation):
        return []
    option_seen = held if mutation == "cel_sees_old_option" else value
    divisor_seen = divisor_in if mutation == "cel_sees_old_divisor" else (SMALL if value == 1 else BIG)
    argument = {"cel_argument_is_value": value, "cel_argument_is_zero": 0}.get(
        mutation, mask(value - 1))
    events = [("cel", CALL_SITE, -8 if mutation == "cel_esp_wrong" else -4, argument,
               option_seen, divisor_seen),
              ("box", None, 4 if mutation == "box_esp_wrong" else 0,
               value if mutation == "box_ecx_is_value" else 1)]
    if mutation == "events_swapped":
        events.reverse()
    elif mutation == "cel_event_dropped":
        events = events[1:]
    elif mutation == "box_event_dropped":
        events = events[:1]
    return events


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (value, _held, _divisor_in, _cel, box_answer, _seed) = case
    if takes_store(case, mutation):
        eax = {"eax_is_zero": 0, "eax_is_value": value}.get(mutation, box_answer)
        ecx = 2 if mutation == "ecx_off_by_one" else 1
    else:
        eax = 0 if mutation == "equal_path_eax_is_zero" else value
        ecx = value
    return {"events": events_model(case, mutation),
            "option": option_image(case, mutation), "divisor": divisor_image(case, mutation),
            "frame": frame_image(case, mutation), "eax": eax, "ecx": ecx,
            "edx": value if mutation == "edx_kept" else 0, "esi": 0, "edi": 0, "ebx": 0,
            "ebp": 0, "esp": ESP_AFTER_RET + (4 if mutation == "esp_off_by_four" else 0),
            "eip": emu.RET_MAGIC}


MUTATIONS = ("cel_sees_old_option", "cel_sees_old_divisor", "test_inverted", "store_dropped", "store_off_by_four", "store_is_word",
             "store_is_zero", "store_is_minus_one", "guard_written", "divisor_store_dropped",
             "divisor_test_inverted", "divisor_always_big", "divisor_always_small",
             "divisor_off_by_four", "divisor_off_by_one", "divisor_is_word", "divisor_is_option",
             "divisor_guard_written", "call_word_dropped", "call_word_on_equal_path",
             "call_site_wrong", "frame_word_written", "cel_event_dropped", "box_event_dropped",
             "events_swapped", "cel_argument_is_value", "cel_argument_is_zero", "cel_esp_wrong",
             "box_esp_wrong", "box_ecx_is_value", "eax_is_zero", "eax_is_value",
             "equal_path_eax_is_zero", "ecx_off_by_one", "edx_kept", "esp_off_by_four")
OBSERVABLES = ("events", "option", "divisor", "frame", "eax", "ecx", "edx", "esi", "edi",
               "ebx", "ebp", "esp")


def describe(key, got, want):
    if key in ("option", "divisor", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def fixed_cases():
    """The option at 0, 1, 2, 0x7fffffff, 0x80000000 and 0xffffffff with the option
    held equal to it and one below or above it, so both sides of the CMP and of the
    SUB/JNZ are on the list (the option 1 is the divisor boundary)."""
    cases = []
    for value in VALUES:
        for held in dict.fromkeys((value, mask(value - 1), mask(value + 1))):
            cases.append((value, held, 0x12340000 + len(cases), 0x5150000 + len(cases),
                          0x5764000 + len(cases), len(cases)))
    return cases


def random_case(rng):
    """A random option, a random option held on entry (the equal one time in five)
    and random answers for the two callees."""
    value = rng.choice(VALUES) if rng.randrange(2) else rng.getrandbits(32)
    held = value if rng.randrange(5) else rng.getrandbits(32)
    return (value, held, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(8))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{ADDR:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{ADDR:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} automap_size_option")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
