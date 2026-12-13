# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00412080 (storm_block_grow) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python storm_block_grow.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00412080

FUN_00412080 grows one block of the Storm heap in place. EAX holds the heap
handle, three stack words follow (the block, the spare the block already carries,
the extent it has to cover) and the call is `ret 0xc`. `FUN_004119b0`
(`count_to_aligned`) sizes the request; when the aligned size fits inside the
word the block already carries, the slack grows by the leftover and nothing else
runs. Otherwise the block walks the free blocks that follow it until the walk
covers the gap, takes the merged size, commits more heap when the walk ran out
before the gap and the handle's committed span is past its low water mark,
relinks the remainder through `FUN_00411c70` (`chunk_relocate`), clears bit 4 of
the flags at the new end, drops the handle's free count when that block is free,
runs `FUN_00411dc0` (`storm_free_run_coalesce`) and finishes through
`FUN_00411a50` (`record_init`), adding the extent minus the spare to the handle
word at +0x18.

The oracle runs `FUN_004119b0` for real, since it is self-contained apart from
the two globals at 0x776cbc and 0x7784c4, and hooks the four callees whose own
oracles claim them, so this oracle claims the caller: each handler records its
arguments and, for `chunk_relocate`, writes the two deltas the real one adds to
its offset pointer and its stack pointer. The model then predicts the return
word, the call sequence and the bytes the block, the chain and the handle end up
holding. `--mutation-check` plants one defect at a time in that prediction and
requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x412080
GROW = 0x411BD0                     # FUN_00411bd0, commits more heap
RELOCATE = 0x411C70                 # FUN_00411c70 (chunk_relocate)
RECORD_INIT = 0x411A50              # FUN_00411a50 (record_init)
COALESCE = 0x411DC0                 # FUN_00411dc0 (storm_free_run_coalesce)
G1, G2 = 0x776CBC, 0x7784C4         # the two globals count_to_aligned reads
HANDLE_BYTES = 0x60                 # the handle words this function touches run to +0x30
REGION_BYTES = 0x18000              # the block and the chain after it, the gap can reach 0xffff
GUARD = 16
POISON = 0x5E
LIMIT = 1000000
FREE_BIT = 0x02                     # bit 1 of a block's flags byte, the free mark
BIT4 = 0x10                         # the bit the new end loses
OFF_TOTAL = 0x18                    # the handle word the extent minus the spare lands in
OFF_END = 0x20                      # the handle word the walk stops at, and the new end
OFF_FREE = 0x24                     # the handle word the free count lives in
OFF_COMMITTED = 0x2C
OFF_MAX = 0x30


def reg(machine, name):
    """One register."""
    return machine.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))


def size_of(count, g1, g2):
    """What FUN_004119b0 writes: f1, f2, the aligned size and the slack."""
    count &= 0xFFFFFFFF
    f1 = 1 if (g1 != 0 or count > 0xFE87) else 0
    f2 = 1 if (g2 != 0 and f1 == 0) else 0
    base = (4 if f1 else count) + 8 + 2 * f2
    aligned = (base + 7) & ~7
    return f1, f2, aligned, aligned - base


def blank_case():
    """A case with the pieces a plain absorb needs."""
    return {
        "word": 0x40,
        "flags0": 0x02,
        "count": 0x80,
        "spare": 0x10,
        "blocks": [(0x20, 0x02), (0x20, 0x02), (0x20, 0x02)],
        "stop_blocks": None,        # None: the walk stops past the last block
        "total": 0x100,
        "free": 3,
        "committed": 0x4000,
        "maximum": 0x8000,
        "g1": 0,
        "g2": 0,
        "grow": 1,
        "reloc": (0, 0),
    }


def gap_of(case):
    """The distance from the block to the first block after it."""
    _, _, aligned, _ = size_of(case["count"], case["g1"], case["g2"])
    return aligned - (case["word"] & 0xFFFF) if aligned > (case["word"] & 0xFFFF) else 0


def layout(case):
    """The block image: the record at offset 0, the chain past its word, poison elsewhere."""
    image = bytearray([POISON]) * REGION_BYTES
    image[0:2] = (case["word"] & 0xFFFF).to_bytes(2, "little")
    image[3] = case["flags0"] & 0xFF
    offset = case["word"] & 0xFFFF
    for size, flags in case["blocks"]:
        if offset + 4 > REGION_BYTES:
            break
        image[offset:offset + 2] = (size & 0xFFFF).to_bytes(2, "little")
        image[offset + 3] = flags & 0xFF
        offset += size
    return bytes(image)


def stop_offset(case):
    """Where the handle's end word points before the call, as an offset into the region."""
    count = len(case["blocks"]) if case["stop_blocks"] is None else case["stop_blocks"]
    return (case["word"] & 0xFFFF) + sum(size for size, _ in case["blocks"][:count])


def handle_image(case, end_address):
    """The handle's starting bytes, its end word already pointing at the chain."""
    image = bytearray(HANDLE_BYTES)
    for offset, value in ((OFF_TOTAL, case["total"]), (OFF_END, end_address), (OFF_FREE, case["free"]),
                          (OFF_COMMITTED, case["committed"]), (OFF_MAX, case["maximum"])):
        image[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(image)


def word_at(image, offset):
    return int.from_bytes(image[offset:offset + 2], "little")


def model(case, env, defect=None):
    """Predict the outcome: the return word, the calls and the bytes left behind."""
    image = bytearray(layout(case))
    region, heap = env["region"], env["handle"]
    stop = region + stop_offset(case)
    handle = bytearray(handle_image(case, stop))
    f1, f2, aligned, slack = size_of(case["count"], case["g1"], case["g2"])
    word = case["word"] & 0xFFFF
    calls = []

    def put(offset, value):
        handle[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

    def outcome(result):
        return {"result": result, "calls": calls, "image": bytes(image), "handle": bytes(handle)}

    if aligned > 0xFFFF or f1:
        return outcome(0)
    if aligned <= word:
        slack = (slack + word - aligned) & 0xFFFFFFFF
        flags = (image[3] & 0xFE) | f2 | (1 if defect == "flags_bit_kept" else 0)
        calls.append(("record_init", "region", slack if defect != "slack_left_out" else 0,
                      flags, word, "handle"))
        put(OFF_TOTAL, case["total"] + (case["spare"] - case["count"] if defect == "total_delta_sign"
                                        else case["count"] - case["spare"]))
        return outcome(1)

    gap = aligned - word
    new_end = region + aligned                     # the block past the record
    walked = 0
    offset = word
    limit = stop - region
    while offset != limit:
        size = word_at(image, offset)
        if not image[offset + 3] & FREE_BIT and defect != "free_bit_ignored":
            return outcome(0)
        walked += size
        offset += size
        if walked >= gap:
            break
    merged = (word + max(walked, gap)) & 0xFFFFFFFF
    if defect == "gap_off_by_one":
        merged = (merged + 1) & 0xFFFFFFFF
    if merged > 0xFFFF:
        return outcome(0)
    end = stop
    if walked < gap:
        span = new_end - heap
        if span > case["committed"]:
            if span > case["maximum"] and defect != "max_check_dropped":
                return outcome(0)
            if defect != "grow_skipped":
                calls.append(("grow", span, "handle"))
                if not case["grow"]:
                    return outcome(0)
        if defect != "end_not_stored":
            end = new_end
            put(OFF_END, new_end)
    image[0:2] = merged.to_bytes(2, "little")
    delta, slack_delta = case["reloc"]
    if defect != "relocate_dropped":
        calls.append(("relocate", "region", merged, (aligned + delta) & 0xFFFFFFFF,
                      (slack + slack_delta) & 0xFFFFFFFF))
        aligned = (aligned + delta) & 0xFFFFFFFF
        slack = (slack + slack_delta) & 0xFFFFFFFF
    if defect != "word_not_rewritten":
        image[0:2] = (aligned & 0xFFFF).to_bytes(2, "little")
    if new_end != end:
        flags_at_end = image[new_end - region + 3] & 0xFF
        image[new_end - region + 3] = flags_at_end & ~BIT4 & 0xFF
        if flags_at_end & FREE_BIT and defect != "free_count_kept":
            free = int.from_bytes(handle[OFF_FREE:OFF_FREE + 4], "little")
            if free:
                put(OFF_FREE, free - 1)
    if defect != "coalesce_dropped":
        calls.append(("coalesce", "handle"))
    flags = (image[3] & 0xFE) | f2 | (1 if defect == "flags_bit_kept" else 0)
    calls.append(("record_init", "region", (slack - 1) & 0xFFFFFFFF if defect == "slack_shrunk"
                  else (0 if defect == "slack_left_out" else slack), flags, aligned, "handle"))
    put(OFF_TOTAL, case["total"] + (case["spare"] - case["count"] if defect == "total_delta_sign"
                                    else case["count"] - case["spare"]))
    return outcome(1)


def run_case(exe, case):
    """Run FUN_00412080 once over one case."""
    machine = emu.Emu(str(exe))
    machine.w32(G1, case["g1"] & 0xFFFFFFFF)
    machine.w32(G2, case["g2"] & 0xFFFFFFFF)
    machine.alloc(GUARD)
    heap = machine.alloc(HANDLE_BYTES)
    machine.alloc(GUARD)
    machine.alloc(GUARD)
    region = machine.alloc(REGION_BYTES)
    machine.alloc(GUARD)
    for address in (heap - GUARD, heap + HANDLE_BYTES, region - GUARD, region + REGION_BYTES):
        machine.mu.mem_write(address, bytes([POISON]) * GUARD)
    machine.mu.mem_write(region, layout(case))
    machine.mu.mem_write(heap, handle_image(case, region + stop_offset(case)))
    script = {"grow": case["grow"], "reloc": case["reloc"], "calls": []}
    machine.hook(GROW, lambda e: on_grow(e, script), 0)
    machine.hook(RELOCATE, lambda e: on_relocate(e, script), 4)
    machine.hook(RECORD_INIT, lambda e: on_record_init(e, script), 4)
    machine.hook(COALESCE, lambda e: on_coalesce(e, script), 0)
    result = machine.call(ADDR, region, case["spare"], case["count"],
                          regs={"EAX": heap, "EBX": 0, "ESI": 0, "EDI": 0}, limit=LIMIT)
    labels = {region: "region", heap: "handle"}
    calls = [tuple(labels.get(value, value) for value in call) for call in script["calls"]]
    return {
        "result": result,
        "calls": calls,
        "image": machine.read(region, REGION_BYTES),
        "handle": machine.read(heap, HANDLE_BYTES),
        "guards": (machine.read(heap - GUARD, GUARD) + machine.read(heap + HANDLE_BYTES, GUARD)
                   + machine.read(region - GUARD, GUARD) + machine.read(region + REGION_BYTES, GUARD)),
        "env": {"region": region, "handle": heap},
    }


def on_grow(machine, script):
    script["calls"].append(("grow", reg(machine, "EAX"), "handle"))
    return script["grow"]


def on_relocate(machine, script):
    offset_slot = reg(machine, "EDI")
    slack_slot = machine.arg(0)
    delta, slack_delta = script["reloc"]
    machine.w32(offset_slot, (machine.r32(offset_slot) + delta) & 0xFFFFFFFF)
    machine.w32(slack_slot, (machine.r32(slack_slot) + slack_delta) & 0xFFFFFFFF)
    script["calls"].append(("relocate", reg(machine, "ECX"), machine.r16(reg(machine, "ECX")),
                            machine.r32(offset_slot), machine.r32(slack_slot)))
    return 0


def on_record_init(machine, script):
    # only the low byte of ECX carries the flags; mov cl,[esi+3] leaves the rest as a leftover
    script["calls"].append(("record_init", reg(machine, "EAX"), reg(machine, "EDX"),
                            reg(machine, "ECX") & 0xFF, reg(machine, "ESI"), machine.arg(0)))
    return 0


def on_coalesce(machine, script):
    script["calls"].append(("coalesce", reg(machine, "EAX")))
    return 0


def check(exe, case, defect):
    """Compare one run with the prediction; a list of problems, empty when they agree."""
    got = run_case(exe, case)
    want = model(case, got["env"], defect)
    problems = []
    if got["result"] != want["result"]:
        problems.append(f"returned {got['result']:#x} want {want['result']:#x}")
    if got["calls"] != want["calls"]:
        problems.append(f"calls {got['calls']} want {want['calls']}")
    for index, (g, w) in enumerate(zip(got["image"], want["image"])):
        if g != w:
            problems.append(f"region byte {index:#x} got {g:#04x} want {w:#04x}")
            break
    for index, (g, w) in enumerate(zip(got["handle"], want["handle"])):
        if g != w:
            problems.append(f"handle byte {index:#x} got {g:#04x} want {w:#04x}")
            break
    if got["guards"] != bytes([POISON]) * (GUARD * 4):
        problems.append("a guard changed")
    return problems


FIXED = [
    ("the plain absorb", {}),
    ("the block already fits", {"count": 0x10}),
    ("the walk runs out", {"count": 0x400, "blocks": [(0x20, 0x02)]}),
    ("grow refuses", {"count": 0x400, "blocks": [(0x20, 0x02)], "grow": 0}),
    ("past the low water", {"count": 0x400, "blocks": [(0x20, 0x02)], "committed": 0x10}),
    ("past the maximum", {"count": 0x400, "blocks": [(0x20, 0x02)], "committed": 0x10, "maximum": 0x20}),
    ("a block not free", {"blocks": [(0x20, 0x00), (0x20, 0x02)]}),
    ("the merged size wraps", {"word": 0xFFFF, "count": 0x20}),
    ("the walk stops at once", {"word": 4, "stop_blocks": 0}),
    ("the free count is zero", {"free": 0}),
    ("the second flag", {"g2": 1}),
    ("the first flag set", {"g1": 1}),
    ("the remainder moves", {"reloc": (0x10, 0x03)}),
    ("the sentinel mid chain", {"stop_blocks": 1}),
    ("the block is tiny", {"word": 2}),
]

DEFECTS = (
    "slack_left_out",
    "flags_bit_kept",
    "free_count_kept",
    "end_not_stored",
    "total_delta_sign",
    "word_not_rewritten",
    "gap_off_by_one",
    "grow_skipped",
    "free_bit_ignored",
    "coalesce_dropped",
    "relocate_dropped",
    "slack_shrunk",
    "max_check_dropped",
)


def draw_cases(rng, count):
    """Random cases."""
    out = []
    for number in range(count):
        case = blank_case()
        case["word"] = rng.choice([4, 8, 0x40, 0x100, 0x1000, 0xFFFF, rng.randrange(4, 1 << 16)])
        case["flags0"] = rng.randrange(256)
        case["count"] = rng.choice([0, 1, 7, 8, 9, 0x40, 0x100, 0xFE87, 0xFE88, rng.randrange(0x2000)])
        case["spare"] = rng.randrange(1 << 16)
        case["blocks"] = [(rng.choice([4, 8, 0x10, 0x20, 0x100]), rng.choice([0x02, 0x02, 0x02, 0x00, 0x03]))
                          for _ in range(rng.randrange(1, 6))]
        case["stop_blocks"] = rng.randrange(len(case["blocks"]) + 1) if rng.randrange(4) == 0 else None
        case["free"] = rng.choice([0, 1, 5])
        case["committed"] = rng.choice([0, 0x10, 0x100, 0x4000])
        case["maximum"] = rng.choice([0, 0x20, 0x4000, 0xFFFF])
        case["g1"] = rng.randrange(2)
        case["g2"] = rng.randrange(2)
        case["grow"] = rng.randrange(2)
        case["reloc"] = (rng.choice([0, 0, 8, 0x10]), rng.choice([0, 0, 1, 7]))
        out.append((f"random {number}", case))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--count", type=int, default=60)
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

    cases = [(label, dict(blank_case(), **overrides)) for label, overrides in FIXED]
    cases += draw_cases(random.Random(args.seed), max(0, args.count - len(FIXED)))
    failures = 0
    for number, (label, case) in enumerate(cases):
        problems = check(exe, case, None)
        if problems:
            failures += 1
            print(f"case {number} ({label}): " + "; ".join(problems[:3]))
    if failures:
        raise SystemExit(f"FAIL: {failures} of {len(cases)} cases")
    print(f"ok: {len(cases)} cases of FUN_00412080 (storm_block_grow)")

    if args.mutation_check:
        for defect in DEFECTS:
            caught = False
            for number, (label, case) in enumerate(cases):
                problems = check(exe, case, defect)
                if problems:
                    print(f"caught {defect}: case {number} ({label}): {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"FAIL defect {defect} not caught")


if __name__ == "__main__":
    main()