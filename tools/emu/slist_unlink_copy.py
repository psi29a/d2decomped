# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041eb60, FUN_00426c10 and FUN_0045bb70 on game.exe 1.14d, against a
model written from their disassembly.

Run: cd tools/emu && .venv/bin/python slist_unlink_copy.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041eb60
# gaps-runs: FUN_00426c10
# gaps-runs: FUN_0045bb70

`FUNCS` holds one row per traced copy of this body, so a further copy joins with
one more row. `FUN_00426c10` (0x426c10..0x426c51, 66 bytes) and `FUN_0045bb70`
(0x45bb70..0x45bbd1, 66 bytes) are those twins: their 27 instructions match
`FUN_0041eb60`'s with the jump targets taken relative to each function's own start
(the disassemblies compared 2026-12-05 and 2026-12-06), so the same cases and the
same mutants run on them.

`FUN_0041eb60` is a copy of `slist_unlink` (`FUN_00420650`, `source-list.md`),
byte for byte the body of `FUN_00426c10` and `FUN_0045bb70` as well:

    PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x8]; TEST EAX,EAX; JNZ take
    LEA EAX,[ECX+0x4]
    take: PUSH ESI; MOV ESI,[EAX]; TEST ESI,ESI; JZ done
    MOV EDX,[EAX+0x4]; TEST EDX,EDX; JGE adjust
    NOT EDX; JMP link
    adjust: MOV ECX,EAX; SUB ECX,[ESI+0x4]; ADD EDX,ECX
    link: MOV [EDX],ESI; MOV ECX,[EAX]; MOV EDX,[EAX+0x4]
    MOV [ECX+0x4],EDX; MOV [EAX],0x0; MOV [EAX+0x4],0x0
    done: POP ESI; POP EBP; RET 0x4

`ECX` is the list and the stack word a link.  The link is the argument, or the
list's own `+4` when the argument is 0; nothing happens when that link's `+0`
is 0.  Otherwise the write address is the link's `+4` plus the link minus its
previous link's `+4` when that `+4` is not negative, and the complement of it
when it is; the previous link takes the link at that address, the previous
link's `+4` takes the link's `+4` as stored, and the link becomes 0, 0.  EAX
holds the link at the `ret`, so the function returns it.

Every case runs game.exe's own code; the function calls nothing, so nothing is
hooked.  The whole 512-byte arena is compared against the model's image, which
checks the four writes and the dwords the function must leave alone.  Two extra
pages, one at 0 and one covering 0x7fffffff, are mapped so the negative arm's
boundary values (a `+4` of 0x80000000 complements to 0x7fffffff and 0xffffffff
to 0) can run; their dwords are observables too.  `--mutation-check` plants one
defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
# One row per traced copy of the body: the address and its names.tsv name.
FUNCS = (
    (0x41EB60, "slist_unlink_3"),
    (0x426C10, "slist_unlink_4"),
    (0x45BB70, "slist_unlink_5"),
)
M32 = 0xFFFFFFFF
ARENA = 512
OFF_LIST = 16                 # ECX: the list, whose own link sits at +4
OFF_SLOT = 64                 # the link the argument names
OFF_PREV = 128                # the previous link
OFF_TARGET = 192              # where the first write is expected to land
SCRATCH_LOW, SCRATCH_LOW_SIZE = 0x0, 0x1000
SCRATCH_HIGH, SCRATCH_HIGH_SIZE = 0x7FFFF000, 0x2000
SCRATCH_ADDRS = (0x0, 0x7FFFFFFF)      # what 0xffffffff and 0x80000000 complement to
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
# emu.call pushes RET_MAGIC plus the one stack word, so it enters at SP_INIT-8.
ENTRY_ESP = SP_INIT - 8
ESP_AFTER_RET = ENTRY_ESP + 4 + 4                 # POP EBP then RET 0x4
SENTINEL = 0x5A5A5A5A
SAVED = (0x22222222, 0x33333333, 0x44444444)      # the incoming EBX, ESI, EDI
WORDS = ARENA // 4
BLANK = struct.pack("<%dI" % WORDS, *([SENTINEL] * WORDS))
COMPLEMENT = None               # the case asks for a link +4 whose complement is the target


class Rig:
    """One emulator with an arena, the two scratch pages and the caller's frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.arena = self.machine.alloc(ARENA)
        self.machine.mu.mem_map(SCRATCH_LOW, SCRATCH_LOW_SIZE, UC_PROT_ALL)
        self.machine.mu.mem_map(SCRATCH_HIGH, SCRATCH_HIGH_SIZE, UC_PROT_ALL)

    def run(self, func, case):
        """Call one traced function; return what it did and left behind."""
        image, slot, _, _, _, _ = layout(self.arena, case)
        machine = self.machine
        machine.mu.mem_write(self.arena, bytes(image))
        for address in SCRATCH_ADDRS:
            machine.w32(address, SENTINEL)
        for offset in range(0, 0x40, 4):           # the caller's words above the frame
            machine.w32(SP_INIT + offset, SENTINEL)
        machine.call(func, slot if case[0] else 0, ecx=self.arena + OFF_LIST,
                     limit=CALL_LIMIT,
                     regs=dict(zip(("ebx", "esi", "edi"), SAVED, strict=True)))
        return {
            "image": bytes(machine.read(self.arena, ARENA)),
            "scratch": tuple(machine.r32(address) for address in SCRATCH_ADDRS),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "regs": tuple(machine.mu.reg_read(reg) for reg in
                          (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI)),
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, 0x40, 4)),
        }


def layout(base, case):
    """The arena the case sets up: a blank arena, the link's two words, the
    previous link's `+4`, and the raw `+4` that makes the write land where the
    case asks.  Shared by the rig and the model as the description of the input."""
    from_arg, has_prev, raw_spec, target_off = case
    slot = base + OFF_SLOT if from_arg else base + OFF_LIST + 4
    prev = base + OFF_PREV
    target = base + target_off
    raw = ((~target) & M32) if raw_spec is COMPLEMENT else raw_spec
    # on the non-negative arm the adjustment moves the write back onto the target
    prev4 = SENTINEL if raw >= 0x80000000 else (raw + slot - target) & M32
    image = bytearray(BLANK)
    put(image, slot, prev if has_prev else 0)
    put(image, slot + 4, raw)
    if has_prev:
        put(image, prev + 4, prev4)
    return image, slot, prev, target, raw, prev4


def put(image, address, value):
    """One dword of the arena; addresses outside it are ignored."""
    offset = address - ARENA_BASE[0]
    if 0 <= offset <= ARENA - 4:
        image[offset:offset + 4] = struct.pack("<I", value & M32)


ARENA_BASE = [0]               # the rig's arena, set before the model runs


def get(image, address):
    offset = address - ARENA_BASE[0]
    return struct.unpack_from("<I", image, offset)[0] if 0 <= offset <= ARENA - 4 else 0


def fixed_cases():
    """(the link comes from the argument, the link has a previous link, the
    link's `+4`, the target's offset in the arena).  The three tests are walked
    from both sides: the argument against 0, a previous link against 0, and a
    `+4` that is 0, 1 or 0x7fffffff (the adjustment arm, its largest value)
    against 0x80000000 or 0xffffffff (the complement arm, its smallest and its
    largest)."""
    targets = (OFF_TARGET, OFF_TARGET + 4, OFF_PREV, OFF_SLOT, OFF_LIST + 4)
    cases = []
    for from_arg in (0, 1):
        for has_prev in (0, 1):
            for raw in (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, COMPLEMENT):
                for target in targets:
                    cases.append((from_arg, has_prev, raw, target))
    return cases


def random_case(rng):
    raw = rng.choice([rng.getrandbits(31), 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, COMPLEMENT])
    return (rng.getrandbits(1), rng.getrandbits(1), raw,
            rng.choice((OFF_TARGET, OFF_TARGET + 4, OFF_PREV, OFF_SLOT, OFF_LIST + 4)))


def model(case, mutation=None):
    """What the traced copy should do, from the disassembly only.  Writes that a
    defect sends outside the arena are dropped, so the arena image shows the
    difference."""
    image, slot, _, _, _, _ = layout(ARENA_BASE[0], case)
    link = slot
    if mutation == "link_ignores_argument":
        link = ARENA_BASE[0] + OFF_LIST + 4        # bug: ECX + 4 whatever the argument
    elif mutation == "link_always_argument":
        link = case_argument(case)                 # bug: the TEST / JNZ dropped
    scratch = {address: SENTINEL for address in SCRATCH_ADDRS}
    first = get(image, link)
    worked = bool(first)
    if mutation == "empty_link_worked":
        first, worked = 1, True                    # bug: the zero previous link not skipped
    if worked:
        held = get(image, link + 4)
        if mutation == "held_from_previous":
            held = get(image, first + 4)           # bug: the wrong word read
        if held >= 0x80000000:
            where = ~held & M32
            if mutation == "complement_is_negative":
                where = (-held) & M32              # bug: NEG where the body has NOT
        else:
            where = (held + link - get(image, first + 4)) & M32
            if mutation == "adjustment_dropped":
                where = held                       # bug: the SUB / ADD pair skipped
            elif mutation == "adjustment_sign":
                where = (held - link + get(image, first + 4)) & M32
            elif mutation == "adjustment_word":
                where = (held + link - first) & M32    # bug: the previous link itself
        if mutation == "target_one_word_high":
            where += 4                             # bug: one dword past the target
        store(where, first, image, scratch)
        # the two words are read again after that store (MOV ECX,[EAX]; MOV EDX,[EAX+4])
        again = get(image, link)
        if mutation != "previous_next_dropped":
            store(again + 4, get(image, link + 4), image, scratch)
        if mutation == "link_not_zeroed":
            pass                                   # bug: the two zero stores skipped
        elif mutation == "link_half_zeroed":
            store(link, 0, image, scratch)         # bug: only the first one
        else:
            store(link, 0, image, scratch)         # MOV [EAX],0 and MOV [EAX+4],0
            store(link + 4, 0, image, scratch)
    returned = link
    if mutation == "returned_zero":
        returned = 0                               # bug: EAX cleared before the ret
    elif mutation == "returned_list":
        returned = ARENA_BASE[0] + OFF_LIST        # bug: ECX instead of the link
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                            # bug: the POP EBP dropped
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                        # bug: the RET 0x4 ignored
    elif mutation == "ret_extra_cleanup":
        esp = ESP_AFTER_RET + 4                    # bug: one word too many popped
    above = (SENTINEL,) * 16
    if mutation == "above_frame_written":
        above = (SENTINEL,) * 15 + (first,)        # bug: a word above the frame
    regs = SAVED
    if mutation == "saved_esi_not_restored":
        regs = (SAVED[0], first, SAVED[2])         # bug: the PUSH ESI / POP ESI pair
    return {
        "image": bytes(image),
        "scratch": tuple(scratch[address] for address in SCRATCH_ADDRS),
        "returned": returned,
        "esp": esp,
        "regs": regs,
        "above": above,
    }


def case_argument(case):
    return ARENA_BASE[0] + OFF_SLOT if case[0] else 0


def store(address, value, image, scratch):
    """The model's MOV [addr], value: the two scratch pages and the arena."""
    if address in scratch:
        scratch[address] = value & M32
    else:
        put(image, address, value)


MUTATIONS = (
    "link_ignores_argument", "link_always_argument", "empty_link_worked",
    "held_from_previous", "complement_is_negative", "adjustment_dropped",
    "adjustment_sign", "adjustment_word", "target_one_word_high",
    "previous_next_dropped", "link_not_zeroed", "link_half_zeroed",
    "returned_zero", "returned_list", "frame_not_popped", "ret_no_cleanup",
    "ret_extra_cleanup", "above_frame_written", "saved_esi_not_restored",
)


def check(func, name, rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    global ARENA_BASE
    ARENA_BASE = [rig.arena]
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(func, case)
        want = model(case, mutation)
        for key in ("image", "scratch", "returned", "esp", "regs", "above"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} {name} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{func:08x} {name} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def short(value):
    """A byte image is too long to print: show the dwords that differ."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    return value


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
    global ARENA_BASE
    ARENA_BASE = [rig.arena]
    for func, name in FUNCS:
        difference = check(func, name, rig, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {rig.cases_run} cases for FUN_{func:08x} {name}")
        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = check(func, name, rig, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{func:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()