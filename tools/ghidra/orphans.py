#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that nothing in game.exe reaches some functions: the byte scan stubs.md's orphans cite.

Usage: tools/ghidra/orphans.py /path/to/game.exe 0041d880 FUN_0041d8d0 ...
       grep 'source-sbig' docs/research/re/stubs.md | tools/ghidra/orphans.py /path/to/game.exe -

For each function entry it scans the image for a dword equal to it (a pointer:
a table, a callback, a push) in every section, and for a rel32 call / jmp / jcc
or a rel8 jmp / jcc to it in the code. Nothing found: an orphan. A reference
inside an orphan doesn't count, so a function only orphans reach is an orphan's
callee; the orphans are the functions named here and those in stubs.md rows
whose kind starts "orphan". A function something else reaches stops being one,
and the scan repeats until no more drop out. A reference outside every function
counts as reached. From a table row (a line starting with |) only the first
cell is read: the row's own addresses.

Prints a line per function and exits 1 when any is reached. Reads game.exe and
the repo's docs/research/re tables only; stdlib only.
"""
import bisect, pathlib, re, struct, sys

RE_DIR = pathlib.Path(__file__).parents[2] / "docs" / "research" / "re"
ENTRY = re.compile(r"(?i)\b(?:FUN_|0x)?(00[4-7][0-9a-f]{5}|[4-7][0-9a-f]{5})\b")
EXECUTE = 0x20000000


def sections(image):
    """(virtual address, bytes, executable) of each section of a PE image."""
    if len(image) < 0x40 or image[:2] != b"MZ":
        raise ValueError("not a PE image: no MZ header")
    header = struct.unpack_from("<I", image, 0x3C)[0]
    if header + 24 + 32 > len(image) or image[header:header + 4] != b"PE\0\0":
        raise ValueError("not a PE image: no PE header")
    count, optional = struct.unpack_from("<H", image, header + 6)[0], struct.unpack_from("<H", image, header + 20)[0]
    base = struct.unpack_from("<I", image, header + 24 + 28)[0]
    if header + 24 + optional + 40 * count > len(image):
        raise ValueError("not a PE image: the section table runs past the end")
    found = []
    for index in range(count):
        entry = header + 24 + optional + 40 * index
        _, virtual, raw_size, raw = struct.unpack_from("<IIII", image, entry + 8)
        flags = struct.unpack_from("<I", image, entry + 36)[0]
        if raw_size and raw + raw_size > len(image):   # a cut-short section would scan as "unreached"
            raise ValueError(f"not a whole PE image: section {index} runs past the end")
        found.append((base + virtual, image[raw:raw + raw_size], bool(flags & EXECUTE)))
    return found


def references(parts, targets):
    """{target: [(kind, address)]}: every dword equal to a target, and in code every rel32 call / jmp /
    jcc and rel8 jmp / jcc to one."""
    found = {target: [] for target in targets}
    for start, data, code in parts:
        for align in range(4):
            words = data[align:align + (len(data) - align) // 4 * 4]
            for index, (value,) in enumerate(struct.iter_unpack("<I", words)):
                if value in found:
                    found[value].append(("pointer", start + align + 4 * index))
        if not code:
            continue
        for opcode, length, kind in ((b"\xe8", 5, "call"), (b"\xe9", 5, "jmp"), (b"\x0f", 6, "jcc")):
            offset = data.find(opcode)
            while 0 <= offset <= len(data) - length:
                if kind != "jcc" or 0x80 <= data[offset + 1] <= 0x8F:
                    target = (start + offset + length + struct.unpack_from("<i", data, offset + length - 4)[0]) & 0xFFFFFFFF
                    if target in found:
                        found[target].append((kind, start + offset))
                offset = data.find(opcode, offset + 1)
        for target in targets:     # a short jump lands within 128 bytes of itself
            low, high = max(target - start - 129, 0), min(target - start + 127, len(data) - 2)
            for offset in range(low, high + 1):
                if (data[offset] == 0xEB or 0x70 <= data[offset] <= 0x7F) \
                        and start + offset + 2 + struct.unpack_from("<b", data, offset + 1)[0] == target:
                    found[target].append(("short", start + offset))
    return found


def verdicts(found, holding, orphans):
    """{target: (orphan?, [(kind, address, holder)])}: a target is an orphan while every reference to it
    sits in an orphan; one that isn't leaves the set, and the rest are judged again."""
    named = set(found)
    while True:
        reached = {target for target in named
                   if any(holding(address) not in named | orphans for _, address in found[target])}
        if not reached:
            break
        named -= reached
    return {target: (target in named, [(kind, address, holding(address)) for kind, address in found[target]])
            for target in found}


def functions():
    """holding(address) -> the entry of the game.exe function whose body holds it, or None."""
    def rows(name):
        with open(RE_DIR / name, encoding="utf-8") as f:
            return [line.rstrip("\n").split("\t") for line in f][1:]
    split = {int(a, 16): [tuple(int(end, 16) for end in part.split("-")) for part in parts.split(",")]
             for a, parts in rows("game-ranges.tsv")}
    spans = []
    for a, _, size, *_ in rows("game-functions.tsv"):
        start = int(a, 16)
        spans += [(low, high, start) for low, high in split[start]] if start in split \
            else [(start, start + max(int(size), 1) - 1, start)]
    spans.sort()
    lows = [span[0] for span in spans]

    def holding(address):
        index = bisect.bisect_right(lows, address) - 1
        return spans[index][2] if index >= 0 and address <= spans[index][1] else None
    return holding


def entries(text):
    """The function entries written in text: a table row's first cell, else all of it."""
    found = []
    for line in text.splitlines():
        cell = line.split("|")[1] if line.lstrip().startswith("|") and line.count("|") > 1 else line
        found += [int(match.group(1), 16) for match in ENTRY.finditer(cell)]
    return found


def orphan_rows(text):
    """The entries of a stubs table's rows whose kind (third cell) starts "orphan"."""
    found = set()
    for line in text.splitlines():
        cells = re.split(r"(?<!\\)\|", line)   # a cell's own pipes are escaped: \|
        if line.startswith("|") and len(cells) > 3 and cells[3].strip().startswith("orphan"):
            found.update(entries(cells[1]))
    return found


def stub_orphans():
    return orphan_rows((RE_DIR / "stubs.md").read_text(encoding="utf-8"))


def main(argv):
    if len(argv) < 3:
        sys.exit(__doc__)
    targets = entries(sys.stdin.read() if argv[2:] == ["-"] else " ".join(argv[2:]))
    image = pathlib.Path(argv[1]).read_bytes()
    known = stub_orphans() - set(targets)
    result = verdicts(references(sections(image), targets), functions(), known)
    reached = 0
    for target in targets:
        orphan, refs = result[target]
        reached += not orphan
        where = ", ".join(f"{kind} at 0x{address:x} in " + (f"FUN_{holder:08x}" if holder else "no function")
                          for kind, address, holder in refs)
        print(f"FUN_{target:08x} " + ("orphan" if not refs else "orphan's callee: " + where if orphan
                                     else "REACHED: " + where))
    print(f"{len(targets) - reached} of {len(targets)} unreached")
    return 1 if reached else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
