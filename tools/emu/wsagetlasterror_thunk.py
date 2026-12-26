r"""Verify FUN_006b0168 (wsagetlasterror_thunk) of game.exe 1.14d against a model
transcribed from its disassembly and the import table.

Run: cd tools/emu && .venv/bin/python wsagetlasterror_thunk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 006b0168

`FUN_006b0168` is six bytes at 0x6b0168..0x6b016d (`Disasm 0x6b0168 0x6b016e`,
2026-12-22), `ff 25 98 c5 6c 00`:

    006b0168  JMP dword ptr [0x6cc598]  ; ff 25 98 c5 6c 00   an indirect jump, no frame

The slot at 0x6cc598 is filled by the loader; pefile on this exe names its entry
`WS2_32.dll!WSAGetLastError` (imported by name), and under the emulator tools/emu/emu.py already
points it at one of its stub slots. Twenty-eight sites in 21 distinct functions call it — inside
d2d_socket_send_locked it follows a send that returned neither the requested count nor -1, and
the answer is stored straight into a socket struct field at [ESI + 0x34] — so the six bytes hand
over whatever arrived, the registers and any stack word, and give back the DLL function's answer."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x6B0168
IAT_SLOT = 0x6CC598                         # the slot this jump goes through
IMPORT_NAME = "WSAGetLastError"             # what that entry resolves to (pefile, WS2_32.dll)

NAME = "wsagetlasterror_thunk"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("ff2598c56c00")
SLOT_OPERAND = 0x6CC598                     # the address ff 25 names, read back out of the code

# A caller buffer: these sites push a pointer before the call, so one case family hands the
# thunk an address whose contents it must leave alone.
BUFFER_DWORDS = 12

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8          # the return word plus one stack word, as the call sites leave it
ESP_AFTER_RET = ENTRY_ESP + 4    # the DLL function's RET pops the return word

PASS_THROUGH = ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP")   # what the jump hands on
PRESERVED = ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")            # what it must hand back


def pattern(seed):
    """A block with no zero byte in it, so a stored zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(48))


def word(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class Rig:
    """One emulator: the import slot points at a handler that reports what the DLL function
    would have seen and answers with a value of its own; one caller buffer per case."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        if machine.r32(FUNC + 2) != SLOT_OPERAND:
            raise SystemExit(f"the indirect jump names {machine.r32(FUNC + 2):08x}, "
                             f"not {SLOT_OPERAND:08x}")
        self.resolved = machine.r32(IAT_SLOT)
        name, _handler = machine.slots.get(self.resolved, ("?", None))
        if name != IMPORT_NAME:
            raise SystemExit(f"the slot at {IAT_SLOT:08x} resolves to {name!r}, not {IMPORT_NAME!r}")
        self.events = ()
        self.answer = 0
        self.buffer = machine.alloc(4 * BUFFER_DWORDS)
        machine.slots[self.resolved] = (IMPORT_NAME, self.on_resolved)

    def on_resolved(self, machine):
        """What the import saw: ESP where the jump left it, the return word above it and
        every register as they arrived; then an answer of our own."""
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        registers = tuple(machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PASS_THROUGH)
        self.events = ((esp - ENTRY_ESP, machine.r32(esp)), registers)
        return (self.answer, 0)                  # an answer and no stack words to clean

    def run(self, preset, answer, seed):
        """Call the thunk with one value in each register and one stack word pointing at a
        caller buffer, then read back what it left."""
        machine = self.machine
        self.answer, self.events = answer, ()
        data = pattern(seed)
        below_at = ENTRY_ESP - 16
        above_at = ENTRY_ESP
        machine.mu.mem_write(below_at, data[:16])
        machine.mu.mem_write(above_at, data[16:32])
        buffer_image = data[32:]
        machine.mu.mem_write(self.buffer, buffer_image)
        regs = {"EAX": preset["eax"], "EBX": preset["ebx"], "EBP": preset["ebp"],
                "ESI": preset["esi"], "EDI": preset["edi"]}
        holds = preset["with_buffer"]
        self.arg_word = self.buffer if holds else 0
        result = machine.call(FUNC, self.arg_word,
                              ecx=self.buffer if holds else preset["ecx"],
                              edx=preset["edx"], regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "target": self.events,
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PRESERVED],
            "frame": bytes(machine.read(below_at, 16)),
            "above": bytes(machine.read(above_at, 16)),
            "buffer": bytes(machine.read(self.buffer, len(buffer_image))),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_presets():
    """Three caller-shaped presets: its sites take no arguments and store the answer into a
    socket struct field, yet some calls arrive under a full register set from earlier send or
    connect work, so the first case hands two live pointers over in registers and another keeps
    a nonzero EBP."""
    return [
        {"eax": 0x2A, "ebx": 0, "ecx": 0x7BC850, "edx": 0, "esi": 0, "edi": 0, "ebp": 0,
         "with_buffer": False},
        {"eax": 0xFFFFFFFF, "ebx": 0xDEADBEEF, "ecx": 0x12345678, "edx": 0x9ABCDEF0,
         "esi": 0x007BC850, "edi": 0x0BADC0DE, "ebp": 0, "with_buffer": True},
        # an EBP the thunk must hand back untouched, with a buffer in its place
        {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF,
         "with_buffer": True},
    ]


def random_presets(rng):
    return [{"eax": rng.getrandbits(32),
             "ebx": rng.choice((0, 1)) if rng.randrange(3) == 0 else rng.getrandbits(32),
             "ecx": rng.getrandbits(32), "edx": rng.getrandbits(32), "esi": rng.getrandbits(32),
             "edi": rng.getrandbits(32), "ebp": rng.choice([0x7FFE1234, rng.getrandbits(32)]),
             "with_buffer": bool(rng.randrange(2))} for _ in range(6)]


def model(preset, answer, data, arg_word, mutation=None):
    """What the thunk should do from its six bytes and the case inputs only: the import is
    reached with every register as it arrived and its answer comes back."""
    passed = dict(preset)
    if preset["with_buffer"]:                    # the buffer stands in for ECX and the slot
        passed["ecx"] = arg_word
    registers_at_target = tuple(passed[name.lower()] for name in PASS_THROUGH)
    target = ((0, emu.RET_MAGIC & 0xFFFFFFFF), registers_at_target)

    if mutation == "thunk_not_taken":            # as if the JMP fell through into nothing
        target = ()
    elif mutation == "import_called_twice":      # as if it reached the import twice
        target = (target, target)
    elif mutation == "a_word_popped_first":      # as if it left the stack below itself
        target = ((-4, emu.RET_MAGIC & 0xFFFFFFFF), registers_at_target)
    elif mutation == "eax_cleared_before_the_jump":
        target = ((0, emu.RET_MAGIC & 0xFFFFFFFF), (0,) + registers_at_target[1:])
    elif mutation == "return_word_not_magic":    # as if the import saw no return word
        target = ((0, 0), registers_at_target)

    eax = answer
    if mutation == "answer_lost":                # as if it answered zero instead
        eax = 0
    elif mutation == "answer_is_the_callers_eax":   # as if it kept what arrived in EAX
        eax = preset["eax"]

    after = [passed[name.lower()] for name in PRESERVED]
    if mutation == "registers_dropped":          # as if the jump cleared them on its way out
        after = [0] * len(after)
    elif mutation == "ebp_reset":                # as if EBP came back at zero
        after = [value if name != "EBP" else 0 for name, value in zip(PRESERVED, after)]

    frame = data[:16]
    above = word(emu.RET_MAGIC) + word(arg_word) + data[24:32]  # the return word, the slot and its frame
    if mutation == "frame_written":              # as if it stored under its entry ESP
        frame = bytearray(frame)
        frame[0] = 0
    elif mutation == "words_above_zeroed":       # as if it wrote over the caller's words
        above = b"\0" * len(above)
    buffer_image = data[32:]
    if mutation == "buffer_written" and preset["with_buffer"]:   # as if it filled the buffer
        buffer_image = bytearray(buffer_image)
        buffer_image[0] = 0

    stack = word(answer if mutation == "entry_word_replaced" else emu.RET_MAGIC)  # noqa: F841
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":            # as if it cleaned an extra word
        esp += 4
    elif mutation == "esp_not_restored":         # as if the call never unwound
        esp -= 4

    return {
        "target": target,
        "eax": eax & 0xFFFFFFFF,
        "registers": after,
        "frame": bytes(frame),
        "above": bytes(above),
        "buffer": buffer_image if isinstance(buffer_image, bytearray) else bytes(buffer_image),
        "stack": stack,
        "esp": esp,
    }


OBSERVABLES = ("target", "eax", "registers", "frame", "above", "buffer", "stack", "esp")

MUTATIONS = ("thunk_not_taken", "import_called_twice", "a_word_popped_first",
             "eax_cleared_before_the_jump", "return_word_not_magic", "answer_lost",
             "answer_is_the_callers_eax", "registers_dropped", "ebp_reset", "frame_written",
             "words_above_zeroed", "buffer_written", "entry_word_replaced", "esp_off_by_four",
             "esp_not_restored")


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
                return f"{key}[{index}] got=0x{a & 0xFFFFFFFF:08x} want=0x{b & 0xFFFFFFFF:08x}" \
                    if isinstance(a, int) else f"{key}[{index}] got={a!r} want={b!r}"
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
    while len(presets) < max(count, 6):
        presets.extend(random_presets(rng))
    presets = presets[:max(count, 6)]
    for case_index, preset in enumerate(presets):
        answer = 0x1FACE000 + case_index * 0x10007          # never equal to a preset value
        got = rig.run(preset, answer, seed + case_index)
        want = model(preset, answer, pattern(seed + case_index), rig.arg_word, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} buffer={preset['with_buffer']} "
                        f"{key}: {difference}")
    return None


def check_import_name(exe):
    """Without a handler the harness reports the import by name, which is how this oracle
    ties the slot to WS2_32.dll!WSAGetLastError instead of leaving it a name."""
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
          f"({fixed} of them fixed); slot {IAT_SLOT:08x} is WS2_32.dll!{IMPORT_NAME}",
          flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()