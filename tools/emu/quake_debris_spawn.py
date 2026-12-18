# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004ce850 (quake_debris_spawn) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python quake_debris_spawn.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004ce850

`FUN_004ce850` (0x4ce850..0x4ce9f6, 422 bytes) spawns the debris missile of a
quake tick. collision.md:2498 puts it in the Andariel quake-debris helpers with
`FUN_004ce530` and `FUN_004cecc0`, called from `FUN_004d5310` (andycontrol0);
`XrefsTo 0x4ce850` on 2026-12-18 lists that one call site, `004d53a0`.

    fastcall + three stack words, ret 0xc
    ECX  the unit (the owner)
    EDX  the missile the tick runs for
    [ebp+0x8]  row     (a0)  a Missiles.txt row id
    [ebp+0xc]  age     (a1)  the missile's age, the tick gate
    [ebp+0x10] frame   (a2)  FUN_004cc950's decal frame, the magnitude source

    row = a0
    if row < 0: return
    table = [0x744304]
    if row >= [table+0xb6c] or [table+0xb64] + row*0x1a4 == 0: return
    record = [table+0xb64] + row*0x1a4
    if word[record+0x1e] > 0: FUN_004ce650(unit, missile, sign16, frame)
    if word[record+0x34] > 0 and age == 0x13b: FUN_004b9a00(unit, 0, 0, sign16)
    if age is odd: return
    if frame < 3 and (age & 0xf) != 0: return
    magnitude = 1 / 2 / 3 / 4 for frame under 3 / 6 / 9 / else
    jitter = 0; if magnitude > 1: two draws on the missile's own seed
    block (0x5c bytes, zeroed): [0] 1, [1] unit, [4] row,
        [0xb] the missile's skill, [0xc] its level,
        [5] x + jitter, [6] y + jitter
    FUN_004cd540(block)          ; ECX the block, the result discarded

x and y read one field, the pointer at missile+0x2c: for types 2, 4 and 5 it is
a data block (the dwords at +0xc and +0x10) and otherwise a path, read through
`path_get_x` / `path_get_y` (`FUN_006488c0` / `FUN_00648900`, the words at +2 and
+6, zero-extended); a null pointer reads 0 on the path side. The skill and the
level are `FUN_0064a280` / `FUN_0064a210` on the missile: the type-3 record's
+0x14 sub-record, the words at +0xa and +0xc, sign-extended.

The two draws are `seed_rand_below` (`FUN_0045c3e0`): it steps the missile's own
seed at +0x20 (low) and +0x24 (high) with low * 0x6ac690c5 + high, and answers
the low word masked by n-1 when n is a power of two, else reduced modulo n; n
under 1 answers 0 and leaves the seed alone. Each draw loses half the magnitude
before it lands in the block.

The rig keeps a Missiles.txt table block at 0x744304 with its row base and count,
a row array, one unit block, one missile block and the sub-record and the
+0x2c source block a case needs. The three callees above are hooked and record their
arguments; the seed draw, the two getters, the path reads and the memset run for
real. The observables are the recorded calls, the spawned block, the seed after
the run, ESP and EIP. `--mutation-check` plants one defect per run in the model;
a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x4CE850
NAME = "quake_debris_spawn"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
SPAWN = 0x4CD540               # the missile spawn, hooked: ECX the block
DECAL = 0x4CE650               # the +0x1e row field's handler, hooked
SOUND = 0x4B9A00               # the sound queue, hooked
ROW_TABLE = 0x744304           # the Missiles.txt table block
ROW_BASE = 0xB64               # its row array pointer
ROW_COUNT = 0xB6C              # its row count
ROW_STRIDE = 0x1A4
FIELD_LOW = 0x1E               # the row word that calls the decal handler
FIELD_HIGH = 0x34              # the row word that gates the sound
AGE_TICK = 0x13B
BLOCK_SIZE = 0x5C
SKILL_OFFSET = 0x2C            # block[0xb]
LEVEL_OFFSET = 0x30            # block[0xc]
ROW_OFFSET = 0x10              # block[4]
X_OFFSET = 0x14                # block[5]
Y_OFFSET = 0x18                # block[6]
SEED_LOW = 0x20
SEED_HIGH = 0x24
SOURCE_BLOCK = 0x2C             # the missile's path / data block
SUB_RECORD = 0x14
DATA_X = 0xC                     # the data block's x
DATA_Y = 0x10                    # the data block's y
PATH_X = 0x2                     # the path block's x
PATH_Y = 0x6                     # the path block's y
MULT = 0x6AC690C5
M32 = 0xFFFFFFFF
S32 = 0x80000000
LIMIT = 400000
ROWS = 8
KEYS = ("calls", "block", "seed", "esp", "eip")


def put16(machine, addr, value):
    """A 16-bit row or record word."""
    machine.mu.mem_write(addr, struct.pack("<H", value & 0xFFFF))


def sign16(word):
    """The MOVSX of a 16-bit record word."""
    word &= 0xFFFF
    return word - 0x10000 if word >= 0x8000 else word


def seed_step(low, high):
    """seed_rand_below's one step: the 64-bit product plus the high word."""
    product = low * MULT
    total = product + high
    return total & M32, (total >> 32) & M32


def draw(seed, count, mutation=None):
    """One seed_rand_below call: the stepped seed and its answer."""
    low, high = seed
    if count <= 0:
        return seed, 0
    if mutation == "rng_seed_high_dropped":
        high = 0
    if mutation == "rng_seed_words_swapped":
        low, high = high, low
    low, high = seed_step(low, high)
    if mutation == "rng_mask_when_not_power":
        power = True
    else:
        power = count & (count - 1) == 0
    return (low, high), ((low & (count - 1)) if power else low % count)


def magnitude(frame, mutation=None):
    """The decal frame's magnitude bucket."""
    if mutation == "mag_unsigned":
        frame &= M32
    if frame < 3:
        return 1
    if frame < 6:
        return 2
    if frame < 9:
        return 3
    return 4


def masked_zero(age, width, raw, mutation=None):
    """One of the two zero tests on the age. The code ANDs the age with a mask
    that keeps the sign bit and then fixes the sign up, which cancels that bit,
    so the low `width` bits are what decide."""
    if mutation == "sixteen_sign_unsigned":
        return (age & raw & M32) == 0
    return (age & width) == 0


def parse(case, mutation, rig):
    """The model: the recorded calls, the block, the seed."""
    (row, age, frame, low_word, high_word, mtype, seed,
     sub, data, path, rows_null, source_null) = case
    calls = []
    unit = rig.unit
    missile = rig.missile

    def record(name, args):
        calls.append((name, args))

    def finish(block, current):
        return {"calls": tuple(calls), "block": block, "seed": current,
                "esp": None, "eip": None}

    # the row gate, then the record's two fields
    if not (mutation == "row_floor_dropped" or row >= 0):
        return finish(None, seed)
    if not (mutation == "row_ceiling_dropped" or row < ROWS):
        return finish(None, seed)
    if rows_null:
        return finish(None, seed)          # the record pointer lands on zero
    if mutation == "row_stride_wrong":
        low_word = high_word = 0          # the read lands on zeroed words

    low_gate = ((low_word & 0xFFFF) if mutation == "field_low_gate_unsigned"
                else sign16(low_word))
    if low_gate > 0 and mutation != "field_low_gate_dropped":
        value = sign16(low_word)
        if mutation == "field_low_unsigned":
            value = low_word & 0xFFFF
        slot = age if mutation == "decal_frame_wrong" else frame
        record("decal", (unit, missile, value, slot & M32))
    high_gate = ((high_word & 0xFFFF) if mutation == "sound_gate_unsigned"
                 else sign16(high_word))
    if high_gate > 0:
        tick = age == (AGE_TICK - (mutation == "sound_age_off_one"))
        if mutation == "sound_gate_dropped" or tick:
            record("sound", (unit, 0, 0, 0, sign16(high_word)))

    # the two gates on the age, then the magnitude
    if mutation == "odd_gate_dropped":
        pass
    elif mutation == "odd_gate_inverted":
        if masked_zero(age, 0x1, 0x80000001, mutation):
            return finish(None, seed)
    elif not masked_zero(age, 0x1, 0x80000001, mutation):
        return finish(None, seed)
    if (frame < 3 and mutation != "sixteen_gate_dropped"
            and not masked_zero(age, 0xF, 0x8000000F, mutation)):
        return finish(None, seed)
    steps = magnitude(frame, mutation)
    if mutation == "mag_gate_dropped":
        steps = max(steps, 2)

    current = seed
    jx = jy = 0
    if steps > 1:
        half = steps // 2
        if mutation == "jitter_seed_high_first":
            current, first = draw(current, steps, mutation)
            current, second = draw(current, steps, mutation)
            first, second = second, first
        else:
            current, first = draw(current, steps, mutation)
            current, second = draw(current, steps, mutation)
        if mutation == "jitter_one_draw":
            second = first
        if mutation == "jitter_centre_dropped":
            half = 0
        jx = first - half
        jy = second - half

    # the block
    block = bytearray(BLOCK_SIZE)
    block[0:4] = struct.pack("<I", 0 if mutation == "block_flag_dropped" else 1)
    owner = missile if mutation == "block_owner_swapped" else unit
    block[4:8] = struct.pack("<I", owner)
    stored_row = 0 if mutation == "block_row_dropped" else row
    block[ROW_OFFSET:ROW_OFFSET + 4] = struct.pack("<i", stored_row)
    skill = sign16(sub[0]) if sub else 0
    level = sign16(sub[1]) if sub else 0
    if mtype != 3 and mutation != "skill_type_gate_dropped":
        skill = level = 0
    if sub is None:
        skill = level = 0
    if mutation == "skill_words_swapped":
        skill, level = level, skill
    if mutation == "skill_level_dropped":
        level = 0
    block[SKILL_OFFSET:SKILL_OFFSET + 4] = struct.pack("<i", skill)
    block[LEVEL_OFFSET:LEVEL_OFFSET + 4] = struct.pack("<i", level)
    direct = mtype in (2, 4, 5)
    if mutation == "type_set_wrong":
        direct = mtype in (2, 3)
    if source_null:
        x = y = 0
    elif direct:
        x, y = data if data else (0, 0)
    elif path:
        x, y = path[0] & 0xFFFF, path[1] & 0xFFFF
    else:
        x = y = 0
    x += 0 if mutation == "x_jitter_dropped" else jx
    y += 0 if mutation == "y_jitter_dropped" else jy
    block[X_OFFSET:X_OFFSET + 4] = struct.pack("<i", x)
    block[Y_OFFSET:Y_OFFSET + 4] = struct.pack("<i", y)
    record("spawn", None)
    return finish(bytes(block), current)


class Rig:
    """The emulated game with the Missiles.txt table, the row array, the unit,
    the missile and the blocks a case points at installed, and the three callees
    hooked. The hook records the arguments and, for the spawn, the block."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.calls = []
        self.block = None
        self.table = machine.alloc(0xC00)
        machine.w32(ROW_TABLE, self.table)
        self.rows = machine.alloc(ROWS * ROW_STRIDE)
        machine.w32(self.table + ROW_BASE, self.rows)
        machine.w32(self.table + ROW_COUNT, ROWS)
        self.unit = machine.alloc(0x400)
        self.missile = machine.alloc(0x400)
        self.sub = machine.alloc(0x40)
        self.source = machine.alloc(0x40)
        machine.hook(DECAL, self.on_decal, 2)
        machine.hook(SOUND, self.on_sound, 3)
        machine.hook(SPAWN, self.on_spawn, 0)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000

    def on_decal(self, machine):
        self.calls.append(("decal", (machine.mu.reg_read(UC_X86_REG_ECX),
                                     machine.mu.reg_read(UC_X86_REG_EDX),
                                     machine.arg(0), machine.arg(1))))
        return 0

    def on_sound(self, machine):
        self.calls.append(("sound", (machine.mu.reg_read(UC_X86_REG_EDX),
                                     machine.arg(0), machine.arg(1), machine.arg(2),
                                     machine.mu.reg_read(UC_X86_REG_ECX))))
        return 0

    def on_spawn(self, machine):
        self.calls.append(("spawn", None))
        self.block = machine.read(machine.mu.reg_read(UC_X86_REG_ECX), BLOCK_SIZE)
        return 0

    def install(self, case):
        (row, age, frame, low_word, high_word, mtype, seed,
         sub, data, path, rows_null, source_null) = case
        machine = self.machine
        machine.mu.mem_write(self.rows, bytes(ROWS * ROW_STRIDE))
        machine.mu.mem_write(self.missile, bytes(0x400))
        machine.w32(self.missile, mtype)
        machine.w32(self.missile + SEED_LOW, seed[0])
        machine.w32(self.missile + SEED_HIGH, seed[1])
        machine.w32(self.missile + SUB_RECORD, self.sub if sub else 0)
        machine.w32(self.missile + SOURCE_BLOCK, 0 if source_null else self.source)
        machine.mu.mem_write(self.source, bytes(0x40))
        if sub:
            put16(machine, self.sub + 0xA, sub[0])
            put16(machine, self.sub + 0xC, sub[1])
        if data:
            machine.w32(self.source + DATA_X, data[0] & M32)
            machine.w32(self.source + DATA_Y, data[1] & M32)
        if path:
            put16(machine, self.source + PATH_X, path[0])
            put16(machine, self.source + PATH_Y, path[1])
        machine.w32(self.table + ROW_BASE, 0 if rows_null else self.rows)
        if not rows_null:
            base = self.rows + row * ROW_STRIDE
            put16(machine, base + FIELD_LOW, low_word)
            put16(machine, base + FIELD_HIGH, high_word)
        self.calls = []
        self.block = None

    def run(self, case):
        machine = self.machine
        row, age, frame = case[0], case[1], case[2]
        self.install(case)
        machine.call(FUNC, row, age, frame, ecx=self.unit, edx=self.missile, limit=LIMIT)
        return {"calls": tuple(self.calls), "block": self.block,
                "seed": (machine.r32(self.missile + SEED_LOW),
                         machine.r32(self.missile + SEED_HIGH)),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def case(row=2, age=8, frame=12, low_word=0, high_word=0, mtype=3,
         seed=(0x12345678, 0x9ABC1234), sub=(3, 7), data=(40, 50),
         path=(11, 13), rows_null=False, source_null=False):
    return (row, age, frame, low_word, high_word, mtype, seed, sub, data, path,
            rows_null, source_null)


def fixed_cases():
    """The row gates, the record's two fields and their signs, the tick gate,
    the two age gates, the four magnitudes, both x/y sources, the skill reads
    and the spawn block's fields."""
    return [
        case(),                                        # a plain type-3 spawn
        case(row=-1),                                  # below the row floor
        case(row=ROWS),                                # one past the row count
        case(row=0, rows_null=True),                   # a null row array
        case(low_word=5, frame=4),                     # the decal handler
        case(low_word=0xFFFF),                         # its gate reads the word signed
        case(high_word=9, age=AGE_TICK),               # the sound queue
        case(high_word=0xFFF7, age=AGE_TICK),          # a negative sound value
        case(high_word=9, age=AGE_TICK - 1),           # the sound gate's age
        case(high_word=0, age=AGE_TICK),               # no row word, no sound
        case(age=7),                                   # an odd age
        case(age=-16, frame=1),                        # a negative age under the 16 gate
        case(age=-16, frame=12),                       # a negative age past the 16 gate
        case(frame=2, age=3),                          # the 16 gate on age 3
        case(frame=2, age=-8),                         # a negative age, low nibble 8
        case(frame=0, age=-1),                         # a negative age, odd
        case(frame=2, age=16),                         # magnitude 1: no draws
        case(frame=1, age=0),                          # magnitude 1 on age 0
        case(frame=3),                                 # magnitude 2
        case(frame=6),                                 # magnitude 3, the modulo draw
        case(frame=9),                                 # magnitude 4
        case(frame=12, seed=(0xDEADBEEF, 0x13579BDF)),  # two draws that differ
        case(frame=40),                                # a frame past the last bucket
        case(frame=-4, age=0),                         # a negative frame: magnitude 1
        case(mtype=2, data=(60, 70)),                  # the data block's x and y
        case(mtype=4, data=(61, 71)),                  # another direct type
        case(mtype=5, data=(62, 72)),                  # the last direct type
        case(mtype=1, path=(11, 13)),                  # the path reads
        case(mtype=3, path=(0, 0)),                    # a path at the origin
        case(mtype=3, path=(0x8001, 0xFFFF)),          # the path words zero-extend
        case(mtype=3, path=None, data=None),           # no path words
        case(mtype=1, source_null=True),               # a null source block
        case(mtype=1, sub=None),                       # no sub-record: skill and level 0
        case(sub=(0xFFFF, 0x7FFF)),                    # the skill and level words sign-extend
        case(seed=(0, 0)),                             # a zero seed
        case(age=0x13B, frame=12, high_word=3),        # the tick and the spawn together
    ]


MUTATIONS = (
    "row_floor_dropped", "row_ceiling_dropped", "row_stride_wrong",
    "field_low_gate_dropped", "field_low_gate_unsigned", "decal_frame_wrong",
    "sound_gate_dropped", "sound_gate_unsigned", "sound_age_off_one",
    "odd_gate_dropped", "odd_gate_inverted", "sixteen_gate_dropped",
    "sixteen_sign_unsigned", "mag_unsigned", "mag_gate_dropped",
    "jitter_centre_dropped", "jitter_seed_high_first", "rng_seed_high_dropped",
    "rng_seed_words_swapped", "rng_mask_when_not_power", "jitter_one_draw",
    "skill_type_gate_dropped", "skill_words_swapped",
    "skill_level_dropped", "type_set_wrong", "block_flag_dropped",
    "block_owner_swapped", "block_row_dropped", "x_jitter_dropped",
    "y_jitter_dropped",
)


def random_case(rng):
    """Random rows, ages, frames, missile types and seeds."""
    kinds = [("data", (rng.randrange(-64, 256), rng.randrange(-64, 256))),
             ("path", (rng.randrange(0, 256), rng.randrange(0, 256))),
             (None, None)]
    kind, pair = rng.choice(kinds)
    return case(row=rng.randrange(-2, ROWS + 1), age=rng.randrange(-32, 0x200),
                frame=rng.choice([rng.randrange(-8, 16), rng.randrange(0, 64)]),
                low_word=rng.randrange(0, 0x10000), high_word=rng.randrange(0, 0x10000),
                mtype=rng.choice([1, 2, 3, 4, 5]),
                seed=(rng.getrandbits(32), rng.getrandbits(32)),
                sub=(rng.randrange(-8, 8), rng.randrange(0, 8)) if rng.randrange(4) else None,
                data=pair if kind == "data" else (40, 50),
                path=pair if kind == "path" else None)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "block" and got is not None and want is not None:
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return (f"byte {index} (word {index // 4}): "
                        f"got={left if left is None else hex(left)} "
                        f"want={right if right is None else hex(right)}")
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig)
        if got["block"] is not None:
            want["esp"] = rig.sp_init
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["block"] is not None and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()
