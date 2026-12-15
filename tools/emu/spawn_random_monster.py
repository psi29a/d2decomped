# SPDX-License-Identifier: GPL-3.0-or-later
"""The random-monster spawn of game.exe 1.14d, against a model from its
disassembly and probes.

Run: cd tools/emu && .venv/bin/python spawn_random_monster.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005b3570

`FUN_005b3570` (291 bytes, `0x5b3570..0x5b3693`, fastcall `ECX` a unit and
`EDX` a room plus two stack words, `RET 0x8`) is what missiles.md line 1147
calls the spawn of message 39 ("spawns a random monster at the missile's
position in its room"). It picks an entry of the level record's monster list
and places through `FUN_005b2a00`. The order:

    005b3582  CALL 0x0061a1b0            ; room -> level id (hooked, scripted)
    005b3588  CALL 0x0061db70            ; level record (hooked, a fake Levels row)
    005b358f  MOV AL,[EBX + 0x33]        ; N; zero takes the first assert (id 0x4f0)
    005b35c3  CALL 0x0045c3e0            ; seed_rand_below([room+0x6c], N): start index in [0, N)
              at each attempt ESI walks (start + attempts + 1) mod N; word = MOVSX [EBX + 0x36 + ESI*2]
              ECX = word out of [0, [+0xa80]) ? null : [[+0xa78] + word * 0x1a8]
    005b3616  TEST byte ptr [ECX + 0xc], DAT_6ce268   ; bit set selects; else attempts < N retries
    005b3638  the scan ran out -> the second assert (id 0x507); both asserts report through
              FUN_00408a60 with DAT_0x6cc837 and then end in FUN_00681e09(-1)
    pack at 005b3647, record in [EBP-0x34]: unit, room, 0, the selected word, 1, 0,
              stack word a, stack word b, 5, then a two-byte zero word
    005b367f  CALL FUN_005b2a00(record); the answer is (result != 0)

Two probes on 2026-12-14 fixed what reading alone left open: an entry outside
`[0, count)` dereferences null at `TEST byte ptr [ECX + 0xc]` (`0x5b3616`, a
read of address 0xc), so the fuzzer draws in-range entries only; and both
assert ids were seen (0x4f0 with N = 0, 0x507 with a scan that runs out).

The observables of a case are the outcome kind (success or one of the two fatal
ids), the assert and report sequences, the 40-byte record handed to
`FUN_005b2a00`, the room seed state after the call and, on success, the answer
plus `EAX`, `ECX` and `EDX`. The fixed cases walk the boundaries (an empty
count, a scan that runs out, each of the eight start indices of one list found
by seeding the LCG) with their own stack words and callback results; the random
cases draw any N up to 8, in-range entries, modes, states and stack words.
`seed_rand_below` runs for real, so the model reproduces its state advance.
Checks game.exe only: d2d has no counterpart of this spawn (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

FUNC = 0x5B3570
NAME = "spawn_random_monster"
ROOM_LEVEL_ID = 0x61A1B0                  # room -> level id (hooked, scripted)
LEVEL_RECORD = 0x61DB70                   # level id -> the Levels record (hooked, fake row)
PLACE = 0x5B2A00                          # the placement request dispatcher (hooked)
ASSERT_CALL = 0x408090                    # assert_caller_address(id): hook logs the pushed id
REPORT = 0x408A60                         # error_system_report(file, unaff): hook logs both words
FATAL_EXIT = 0x681E09                      # exit(-1); the function never returns from it
STATE_BASE = 0x744304                     # PTR_DAT_00744304: +0xa78 the object array, +0xa80 its count
MASK_ADDR = 0x6CE268                      # the object-mode mask byte read at 0x5b3611
ASSERT_EMPTY = 0x4F0
ASSERT_EXHAUSTED = 0x507
FILE_STRING = 0x6CC837
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec83ec3453568bf257568975f8894df4e8296c060050e8e3a506008bd88a"
                      "433384c0751f68f0040000e8f04ae5ff506837c86c00e8b554e5ff83c40c6aff"
                      "e854e80c0085f674058d4e6ceb0233c90fb6d0e8188eeaff0fb67b3385ff8bf0"
                      "c745fc000000007e548da42400000000a10443740083c6013bf77c0233f60fbf"
                      "54733685d27c183b90800a00007d108bca69c9a80100000388780a0000eb0233"
                      "c9a068e26c0084410c750d8b45fc83c0013bc78945fc7cb883faff750b5f5e33"
                      "c05b8be55dc20800397dfc7c0a6807050000e954ffffff8b4df833c0894dd08b"
                      "4d0c8945e08955d88b55f48945d4668945f08b4508894de88d4dccc745dc0100"
                      "0000c745ec050000008955cc8945e4e87cf3fffff7d85f1bc05ef7d85b8be55d"
                      "c20800")
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                  # the return word and the two stack arguments below it
WINDOW = 0x60                             # the fill under ENTRY_ESP; the record's last two bytes land in it
RESIDUE_AT = WINDOW - 0x12                # [-0xe], unwritten, sits this far into the fill
CALL_LIMIT = 100_000


def pattern(size, seed):
    """A block with no zero byte in it."""
    return bytes(((i * 7 + seed) & 0x7F | 0x80) for i in range(size))


def i32(value):
    """The signed 32-bit view of a raw dword, for the record's pack."""
    return struct.unpack("<i", struct.pack("<I", value & MASK))[0]


def draw_seed(state, count):
    """seed_rand_below (FUN_0045c3e0) on an 8-byte state: returns (index, new_state)."""
    if count <= 0:
        return 0, state
    low = state[0] & MASK
    product = low * 0x6AC690C5 + (state[1] & MASK)
    advanced = (product & MASK, (product >> 32) & MASK)
    # the high half is stored but zeroed before DIV ESI: the index comes from the low dword
    if count & (count - 1):
        return (product & MASK) % count, advanced
    return product & (count - 1), advanced


def seed_for(count, wanted):
    """A state whose first draw is `wanted` for a list of `count` entries."""
    for low in range(0x100):
        index, _ = draw_seed((low, 0xE5C39A7B), count)
        if index == wanted:
            return (low, 0xE5C39A7B)
    raise SystemExit(f"no seed draws {wanted} of {count}")


def expected(case, unit, room, mutation=None):
    """What the function should do for this case, from its inputs only."""
    count, entries, modes, object_count, state, a, b, r = case
    mask = MASK_ADDR_VALUE["mask"]
    residue = pattern(WINDOW, 3)[RESIDUE_AT:RESIDUE_AT + 2]
    base = {"block": None, "answer": None, "registers": {}, "state": state, "exit": None}
    if count == 0:
        wanted = ASSERT_EMPTY
        if mutation == "empty_id_is_exhausted":
            wanted = ASSERT_EXHAUSTED
        return dict(base, kind="fatal", asserts=(wanted,), reports=((FILE_STRING, 0),),
                    exit=0xFFFFFFFF)
    start, advanced = draw_seed(state, count)
    if mutation == "seed_state_untouched":
        advanced = state
    elif mutation == "draw_ignored":
        start = 0
    attempts = 0
    while True:
        # the loop pre-increments, so the first entry read is start + 1
        position = (start + attempts + 1) % count
        if mutation == "read_before_advance":
            position -= 1
        word = entries[position]
        if mutation == "mask_never_matches" or (modes[word] & mask) != 0:
            block = struct.pack("<9i", i32(unit), i32(room), 0, word, 1, 0, i32(a), i32(b), 5) + struct.pack("<H", 0) + residue
            if mutation == "record_a_is_b":
                block = block[0:24] + struct.pack("<ii", i32(b), i32(a)) + block[32:]
            elif mutation == "record_word_is_zero":
                block = block[0:12] + struct.pack("<i", 0) + block[16:]
            answer = int(r != 0) if mutation != "answer_passthrough" else r & MASK
            registers = {"eax": answer, "edx": unit,
                         "ecx": (ENTRY_ESP - 4 - 0x34) & MASK, "esp": ENTRY_ESP + 12}
            return dict(base, kind="success", asserts=(), reports=(), block=block,
                        answer=answer, registers=registers, state=advanced)
        attempts += 1
        if attempts >= count:
            wanted = ASSERT_EXHAUSTED
            if mutation == "exhausted_id_is_empty":
                wanted = ASSERT_EMPTY
            return dict(base, kind="fatal", asserts=(wanted,), reports=((FILE_STRING, 0),),
                        state=advanced, exit=0xFFFFFFFF)


MASK_ADDR_VALUE = {"mask": 1}               # overwritten per rig run from the machine

MUTATIONS = ("empty_id_is_exhausted", "seed_state_untouched", "draw_ignored",
             "read_before_advance", "mask_never_matches", "record_a_is_b",
             "record_word_is_zero", "answer_passthrough", "exhausted_id_is_empty")


def fixed_cases():
    """Thirteen shapes: the empty list, an exhausted scan, the eight start
    indices of one eight-entry list, two multi-hit lists, plus edge values."""
    entries8 = [0, 1, 2, 3, 4, 5, 6, 7]
    cases = []
    # every start index of an 8-entry list: the modes make exactly entry (start + 3) select
    for start in range(8):
        modes = [0] * 8
        modes[(start + 3) % 8] = 1            # mask bit 0 set, so only this object selects
        cases.append((8, entries8, modes, 8, seed_for(8, start),
                      (0xAAAA0000 + start) & MASK, (0xBBBB0000 - start) & MASK, 7))
    # two selectable entries: the drawn start 4 reaches entry 5, a zero start entry 2
    modes2 = [0] * 8
    modes2[2] = 1
    modes2[5] = 1
    cases.append((8, entries8, modes2, 8, seed_for(8, 4),
                  0x55550000, 0x66660000, 1))
    # two adjacent selectable entries at the drawn start 0: the normal scan picks
    # entry 1 first, a scan that reads before advancing picks entry 0
    modes3 = [0] * 8
    modes3[0] = 1
    modes3[1] = 1
    cases.append((8, entries8, modes3, 8, seed_for(8, 0),
                  0x77770000, 0x88880000, 5))
    # an empty list: the first assert, and a scan that runs out
    cases.append((0, [], [], 1, (1, 2), 0x11111111, 0x22222222, -1))
    cases.append((3, [0, 1, 2], [0] * 3, 3, (5, 6), 0x33333333, 0x44444444, 0))
    # one entry, selected at once with the callback answer zero
    cases.append((1, [2], [0, 0, 1, 0], 4, (7, 8), 0, MASK, 0))
    return cases


def random_case(rng):
    """A random N up to 8, in-range entries, modes, state and stack words."""
    count = rng.randrange(1, 9)
    object_count = rng.randrange(1, 9)
    entries = [rng.randrange(object_count) for _ in range(count)]
    modes = [rng.randrange(0x100) for _ in range(object_count)]
    if all(mode & 1 == 0 for mode in modes):      # keep a chance of the success path too
        modes[rng.randrange(object_count)] ^= rng.choice((1, 2, 4))
    state = (rng.getrandbits(32), rng.getrandbits(32))
    a, b = rng.getrandbits(32), rng.getrandbits(32)
    r = rng.choice((-1, 0, 1, 7, rng.getrandbits(31)))
    return (count, entries, modes, object_count, state, a, b, r)


class Rig:
    """One emulator; each case re-rolls the fake level, the room and the mask fill."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        MASK_ADDR_VALUE["mask"] = machine.mu.mem_read(MASK_ADDR, 1)[0]
        self.case = None
        self.asserts, self.reports, self.blocks, self.stopped = [], [], [], False
        self.exit_args = []
        machine.hook(ROOM_LEVEL_ID, self.on_level_id, 1)
        machine.hook(LEVEL_RECORD, lambda current: self.rec, 1)
        machine.hook(PLACE, self.on_place, 0)
        machine.hook(ASSERT_CALL, self.on_assert, 1)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 1)
        self.rec = machine.alloc(0x40)
        self.g = machine.alloc(0x1200)
        self.room = machine.alloc(0x100)
        self.unit = machine.alloc(0x40)
        self.objects = machine.alloc(0x1A8 * 8, zero=False)
        machine.w32(STATE_BASE, self.g)

    def on_level_id(self, current):
        """FUN_0061a1b0(room): the scripted level id."""
        return 9

    def on_place(self, current):
        """FUN_005b2a00(record): log the block, hand back this case's result."""
        self.blocks.append(bytes(current.mu.mem_read(current.mu.reg_read(UC_X86_REG_ECX), 40)))
        return self.case[7] & MASK

    def on_assert(self, current):
        """FUN_00408090(id): log the pushed id; the report takes what comes back."""
        self.asserts.append(current.arg(0) & MASK)
        return 0

    def on_report(self, current):
        """FUN_00408a60(file, unaff): log both words."""
        self.reports.append((current.arg(0) & MASK, current.mu.reg_read(UC_X86_REG_EAX) & MASK))
        return 0

    def on_exit(self, current):
        """FUN_00681e09(-1): the run stops here."""
        self.exit_args.append(current.arg(0) & MASK)
        self.stopped = True
        self.machine.mu.emu_stop()
        return 0

    def run(self, case):
        machine = self.machine
        mu = machine.mu
        self.case = case
        count, entries, modes, object_count, state, a, b, r = case
        self.asserts, self.reports, self.blocks, self.stopped = [], [], [], False
        self.exit_args = []
        fill = pattern(WINDOW, 3)
        mu.mem_write(ENTRY_ESP - WINDOW, fill)
        mu.mem_write(self.room + 0x6C, struct.pack("<II", *state))
        rec = bytearray(b"\xAB" * 0x40)
        rec[0x33] = count & 0xFF
        for index, word in enumerate(entries):
            rec[0x36 + 2 * index:0x38 + 2 * index] = struct.pack("<h", word)
        mu.mem_write(self.rec, bytes(rec))
        for index, mode in enumerate(modes[:object_count]):
            mu.mem_write(self.objects + index * 0x1A8 + 0xC, bytes([mode]) + b"\xFF" * 7)
        machine.w32(self.g + 0xA78, self.objects)
        machine.w32(self.g + 0xA80, object_count)
        answer = machine.call(FUNC, a, b, ecx=self.unit, edx=self.room, limit=CALL_LIMIT)
        result = {"kind": "fatal" if self.stopped else "success",
                  "asserts": tuple(self.asserts), "reports": tuple(self.reports),
                  "block": self.blocks[0] if self.blocks else None,
                  "answer": answer & MASK if not self.stopped else None,
                  "exit": self.exit_args[0] if self.exit_args else None,
                  "state": struct.unpack("<II", mu.mem_read(self.room + 0x6C, 8)),
                  "registers": {"eax": answer & MASK, "edx": mu.reg_read(UC_X86_REG_EDX) & MASK,
                                "ecx": mu.reg_read(UC_X86_REG_ECX) & MASK,
                                "esp": mu.reg_read(UC_X86_REG_ESP) & MASK}}
        return result


def describe(key, got, want):
    """A short line naming the first difference of two observables."""
    if key in ("block", "state", "asserts", "reports"):
        left = got if isinstance(got, tuple) or isinstance(got, bytes) else repr(got).encode()
        right = want if isinstance(want, tuple) or isinstance(want, bytes) else repr(want).encode()
        def item(value):
            return f"0x{value:02x}" if isinstance(value, int) else repr(value)
        for position in range(min(len(left), len(right))):
            if left[position] != right[position]:
                return (f"first difference at +{position}: got={item(left[position])} "
                        f"want={item(right[position])} (length {len(left)}/{len(right)})")
        return f"prefix equal, length got={len(left)} want={len(right)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, raw in enumerate(cases):
        got = rig.run(raw)
        want = expected(raw, rig.unit, rig.room, mutation)
        if got["kind"] != want["kind"]:
            return f"case {number} FUN_{FUNC:08x}: kind: got={got['kind']} want={want['kind']}"
        for key in ("asserts", "reports", "block", "exit"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x}: {key}: {describe(key, got[key], want[key])}")
        if want["kind"] == "success":
            for key in ("answer",):
                if got[key] != want[key]:
                    return f"case {number} FUN_{FUNC:08x}: answer: got=0x{got[key]:08x} want=0x{want[key]:08x}"
            for key, value in want["registers"].items():
                if got["registers"][key] != value & MASK:
                    return (f"case {number} FUN_{FUNC:08x}: register {key}: "
                            f"got=0x{got['registers'][key]:08x} want=0x{value & MASK:08x}")
        if got["state"] != want["state"]:
            return (f"case {number} FUN_{FUNC:08x}: seed state: got={tuple(hex(v) for v in got['state'])} "
                    f"want={tuple(hex(v) for v in want['state'])}")
    return None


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()