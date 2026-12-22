# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00414930 (reg_key_prefix) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python reg_key_prefix.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00414930

`FUN_00414930` (87 bytes, 0x414930..0x414986) writes the registry key prefix a
Storm settings call works under into a caller's buffer. It takes three stack
words and ends on `RET 0xc`: `[EBP + 8]` the flags, `[EBP + 0xc]` the destination
buffer and `[EBP + 0x10]` the buffer's size. `XrefsTo 0x414930` on 2026-12-22
lists three call sites, and each pushes the same triple -- the flags, the address
of a 0x104-byte stack buffer and the constant 0x104: `FUN_00414990` at 0x4149d4,
`reg_load_value` (FUN_00414b00) at 0x414b59 and `reg_set_value` (FUN_00414c70) at
0x414cab. Each of them concatenates the subkey onto the buffer afterwards, so the
prefix is what this entry contributes.

    00414930  PUSH EBP
    00414931  MOV EBP,ESP
    00414933  MOV ECX,dword ptr [EBP + 0xc]   ; the destination buffer
    00414936  MOV EDX,dword ptr [EBP + 0x10]  ; the buffer's size
    00414939  PUSH ESI
    0041493a  MOV EAX,ECX
    0041493c  NEG EAX
    0041493e  SBB EAX,EAX                     ; -1 when the buffer is zero
    00414940  MOV ESI,EDX
    00414942  NEG ESI
    00414944  SBB ESI,ESI                     ; -1 when the size is zero
    00414946  AND EAX,ESI
    00414948  POP ESI
    00414949  JNZ 0x00414958                  ; both nonzero: write the prefix
    0041494b  PUSH 0x57                       ; the invalid-parameter line
    0041494d  CALL 0x0041c340                 ; Storm's set-last-error
    00414952  XOR EAX,EAX
    00414954  POP EBP
    00414955  RET 0xc
    00414958  TEST byte ptr [EBP + 0x8],0x2   ; the flags' low byte
    0041495c  PUSH EDX                        ; the size
    0041495d  JZ 0x00414973
    0041495f  PUSH 0x6cef50                   ; "Software\\Battle.net\\"
    00414964  PUSH ECX                        ; the buffer
    00414965  CALL 0x004135d0                 ; the bounded copy (dst, src, n)
    0041496a  MOV EAX,0x1
    0041496f  POP EBP
    00414970  RET 0xc
    00414973  PUSH 0x6cef2c                   ; "Software\\Blizzard Entertainment\\"
    00414978  PUSH ECX                        ; the buffer
    00414979  CALL 0x004135d0
    0041497e  MOV EAX,0x1
    00414983  POP EBP
    00414984  RET 0xc

The null test is the pair's sign trick: `NEG` sets the carry flag for a nonzero
value and `SBB reg,reg` turns that into -1, so each word contributes -1 when it
is nonzero and 0 when it is zero. `AND` of the two is nonzero only when both the
buffer and the size are nonzero, and the fall-through -- a zero buffer or a zero
size -- reports line 0x57 through `FUN_0041c340` (Storm's set-last-error,
unnamed-frontier.md) and answers 0 with the buffer untouched.

With both nonzero, bit 1 of the flags word picks the prefix: `0x6cef50`,
`Software\Battle.net\`, when that bit is set, else `0x6cef2c`,
`Software\Blizzard Entertainment\` (both dumped from the image on 2026-12-22).
`FUN_004135d0` then copies that prefix into the buffer bounded by the size
(bnclient.md:185 records it as `(dst, src, n)`, cut at n - 1 bytes and NUL
terminated), and the answer is 1.

`reg_load_value` and `reg_set_value` document the same flag 2 as the Battle.net
key, which agrees with the bit this entry tests.

The oracle hooks the copy so it writes into the buffer the way the real one does,
and hooks the error reporter as a recorder. Each case's observables are the
ordered call log, the 0x140 bytes of the destination window and the answer. The
window starts filled with a poison byte, so a case that takes the error path
leaves it visibly untouched, and a copy that writes short of its destination
still shows up. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x414930
COPY = 0x4135D0                              # FUN_004135d0(dst, src, n)
SET_LAST_ERROR = 0x41C340                    # FUN_0041c340(line), Storm's error
BATTLE_NET = 0x6CEF50                        # "Software\Battle.net\"
BLIZZARD = 0x6CEF2C                          # "Software\Blizzard Entertainment\"
PREFIX_TEXT = {BATTLE_NET: b"Software\\Battle.net\\",
               BLIZZARD: b"Software\\Blizzard Entertainment\\"}
BUFFER_SIZE = 0x104                          # the callers' stack buffer
BUFFER_BASE = 0x20000000                     # where the rig puts the destinations
BUFFER_STRIDE = 0x200
WINDOW = 0x140                               # the bytes read back per destination
LIMIT = 20_000
POISON = 0xA5                                # a fill with no zero byte in it


def _u32(value):
    return value & 0xFFFFFFFF


def model(case, mutation=None):
    """What the entry should do, from the case's inputs only: the call log and
    the answer. The buffer's bytes follow from the copy's arguments."""
    flags, destination, size = case
    if mutation == "destination_zero_only":                 # bug: only the buffer is tested
        missing = destination == 0
    elif mutation == "size_zero_only":                      # bug: only the size is tested
        missing = size == 0
    elif mutation == "both_required":                       # bug: AND instead of OR
        missing = destination == 0 and size == 0
    else:
        missing = destination == 0 or size == 0
    if missing:
        return [("error", 0x57)], 0

    prefix = BLIZZARD
    if flags & 0x2:
        prefix = BATTLE_NET
    if mutation == "prefix_swapped":                        # bug: the other prefix
        prefix = BATTLE_NET if prefix is BLIZZARD else BLIZZARD
    elif mutation == "battle_net_never":                    # bug: bit 1 never picks it
        prefix = BLIZZARD
    elif mutation == "prefix_bit_zero":                     # bug: bit 0 instead of bit 1
        prefix = BATTLE_NET if flags & 0x1 else BLIZZARD

    bound = size
    if mutation == "bound_is_maximum":                      # bug: the size is ignored
        bound = 0xFFFFFFFF
    elif mutation == "bound_off_by_one":                    # bug: one byte less room
        bound = _u32(size) - 1

    return [("copy", destination, prefix, _u32(bound))], \
        0 if mutation == "answer_zero" else 1


class Rig:
    """One emulator for many cases: a window of destination buffers, a flags
    word and a size per case, with the copy hooked so it writes and the error
    reporter hooked as a recorder."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        self.log = []

    def install(self):
        machine = self.machine

        def copy(current):
            """FUN_004135d0: record (destination, source, size) and write the
            truncated prefix the real one would. It is a cdecl call, so its
            three words sit above the return address."""
            base = _u32(current.mu.reg_read(UC_X86_REG_ESP)) + 4
            destination, source, size = (current.r32(base), current.r32(base + 4),
                                         current.r32(base + 8))
            self.log.append(("copy", destination, source, size))
            text = bytes(machine.read(source, 0x40)).split(b"\0")[0]
            machine.mu.mem_write(destination, (text + b"\0")[:max(1, _u32(size))])
            return 0

        def report(current):
            """FUN_0041c340: record the line it was handed."""
            base = _u32(current.mu.reg_read(UC_X86_REG_ESP)) + 4
            self.log.append(("error", current.r32(base)))
            return 0

        machine.hook(COPY, copy, 3)
        machine.hook(SET_LAST_ERROR, report, 1)

    def run(self, case):
        """Build the case, call the entry and read back the window and EAX. The
        window starts at the first mapped byte so a zero destination is covered
        too."""
        machine = self.machine
        self.log = []
        flags, destination, size = case
        span = max(destination, BUFFER_BASE) - BUFFER_BASE + WINDOW
        machine.mu.mem_write(BUFFER_BASE, bytes([POISON]) * span)
        machine.call(FUNC, flags, destination, size, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET 0xc did not unwind to a real return")
        window = bytes(machine.read(BUFFER_BASE, span))
        return (list(self.log), window, _u32(machine.mu.reg_read(UC_X86_REG_EAX)))


def expected_window(log, destination):
    """The window the recorded copy leaves: its source string cut at the size it
    was given and NUL terminated, over the poison fill (bnclient.md:185). The
    window starts at the first mapped byte, so a zero destination lands at its
    start."""
    out = bytearray(bytes([POISON]) * (WINDOW + max(0, destination - BUFFER_BASE)))
    for entry in log:
        if entry[0] == "copy":
            _name, target, source, size = entry
            text = PREFIX_TEXT[source]
            data = (text + b"\0")[:max(1, _u32(size))]
            offset = target - BUFFER_BASE
            out[offset:offset + len(data)] = data
    return bytes(out)


def describe(got, want):
    if got[0] != want[0]:
        if len(got[0]) != len(want[0]):
            return (f"{len(got[0])} calls, want {len(want[0])}: "
                    f"got {got[0]!r} want {want[0]!r}")
        for index, (g, w) in enumerate(zip(got[0], want[0])):
            if g != w:
                return f"call {index}: got {g!r} want {w!r}"
    if got[1] != want[1]:
        first = next((i for i, (g, w) in enumerate(zip(got[1], want[1])) if g != w), 0)
        return (f"the window differs at +{first:#x}: got {got[1][first:first + 16].hex()} "
                f"want {want[1][first:first + 16].hex()}")
    return f"eax {got[2]:#x} want {want[2]:#x}"


MUTATIONS = ("destination_zero_only", "size_zero_only", "both_required",
             "prefix_swapped", "battle_net_never", "prefix_bit_zero",
             "bound_is_maximum", "bound_off_by_one", "answer_zero")


def fixed_cases():
    """Both words nonzero with each prefix bit, a size shorter than the prefix,
    a size of one byte and one zero word per side."""
    return [
        (0x100, BUFFER_BASE, 0x104),                # bit 1 clear: the Blizzard prefix
        (0x102, BUFFER_BASE + BUFFER_STRIDE, 0x104),   # bit 1 set: the Battle.net prefix
        (0x100, BUFFER_BASE + 2 * BUFFER_STRIDE, 0x10),   # a size shorter than the prefix
        (0x102, BUFFER_BASE + 3 * BUFFER_STRIDE, 1),     # one byte: the NUL only
        (0x100, 0, 0x104),                          # a zero destination
        (0x100, BUFFER_BASE + 4 * BUFFER_STRIDE, 0),    # a zero size
    ]


def random_case(rng):
    """A flags word whose bit 1 is random, a random size and a destination that
    is zero now and then."""
    flags = rng.getrandbits(31) | 0x40000000
    if rng.randrange(4) == 0:
        flags &= ~0x2
    size = 0 if rng.randrange(8) == 0 else rng.randrange(1, BUFFER_SIZE + 1)
    destination = 0 if rng.randrange(8) == 0 \
        else BUFFER_BASE + rng.randrange(8) * BUFFER_STRIDE
    return (flags, destination, size)


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rig.install()
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got_log, got_window, got_eax = rig.run(case)
        want_log, want_eax = model(case, mutation)
        want_window = expected_window(want_log, case[1] or BUFFER_BASE)
        if (got_log, got_window, got_eax) != (want_log, want_window, want_eax):
            return (f"case {number} FUN_{FUNC:08x} inputs "
                    f"{tuple(hex(v) for v in case)}: "
                    f"{describe((got_log, got_window, got_eax), (want_log, want_window, want_eax))}")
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} reg_key_prefix "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()