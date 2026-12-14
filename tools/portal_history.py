# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconstruct portal room draws, writing ROOM1 input for portal_seed.py to stdout."""
import argparse
import csv
import sys
from pathlib import Path


def step(low, high):
    product = low * 0x6AC690C5 + high
    return product & 0xFFFFFFFF, product >> 32


def reconstruct(line, limit):
    fields = line.split()
    if len(fields) != 12 or fields[0] != "RNG1" or fields[6] not in ("1", "2"):
        raise ValueError(f"invalid or unavailable room history: {line}")
    unit, start, low, high = (int(word, 16) for word in fields[8:])
    if unit != low or any(not 0 <= word <= 0xFFFFFFFF for word in (start, low, high)):
        raise ValueError(f"inconsistent room or unit seed: {line}")
    state = start, 666
    for draw in range(1, limit + 1):
        before = state
        state = step(*before)
        if state == (low, high):
            row = " ".join(["ROOM1", *fields[1:7], *(f"{v:x}" for v in before)])
            return row, draw, start
    raise ValueError(f"no match in {limit} draws: {line}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    parser.add_argument("--draws", type=Path, help="new CSV with each room prefix, one per assignment")
    parser.add_argument("--limit", type=int, default=1000000)
    args = parser.parse_args()
    lines = args.history.read_text(encoding="ascii").splitlines()
    if not lines:
        parser.error("empty history")
    try:
        results = [reconstruct(line, args.limit) for line in lines]
    except ValueError as error:
        parser.error(str(error))
    if args.draws:
        with args.draws.open("x", encoding="ascii", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["assignment", "level", "room", "draw", "low_hex", "high_hex", "portal_draw"])
            for index, (_, count, start) in enumerate(results, 1):
                fields = lines[index - 1].split()
                state = start, 666
                for draw in range(1, count + 1):
                    state = step(*state)
                    writer.writerow([index, fields[2], fields[7], draw, *(f"{v:08x}" for v in state), int(draw == count)])
    for index, (row, count, _) in enumerate(results, 1):
        print(f"assignment {index}: {count - 1} earlier draws", file=sys.stderr)
        print(row)


if __name__ == "__main__":
    main()
