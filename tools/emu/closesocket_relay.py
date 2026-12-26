r"""Verify FUN_0040d880 (closesocket_relay) of game.exe 1.14d against a model
transcribed from its disassembly and the import table.

Run: cd tools/emu && .venv/bin/python closesocket_relay.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0040d880

`FUN_0040d880` is seven bytes at 0x40d880..0x40d886 (`Disasm 0x40d880 0x40d887`,
2026-12-22), `51 e8 a6 28 2a 00 c3`:

    0040d880  push ecx                      ; the descriptor in ECX becomes one stack word
    0040d881  call 0x006b012c               ; that thunk is JMP dword ptr [0x6cc5a4] ...
    0040d886  ret                           ; ... reaching the import with the word below it

The slot at 0x6cc5a4 is filled by the loader; pefile on this exe names its entry
`WS2_32.dll!closesocket` (imported by name, ordinal 3 in the table), and under the emulator
tools/emu/emu.py already points it at one of its stub slots. Seventeen sites in ten distinct
functions call it — d2d_qs_close_client loads a descriptor from a client record into ECX, calls
this relay and stores the answer — so the relay hands over ECX as the one stack word under the
import and gives back whatever the DLL function answered."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x40D880                            # push ecx; call 0x6b012c; ret
CHAIN_FUNC = 0x6B012C                      # the thunk this wrapper calls: JMP dword ptr [0x6cc5a4]
IAT_SLOT = 0x6CC5A4                         # the slot that chain jump goes through
IMPORT_NAME = "closesocket"                # what that entry resolves to (pefile, WS2_32.dll)

NAME = "closesocket_relay"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("51e8a6282a00c3")     # push ecx; call rel32(0x6b012c); ret
CHAIN_STOCK = bytes.fromhex("ff25a4c56c00")    # the six bytes at CHAIN_FUNC
SLOT_OPERAND = 0x6CC5A4                     # the address the chain jump names, read back out of its code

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
        if bytes(machine.read(CHAIN_FUNC, len(CHAIN_STOCK))) != CHAIN_STOCK:
            raise SystemExit(f"the call target is not the {len(CHAIN_STOCK)} bytes at "
                             f"{CHAIN_FUNC:08x} the oracle rebuilds")
        if machine.r32(CHAIN_FUNC + 2) != SLOT_OPERAND:
            raise SystemExit(f"the chain jump names {machine.r32(CHAIN_FUNC + 2):08x}, "
                             f"not {SLOT_OPERAND:08x}")
        self.resolved = machine.r32(IAT_SLOT)  # the STUB address this slot currently holds
        name, _handler = machine.slots.get(self.resolved, ("?", None))
        if name != IMPORT_NAME:
            raise SystemExit(f"the slot at {IAT_SLOT:08x} resolves to {name!r}, not {IMPORT_NAME!r}")
        self.events = ()
        self.answer = 0
        self.buffer = machine.alloc(4 * BUFFER_DWORDS)
        machine.slots[self.resolved] = (IMPORT_NAME, self.on_resolved)

    def on_resolved(self, machine):
        """What the import saw: ESP one call-word below where the relay left its push, the
        wrapper's return address at that top of stack and every register as they arrived; then
        an answer of our own and one argument word cleaned, as a stdcall callee does."""
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        registers = tuple(machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PASS_THROUGH)
        self.events = ((esp - ENTRY_ESP, machine.r32(esp)), registers)
        return (self.answer, 1)                  # an answer and the one argument word cleaned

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
    """Three caller-shaped presets: its sites load a descriptor into ECX and call through the
    relay, so each case lets one preset value ride down as the pushed word while another keeps a
    nonzero EBP."""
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
    pushed = passed["ecx"] & 0xFFFFFFFF          # what the relay pushes as the one stack word
    back_into_relay = (FUNC + 6) & 0xFFFFFFFF   # the return address the CALL leaves above that push
    registers_at_target = tuple(passed[name.lower()] for name in PASS_THROUGH)
    target = ((-8, back_into_relay), registers_at_target)

    if mutation == "thunk_not_taken":            # as if the CALL fell through into nothing
        target = ()
    elif mutation == "import_called_twice":      # as if it reached the import twice
        target = (target, target)
    elif mutation == "a_word_popped_first":      # as if the relay's push landed one word deeper
        target = ((-12, back_into_relay), registers_at_target)
    elif mutation == "eax_cleared_before_the_jump":
        target = ((-8, back_into_relay), (0,) + registers_at_target[1:])
    elif mutation == "return_word_not_magic":    # as if the push had not happened and the import saw the harness's word instead
        target = ((0, emu.RET_MAGIC & 0xFFFFFFFF), registers_at_target)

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

    frame = data[:8] + word((FUNC + 6) & 0xFFFFFFFF) + word(pushed)
    # the CALL's return address and the pushed descriptor occupy the two dwords below the entry ESP
    above = word(emu.RET_MAGIC) + word(arg_word) + data[24:32]  # the return word, the call's own word and the frame above it
    if mutation == "frame_written":              # as if it stored over the pushed word too
        frame = bytearray(frame)
        frame[-4] = 0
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
    ties the slot to WS2_32.dll!closesocket through the chain instead of leaving it a name."""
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