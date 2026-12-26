r"""Verify FUN_0040d8d0 (wsacleanup_thunk) of game.exe 1.14d against a model
transcribed from its disassembly and the import table.

Run: cd tools/emu && .venv/bin/python wsacleanup_thunk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0040d8d0

`FUN_0040d8d0` is five bytes at 0x40d8d0..0x40d8d4 (`Disasm 0x40d8d0 0x40d8d9`,
2026-12-22), `e9 63 28 2a 00`:

    0040d8d0  JMP 0x006b0138             ; e9 63 28 2a  the tail jump, no frame and no word of its own

`0x6b0138` is a six-byte indirect jump through the import slot at 0x6cc58c
(`ff 25 8c c5 6c 00`, listed as Ordinal_116 in game-functions.tsv). pefile on this
exe names that entry `WS2_32.dll!WSACleanup`, ordinal 116; the loader fills the slot,
and under the emulator tools/emu/emu.py already points it at one of its stub slots.
So this is a tail call into WSACleanup with no arguments of its own: whatever
registers arrive go to the DLL function, and its answer comes back untouched."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x40D8D0
SLOT_THUNK = 0x6B0138                       # the six-byte jmp [0x6cc58c] this function lands on
IAT_SLOT = 0x6CC58C                         # the import slot the slot thunk jumps through
IMPORT_NAME = "WSACleanup"                  # what the entry resolves to (pefile, WS2_32.dll ordinal 116)

NAME = "wsacleanup_thunk"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("e963282a00")
STOCK_THUNK = bytes.fromhex("ff258cc56c00")

# Scratch regions: below the entry ESP the caller's own words live, above it room for
# four more dwords of its frame. Nothing here may touch either.
SCRATCH_BELOW = 4                # dwords under ENTRY_ESP
SCRATCH_ABOVE = 4                # dwords over the return word

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4           # no stack arguments of its own: the return word alone
ESP_AFTER_RET = ENTRY_ESP + 4     # the callee's RET pops the return word

PASS_THROUGH = ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP")   # what the thunk hands on
PRESERVED = ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")          # what it must hand back


def pattern(seed):
    """A block with no zero byte in it, so a stored zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(4 * (SCRATCH_BELOW + SCRATCH_ABOVE)))


class Rig:
    """One emulator: the import slot points at a handler that reports what the DLL
    function would have seen and answers with a value of its own."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(SLOT_THUNK, len(STOCK_THUNK))) != STOCK_THUNK:
            raise SystemExit(f"the slot thunk at {SLOT_THUNK:08x} is not {STOCK_THUNK.hex(' ')}")
        self.resolved = machine.r32(IAT_SLOT)
        name, _handler = machine.slots.get(self.resolved, ("?", None))
        if name != IMPORT_NAME:
            raise SystemExit(f"the slot at {IAT_SLOT:08x} resolves to {name!r}, not {IMPORT_NAME!r}")
        self.events = ()
        self.answer = 0
        machine.slots[self.resolved] = (IMPORT_NAME, self.on_resolved)

    def on_resolved(self, machine):
        """What the import saw: ESP where the thunk left it, the return word above it and
        every register as they arrived; then an answer of our own."""
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        registers = [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                     for name in PASS_THROUGH]
        self.events += ((esp - ENTRY_ESP, machine.r32(esp)), tuple(registers))
        return (self.answer, 0)                  # an answer and no stack words to clean

    def run(self, preset, answer, seed):
        """Call the thunk with one value in each register and read back what it left."""
        machine = self.machine
        self.answer, self.events = answer, ()
        data = pattern(seed)
        below_at = ENTRY_ESP - 4 * SCRATCH_BELOW
        above_at = ENTRY_ESP + 4
        machine.mu.mem_write(below_at, data[:len(data) // 2])
        machine.mu.mem_write(above_at, data[len(data) // 2:])
        regs = {"EAX": preset["eax"], "EBX": preset["ebx"], "EBP": preset["ebp"],
                "ESI": preset["esi"], "EDI": preset["edi"]}
        result = machine.call(FUNC, ecx=preset["ecx"], edx=preset["edx"], regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "target": self.events,
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PRESERVED],
            "below": bytes(machine.read(below_at, len(data) // 2)),
            "above": bytes(machine.read(above_at, len(data) // 2)),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_presets():
    """Three caller-shaped presets: EAX through EDI are live values the error paths of
    game.exe carry around, and one keeps a nonzero EBP because emu.call zeroes it."""
    return [
        {"eax": 0x2A, "ebx": 0, "ecx": 0, "edx": 0, "esi": 0, "edi": 0, "ebp": 0},
        {"eax": 0xFFFFFFFF, "ebx": 0xDEADBEEF, "ecx": 0x12345678, "edx": 0x9ABCDEF0,
         "esi": 0x72235C, "edi": 0x0BADC0DE, "ebp": 0},
        # an EBP the thunk must hand back untouched
        {"eax": 0, "ebx": 1, "ecx": 2, "edx": 3, "esi": 4, "edi": 5, "ebp": 0x7FFEFEFF},
    ]


def random_preset(rng):
    preset = {name.lower(): rng.getrandbits(32) for name in PASS_THROUGH}
    if rng.randrange(3) == 0:                       # small values keep showing up
        preset["ebx"], preset["ecx"] = rng.choice((0, 1)), rng.choice((0, 1))
    return preset


def model(preset, answer, data, mutation=None):
    """What the thunk should do from its five bytes and the case inputs only: the import
    is reached with every register as it arrived, and its answer comes back."""
    registers_at_target = tuple(preset[name.lower()] for name in PASS_THROUGH)
    target = ((0, emu.RET_MAGIC & 0xFFFFFFFF), registers_at_target)

    if mutation == "thunk_not_taken":               # as if the JMP fell through into nothing
        target = ()
    elif mutation == "import_called_twice":         # as if the thunk called it twice
        target = (target, target)
    elif mutation == "a_word_popped_first":         # as if it left the stack below itself
        target = ((-4, emu.RET_MAGIC & 0xFFFFFFFF), registers_at_target)
    elif mutation == "eax_cleared_before_the_jump":
        target = ((0, emu.RET_MAGIC & 0xFFFFFFFF), (0,) + registers_at_target[1:])

    eax = answer
    if mutation == "answer_lost":                   # as if it answered zero instead
        eax = 0
    elif mutation == "answer_is_the_callers_eax":   # as if it kept what arrived in EAX
        eax = preset["eax"]

    after = [preset[name.lower()] for name in PRESERVED]
    if mutation == "registers_dropped":             # as if the thunk cleared them on its way out
        after = [0] * len(after)
    elif mutation == "ebp_reset":                   # as if EBP came back at zero
        after = [value if name != "EBP" else 0 for name, value in zip(PRESERVED, after)]

    below, above = data[:len(data) // 2], data[len(data) // 2:]
    if mutation == "scratch_written":               # as if it stored into the caller's room
        below = bytearray(below)
        below[0] = 0
    elif mutation == "words_above_zeroed":          # as if it wrote over its own words
        above = b"\0" * len(above)

    stack = word(answer if mutation == "entry_word_replaced" else emu.RET_MAGIC)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":               # as if it cleaned an extra word
        esp += 4
    elif mutation == "esp_not_restored":            # as if the call never unwound
        esp -= 4

    return {
        "target": target,
        "eax": eax & 0xFFFFFFFF,
        "registers": after,
        "below": bytes(below),
        "above": bytes(above),
        "stack": stack,
        "esp": esp,
    }


def word(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


OBSERVABLES = ("target", "eax", "registers", "below", "above", "stack", "esp")

MUTATIONS = ("thunk_not_taken", "import_called_twice", "a_word_popped_first",
             "eax_cleared_before_the_jump", "answer_lost", "answer_is_the_callers_eax",
             "registers_dropped", "ebp_reset", "scratch_written", "words_above_zeroed",
             "entry_word_replaced", "esp_off_by_four", "esp_not_restored")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, tuple) and isinstance(want, tuple):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return describe(key + f"[{index}]", a, b)
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, list) and isinstance(want, list):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}] got=0x{a & 0xFFFFFFFF:08x} want=0x{b & 0xFFFFFFFF:08x}"
        return None
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"{key} first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x}")
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed presets then random ones and compare against the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) <= max(count, 6):
        presets.append(random_preset(rng))
    for case_index, preset in enumerate(presets):
        answer = 0x1FACE000 + case_index * 0x10007          # never equal to a preset value
        got = rig.run(preset, answer, seed + case_index)
        want = model(preset, answer, pattern(seed + case_index), mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} "
                        f"{sorted(preset.items())} {key}: {difference}")
    return None


def check_import_name(exe):
    """Without a handler the harness reports the import by name, which is how this
    oracle ties the slot to WSACleanup instead of to its ordinal."""
    machine = emu.Emu(str(exe))
    resolved = machine.r32(IAT_SLOT)
    name, handler = machine.slots.get(resolved, ("?", None))
    if handler is not None:
        return None                                   # the harness grew a real stub for it
    try:
        machine.call(FUNC, limit=LIMIT)
    except SystemExit as err:
        if name in str(err):
            return None
        return f"the abort named {name!r} but not in its message"
    return "the call returned instead of naming the import"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = 3
    import_problem = check_import_name(exe)
    if import_problem:
        raise SystemExit(f"FAIL {import_problem}")
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed); slot {IAT_SLOT:08x} is WS2_32.dll!{IMPORT_NAME} "
          f"ordinal 116", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()