# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00513af0 (sound_3d_release) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python sound_3d_release.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00513af0

`FUN_00513af0` (82 bytes, 0x513af0..0x513b41) is the plain `ret` that lets the
sound module drop its three 3D interfaces. frontier-ring.md records that
`sound_init` writes `DAT_00881744` from a `[vtbl+0xc]` CreateSoundBuffer and
`DAT_00881740` and `DAT_008816d8` from two `[vtbl+0]` QueryInterface calls (the
records `0x6de3d0`, IDirectSound3DListener, and `0x6de410`, the 3D manager), and
runs this on any failure in that chain; `shutdown_881764` calls it as well.
`XrefsTo 0x513af0` on 2026-12-22 lists three call sites: `FUN_00514060` at
0x51407a and `FUN_005140d0` at 0x51445a and 0x5144f9.

    00513af0  MOV EAX,dword ptr [0x008816d8]  ; the listener
    00513af5  TEST EAX,EAX
    00513af7  JZ 0x00513b0b                   ; a null one is skipped
    00513af9  MOV ECX,dword ptr [EAX]         ; its vtable
    00513afb  MOV EDX,dword ptr [ECX + 0x8]   ; IUnknown::Release
    00513afe  PUSH EAX                        ; the object, as thiscall ECX and one word
    00513aff  CALL EDX
    00513b01  MOV dword ptr [0x008816d8],0x0
    00513b0b  MOV EAX,dword ptr [0x00881740]  ; the 3D manager
    00513b10  TEST EAX,EAX
    00513b12  JZ 0x00513b26
    00513b14  MOV ECX,dword ptr [EAX]
    00513b16  MOV EDX,dword ptr [ECX + 0x8]
    00513b19  PUSH EAX
    00513b1a  CALL EDX
    00513b1c  MOV dword ptr [0x00881740],0x0
    00513b26  MOV EAX,dword ptr [0x00881744]  ; the 3D buffer
    00513b2b  TEST EAX,EAX
    00513b2d  JZ 0x00513b41
    00513b2f  MOV ECX,dword ptr [EAX]
    00513b31  MOV EDX,dword ptr [ECX + 0x8]
    00513b34  PUSH EAX
    00513b35  CALL EDX
    00513b37  MOV dword ptr [0x00881744],0x0
    00513b41  RET

Three blocks of the same five instructions, one per global, in that order. Each
non-null pointer is released through its own vtable's slot +8 with the pointer in
ECX and the same pointer as the one stack word, and its global then reads 0; a
null pointer is skipped and leaves its global at 0. The entry takes no argument
and answers nothing.

The oracle gives each global its own stand-in object with its own vtable, and
plants a stub in slots +4, +8 and +0xc of that vtable so a wrong slot shows up as
a call to the wrong stub. The expected log and the three globals come from the
case's inputs alone; nothing is read back from the hooks.
"""
import argparse
import hashlib
import itertools
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x513AF0
LISTENER, MANAGER, BUFFER = 0x8816D8, 0x881740, 0x881744   # the order the entry works in
GLOBAL_NAME = {LISTENER: "listener", MANAGER: "manager", BUFFER: "buffer"}
SLOTS = (0x4, 0x8, 0xC)                                    # only +8 is the one it calls
LIMIT = 20_000


class Rig:
    """One emulator with a stand-in object and vtable per global."""

    def __init__(self, exe):
        machine = emu.Emu(str(exe))
        self.machine = machine
        self.calls = []
        self.objects = {}
        for name in (LISTENER, MANAGER, BUFFER):
            block = machine.alloc(4)          # the object: its first dword is the vtable
            vtable = machine.alloc(0x20)      # slots 0..7; +4, +8 and +0xc carry stubs
            machine.w32(block, vtable)
            self.objects[name] = (block, vtable)
            for slot in SLOTS:
                stub = machine.alloc(8)
                machine.hook(stub, self.release_of(name, slot), 1)   # one stack word on ECX
                machine.w32(vtable + slot, stub)       # after the hook: it rewrites the first bytes

    def release_of(self, name, slot):
        def release(machine):
            self.calls.append((GLOBAL_NAME[name], slot,
                               machine.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF,
                               machine.arg(0)))
            return 0
        return release

    def run(self, listener, manager, buffer):
        """Point the three globals at stand-in objects (or at nothing) and call
        the entry."""
        machine = self.machine
        self.calls = []
        for name, value in ((LISTENER, listener), (MANAGER, manager), (BUFFER, buffer)):
            machine.w32(name, 0 if not value else self.objects[name][0])

        machine.call(FUNC, limit=LIMIT)
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the plain RET did not unwind to a real return")
        # A release only reads the object's vtable pointer and the vtable's slot,
        # so the stand-ins keep their shape.
        for block, vtable in self.objects.values():
            if machine.r32(block) != vtable:
                raise SystemExit(f"the object at {block:#x} lost its vtable pointer")
        return (list(self.calls),
                tuple(machine.r32(x) for x in (LISTENER, MANAGER, BUFFER)))


def model(case, objects, vtables, mutation=None):
    """What the entry should do, from the case's inputs only: the release log and
    the three globals afterwards. ``objects`` maps a global to the stand-in the
    rig puts there and ``vtables`` to the vtable that stand-in holds."""
    listener, manager, buffer = case
    ordered = (("listener", LISTENER, listener), ("manager", MANAGER, manager),
               ("buffer", BUFFER, buffer))
    # A case names a global with a truthy word; the rig puts that global's own
    # stand-in there, so the model reads the same pointer the machine does.
    ordered = tuple((name, address, objects[address] if value else 0)
                    for name, address, value in ordered)
    if mutation == "order_manager_first":                 # bug: the manager goes first
        ordered = (ordered[1], ordered[0], ordered[2])
    elif mutation == "order_buffer_first":                # bug: the buffer goes first
        ordered = (ordered[2], ordered[1], ordered[0])

    slot = 0x8
    if mutation == "slot_plus_four":                      # bug: the wrong vtable slot
        slot = 0x4
    elif mutation == "slot_plus_c":
        slot = 0xC

    calls, after = [], {name: 0 for name, _address, _value in ordered}
    for name, address, value in ordered:
        if mutation == "skip_listener" and name == "listener":
            continue                                      # bug: the listener is never released
        if mutation == "skip_buffer" and name == "buffer":
            continue                                      # bug: the buffer is never released
        if not value:
            after[name] = 0                               # skipped: the global stays 0
            continue
        # MOV ECX,[EAX] at 0x513b2f loads the object's vtable, so the entry
        # calls Release with the vtable in ECX and the object as its word.
        ecx = value if mutation == "ecx_not_object" else vtables[address]
        word = 0 if mutation == "word_not_object" else value
        calls.append((name, slot, ecx, word))
        if mutation == "keep_released" and name == "manager":
            after[name] = value                           # bug: the manager's global stays set
        else:
            after[name] = 0
    return calls, (after["listener"], after["manager"], after["buffer"])


MUTATIONS = ("order_manager_first", "order_buffer_first", "skip_listener",
             "skip_buffer", "keep_released", "slot_plus_four", "slot_plus_c",
             "ecx_not_object", "word_not_object")


def fixed_cases():
    """Every null / present combination of the three globals."""
    return [(a, b, c) for a, b, c in itertools.product((None, 0x1000, 0x2000, 0x3000), repeat=3)]


def random_case(rng):
    """Random pointers, some null and some with the high word set."""
    def word():
        if rng.randrange(4) == 0:
            return None
        return rng.choice((0x80000000, 0xFFFF0000, rng.getrandbits(31)))
    return (word(), word(), word())


def describe(got, want):
    if len(got) != len(want):
        return f"{len(got)} calls, want {len(want)}: got {got!r} want {want!r}"
    for index, (g, w) in enumerate(zip(got, want)):
        if g != w:
            return f"call {index}: got {g!r} want {w!r}"
    return f"globals: got {tuple(hex(v) for v in got)} want {tuple(hex(v) for v in want)}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got_calls, got_globals = rig.run(*case)
        objs = {n: o[0] for n, o in rig.objects.items()}
        vtables = {n: o[1] for n, o in rig.objects.items()}
        want_calls, want_globals = model(case, objs, vtables, mutation)
        if (got_calls, got_globals) != (want_calls, want_globals):
            where = describe(got_calls, want_calls) if got_calls != want_calls \
                else describe(got_globals, want_globals)
            return (f"case {number} FUN_{FUNC:08x} inputs "
                    f"{tuple(hex(v) if v is not None else None for v in case)}: {where}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} sound_3d_release ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()