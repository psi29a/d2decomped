# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_004576f0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_option_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004576f0 FUN_00457750 FUN_00457780 FUN_004577c0 FUN_004577f0

`FUN_004576f0` (`0x4576f0..0x45773b`, 75 bytes, 21 instructions) takes one value
in ECX and writes a `Diablo II\\<option>` registry value through `FUN_004150e0`:

    MOV EAX,0x1
    CMP dword ptr [0x007a5150],EAX     ; the automap's own mode is 1
    PUSH ESI
    MOV ESI,ECX
    JNZ 0x00457719
    CMP ESI,EAX                        ; and the value is 1
    JNZ 0x00457719
    MOV ESI,dword ptr [0x007a51ac]     ; the stored fade state
    NEG ESI ; SBB ESI,ESI ; AND ESI,0xfffffffe ; ADD ESI,0x2
    MOV [0x007a51a8],EAX               ; 1, then the store below overwrites it
    PUSH ESI ; PUSH 0x0 ; PUSH 0x6d66a0 ; PUSH 0x6cc8b8
    CALL 0x004150e0                    ; ret 0x10: four stack words
    MOV dword ptr [0x007a51ac],ESI
    MOV dword ptr [0x007a51a8],ESI
    MOV EAX,ESI ; POP ESI ; RET

The `NEG`/`SBB` pair turns the stored dword into `-CF`, so the clamp gives 0 when
`0x7a51ac` is not 0 and 2 when it is 0; the clamp runs only for `0x7a5150` == 1
with the value 1, and both stores past the call run on each entry. `ESI` comes
back as it went in and `EAX` is the value the callee took, not its answer.

`FUN_004150e0` is hooked (it pops its four stack words, `ret 0x10`) and answers a
fresh per-case value; the observables of a case are the hook events (the four
arguments in the order the callee reads them, the ESP it is entered at, the return
address of the call site and the dword at the row's pre-store global), the block
holding the row's globals with a guard on each side and them preset, the
0x50-byte stack region, and `EAX`, `ECX`, `EDX`, `ESI`, `ESP`, `EIP == emu.RET_MAGIC`.

`FUNCS` holds one row per function of this family. A row without a `gate` is the
same body with the clamp left out: `ECX` the value goes to `FUN_004150e0` as the
fourth stack word and the stores past the call take it as it is (`FUN_00457750`
stores it at `0x7113e0`; `FUN_00457780` takes it at `0x7a51e4`, `0x7a51e8` and
`0x7a51e0`, in that order; `FUN_004577c0` at `0x7113e4`; `FUN_004577f0`, with
the option `AutoMap Party Name`, at `0x7113e8`). The fixed cases put
the mode word at 0, 1, 2 and 0xffffffff, the value at 0, 1, 2 and 0xffffffff and
the clamped dword at 0, 1, 0x7fffffff, 0x80000000 and 0xffffffff, so the clamp is
seen on both sides of its test; `--mutation-check` plants one defect at a time in
the model, and `mutations(row)` lists the defects a row can show.

`d2d` keeps its automap options in its own settings (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
# Each row's "site" is the address its CALL pushes, the instruction after it.
FUNCS = (
    {"addr": 0x4576F0, "name": "automap_fade_value_set", "value": 0x6D66A0,
     "key": 0x6CC8B8, "site": 0x45772B, "stores": (0x7A51AC, 0x7A51A8),
     "gate": {"read": 0x7A5150, "clamp": 0x7A51AC, "pre": (0x7A51A8, 1)}},
    {"addr": 0x457750, "name": "automap_centers_value_set", "value": 0x6D66AC,
     "key": 0x6CC8B8, "site": 0x457765, "stores": (0x7113E0,)},
    {"addr": 0x457780, "name": "automap_left_value_set", "value": 0x6D66BC,
     "key": 0x6CC8B8, "site": 0x457795,
     "stores": (0x7A51E4, 0x7A51E8, 0x7A51E0)},
    {"addr": 0x4577C0, "name": "automap_party_value_set", "value": 0x6D66CC,
     "key": 0x6CC8B8, "site": 0x4577D5, "stores": (0x7113E4,)},
    {"addr": 0x4577F0, "name": "automap_party_name_value_set", "value": 0x6D66DC,
     "key": 0x6CC8B8, "site": 0x457805, "stores": (0x7113E8,)},
)
STORE_NAMES = ("store_a_dropped", "store_b_dropped", "store_c_dropped")
DROP_INDEX = {name: index for index, name in enumerate(STORE_NAMES)}
KEY_DEFAULT = 0x6CC8B8            # "Diablo II", the key the family writes under
REG = 0x4150E0                    # the registry value writer: ret 0x10
REG_STACK = 4                     # the four stack words it pops
MODE, VALUE_ONE = 1, 1            # the mode word and the value the clamp needs
CLAMP_MASK = 0xFFFFFFFE
GUARD = 0x40                      # bytes on each side that nothing may touch
SPAN = 0x60                       # the dwords a row's globals cover
BLOCK = SPAN + 2 * GUARD
BELOW = 0x30                      # bytes of stack region watched under ESP
FRAME = 0x50                      # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4                   # RET_MAGIC, no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4             # RET over the frame
HOOK_ESP = ENTRY_ESP - 24                 # PUSH ESI + four pushes + the CALL's word
OFF_RET = BELOW                               # RET_MAGIC in the region
OFF_SAVE = BELOW - 4                           # PUSH ESI, the saved ESI
OFF_ARG4, OFF_ARG3 = BELOW - 8, BELOW - 12     # the value, then 0
OFF_ARG2, OFF_ARG1 = BELOW - 16, BELOW - 20    # the option, then the key
OFF_SITE = BELOW - 24                          # the CALL's return word
WORD = 0xFFFFFFFF
ESI_IN = 0x7FFE0000                 # the ESI the cases bring in


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def span(row):
    """(low, high) the row's globals cover: the mode word, the clamp source, the
    pre-store and the stores."""
    addrs = [row["gate"][key] for key in ("read", "clamp")] if "gate" in row else []
    addrs += [row["gate"]["pre"][0]] if "gate" in row else []
    addrs += list(row["stores"])
    return min(addrs) - GUARD, max(addrs) + 4 + GUARD


def pre_held(row, preset):
    """What the pre-store global holds before the call: the case's value for the
    store slot it shares, else the first preset. A row without a `gate` has no
    such word, so the callee is entered with None there."""
    if "gate" not in row:
        return None
    pre = row["gate"]["pre"][0]
    return preset[row["stores"].index(pre)] if pre in row["stores"] else preset[0]


class Rig:
    """One emulator; each case refills the row's globals block and the stack
    region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.blocks = {}
        for row in FUNCS:
            low, _ = span(row)
            self.blocks[row["addr"]] = low
            self.machine.hook(REG, self.on_reg, REG_STACK)
        self.events = None
        self.answer = None

    def on_reg(self, e):
        mu = self.machine.mu
        self.events.append(("reg", e.arg(0), e.arg(1), e.arg(2), e.arg(3),
                            mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP,
                            self.machine.r32(mu.reg_read(UC_X86_REG_ESP)),
                            self.machine.r32(self.pre_addr) if self.pre_addr else None))
        return self.answer

    def run(self, row, case):
        """(mode, value_in, clamp_in, preset, answer, seed): fill the globals and
        the stack region, call the function and return what it did and left."""
        (mode, value_in, clamp_in, preset, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        base = self.blocks[row["addr"]]
        self.events, self.answer = [], answer
        self.pre_addr = row["gate"]["pre"][0] if "gate" in row else None
        machine.mu.mem_write(base, pattern(BLOCK, seed & 0x7F))
        for address, held in zip(row["stores"], preset, strict=False):
            machine.w32(address, held)
        if "gate" in row:
            machine.w32(row["gate"]["read"], mode)
            machine.w32(row["gate"]["clamp"], clamp_in)
        if "gate" in row:
            machine.w32(self.pre_addr, pre_held(row, preset))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(row["addr"], ecx=value_in, regs={"esi": ESI_IN}, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "globals": bytes(machine.read(base, BLOCK)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def clamped(held, mutation=None):
    """What the NEG/SBB/AND/ADD pair gives: 0 when the stored dword is not 0,
    2 when it is 0."""
    value = 0 if held else 2
    return {"clamp_inverse": 2 if held else 0, "clamp_is_one": 1}.get(mutation, value)


def globals_image(row, case, mutation=None):
    """The globals block as the call should leave it: the pattern with the mode
    word, the clamp source and the stores the case set."""
    (mode, value_in, clamp_in, preset, answer, seed) = case
    data = bytearray(pattern(BLOCK, seed & 0x7F))
    base = min(list(row["stores"]) + ([row["gate"]["read"], row["gate"]["clamp"]]
                                       if "gate" in row else [])) - GUARD
    if "gate" in row:
        put(data, row["gate"]["read"] - base, mode)
        put(data, row["gate"]["clamp"] - base, clamp_in)
    for address, held in zip(row["stores"], preset, strict=False):
        put(data, address - base, held)
    value = value_of(row, case, mutation)
    dropped = DROP_INDEX.get(mutation)
    for index, address in enumerate(row["stores"]):
        if index == dropped:
            continue
        where = {"store_off_by_four": address + 4}.get(mutation, address)
        put(data, where - base, value)
    if mutation == "mode_word_written":
        put(data, row["gate"]["read"] - base, 0)
    if mutation == "guard_low_written":
        data[GUARD // 2] = 0
    elif mutation == "guard_high_written":
        data[BLOCK - GUARD // 2] = 0
    return bytes(data)


def put(data, offset, value):
    """One little-endian dword at offset of an image."""
    data[offset:offset + 4] = struct.pack('<I', value & WORD)


def value_of(row, case, mutation=None):
    """The dword the function writes and returns: ECX, or the clamp when both of
    its tests pass."""
    (mode, value_in, clamp_in, preset, answer, seed) = case
    if "gate" not in row:
        return value_in
    took = (mode == MODE) if mutation != "mode_test_inverted" else (mode != MODE)
    if mutation != "value_test_dropped":
        wanted = 0 if mutation == "value_test_is_zero" else VALUE_ONE   # the test that compares with 0
        took = took and value_in == wanted
    if not took or mutation == "clamp_not_applied":
        return value_in
    return clamped(clamp_in, mutation)


def frame_writes(row, case, mutation=None):
    """(offset, value) the call leaves in the stack region: the saved ESI, the
    four arguments, then the CALL's return word."""
    (mode, value_in, clamp_in, preset, answer, seed) = case
    value = value_of(row, case, mutation)
    key = row.get("key", KEY_DEFAULT)
    if mutation == "key_arg_is_zero":
        key = 0
    elif mutation == "args_swapped":
        key, value = value, row["value"]
    writes = [(OFF_SAVE, ESI_IN), (OFF_ARG4, value), (OFF_ARG3, 0),
              (OFF_ARG2, row["value"]), (OFF_ARG1, key), (OFF_SITE, row["site"])]
    if mutation == "third_arg_is_one":
        writes[2] = (OFF_ARG3, 1)
    elif mutation == "value_arg_is_zero":
        writes[1] = (OFF_ARG4, 0)
    elif mutation == "saved_esi_dropped":
        writes = [write for write in writes if write[0] != OFF_SAVE]
    elif mutation == "call_word_dropped":
        writes = [write for write in writes if write[0] != OFF_SITE]
    return [(OFF_RET, emu.RET_MAGIC)] + writes


def frame_image(row, case, seed, mutation=None):
    """The stack region as the call should leave it: the pre-call pattern with
    each word the call writes."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    for offset, value in frame_writes(row, case, mutation):
        put(data, offset, value)
    if mutation == "frame_word_written":
        data[BELOW - 28] = 0
    return bytes(data)


MODES = (0, 1, 2, WORD)
VALUES = (0, 1, 2, WORD)
CLAMPS = (0, 1, 0x7FFFFFFF, 0x80000000, WORD)


def fixed_cases(row):
    """The mode word at 0, 1, 2 and 0xffffffff with the value at 0, 1, 2 and
    0xffffffff, and the clamped dword at 0, 1, 0x7fffffff, 0x80000000 and
    0xffffffff, so the clamp is seen on both sides of its test."""
    cases = []
    for index, (mode, value, clamp) in enumerate(
            (mode, value, clamp) for mode in MODES for value in VALUES for clamp in CLAMPS):
        cases.append((mode, value, clamp, (0x11111111 + index, 0x22222222 + index),
                      0x5150000 + index, index))
    return cases


def random_case(rng):
    """A random mode, value and stored dword, the mode 1 and the value 1 most of
    the time so the clamp runs on the success path."""
    mode = rng.choice(MODES) if rng.randrange(3) else 1
    value = rng.choice(VALUES) if rng.randrange(3) else 1
    clamp = rng.choice(CLAMPS) if rng.randrange(2) else rng.getrandbits(32)
    return (mode, value, clamp, (rng.getrandbits(32), rng.getrandbits(32)),
            rng.getrandbits(32), rng.getrandbits(8))


def pre_seen(row, case, mutation=None):
    """The dword the callee is entered with at the pre-store global: 1 when the
    clamp ran and stored it, else the value the case left there."""
    (mode, value_in, clamp_in, preset, answer, seed) = case
    if "gate" in row and mode == MODE and value_in == VALUE_ONE \
            and mutation != "pre_store_dropped":
        return row["gate"]["pre"][1]
    return pre_held(row, preset)


def model(row, case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (mode, value_in, clamp_in, preset, answer, seed) = case
    value = value_of(row, case, mutation)
    events = []
    if mutation != "reg_not_called":
        key = row.get("key", KEY_DEFAULT)
        if mutation == "key_arg_is_zero":
            key = 0
        elif mutation == "args_swapped":
            key, value = value, row["value"]
        events.append(("reg", key, row["value"],
                       1 if mutation == "third_arg_is_one" else 0,
                       0 if mutation == "value_arg_is_zero" else value,
                       HOOK_ESP - ENTRY_ESP, row["site"],
                       pre_seen(row, case, mutation)))
    eax = value
    if mutation == "eax_is_answer":
        eax = answer
    elif mutation == "eax_is_zero":
        eax = 0
    return {"events": events, "globals": globals_image(row, case, mutation),
            "frame": frame_image(row, case, seed, mutation), "eax": eax,
            "ecx": value_in, "edx": 0, "esi": ESI_IN,
            "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
            "eip": emu.RET_MAGIC}


GATE_MUTATIONS = ("mode_test_inverted", "value_test_dropped", "value_test_is_zero",
                  "clamp_inverse", "clamp_is_one", "clamp_not_applied",
                  "pre_store_dropped", "mode_word_written")
SHARED_MUTATIONS = ("store_off_by_four", "guard_low_written",
                    "guard_high_written", "reg_not_called", "key_arg_is_zero",
                    "args_swapped", "third_arg_is_one", "value_arg_is_zero",
                    "eax_is_answer", "eax_is_zero", "saved_esi_dropped",
                    "call_word_dropped", "frame_word_written", "esp_off_by_four")


def mutations(row):
    """The defects a row can show: the clamp and the pre-store ones need its
    gate, and a dropped store needs that store in the row's store list."""
    out = list(GATE_MUTATIONS) if "gate" in row else []
    out += STORE_NAMES[:len(row["stores"])]
    return out + list(SHARED_MUTATIONS)

OBSERVABLES = ("events", "globals", "frame", "eax", "ecx", "edx", "esi", "esp")


def describe(key, got, want):
    if key in ("globals", "frame"):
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


def check(row, rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(row)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(row, case)
        want = model(row, case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{row['addr']:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{row['addr']:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{row['addr']:08x} left esp={got['esp']:08x} "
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
    for row in FUNCS:
        difference = check(row, rig, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {rig.cases_run} cases for FUN_{row['addr']:08x} {row['name']}")
        if args.mutation_check:
            for mutation in mutations(row):
                caught = check(row, rig, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{row['addr']:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
