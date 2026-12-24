# SPDX-License-Identifier: GPL-3.0-or-later
"""Which Missiles.txt function slots only rows nothing creates name
(docs/research/re/stubs.md "Missiles.txt rows nothing creates").

    uv run python missile_rows_reached.py [--exe PATH]

A row is created when
- a cell of another shipped table names it (skill, monster, state ...
  columns), or weapons.txt / misc.txt missiletype gives its id;
- its id is an immediate in code that calls a missile maker: one of CORE,
  or a function up to two calls above it (FUN_004cdb40, FUN_004c5420, the
  rings and fans: most take the row from their caller). Code Ghidra made
  no function of (a gap between two) counts too. An assert's line number
  (pushed just before its file name) isn't an id;
- it's a numbered sibling of a created row (unholybolt2 of unholybolt1):
  the shaman kinds add MonStats TransLvl to the row;
- a created row names it in a sub, hit or explosion column.

An immediate that only looks like the id counts as creating it, so the
list this prints is short of the truth, never past it. It runs nothing:
it reads game.exe's bytes, docs/research/re/game-calls.tsv and
game-functions.tsv, and the 1.14d tables. Prints each slot (function,
rows) no created row names, and fails when one in EXPECTED isn't there.
"""
import collections
import re
import struct
import sys
from pathlib import Path

from capstone import CS_ARCH_X86, CS_MODE_32, Cs

import emu

RE_DIR = Path(__file__).resolve().parents[2] / "docs" / "research" / "re"
TEXT = (0x401000, 0x6CC000)
CORE = {0x4CD540, 0x59FA30}   # the client's and the server's missile maker
# An id-like immediate read by hand as something else.
NOT_IDS = {0x4C145E}   # FUN_004c1350 hands FUN_006280a0 (an item's flag test) 0x208, not tigerfury
TABLES = ("Skills MonStats MonStats2 Weapons Armor Misc Objects States ItemStatCost MonSeq Overlay MonUMod SuperUniques Levels Hireling "
          "Events Properties Gems UniqueItems SetItems Shrines MonAI PetType MonProp Critters LvlPrest").split()
SLOTS = {"pCltDoFunc": 0x72A398, "pCltHitFunc": 0x72A508, "pSrvDoFunc": 0x73C768, "pSrvHitFunc": 0x73C840, "pSrvDmgFunc": 0x73C960}
OPTIONAL = {"Critters"}   # not in 1.14d's MPQs
CHILD = re.compile(r"(Clt)?(Hit)?SubMissile\d$|CltHitSubMissile\d$|ExplosionMissile$")
# stubs.md's rows: a slot missing from the output is one a created row names after all.
EXPECTED = {
    ("pCltDoFunc", 44), ("pCltDoFunc", 45), ("pCltDoFunc", 46), ("pCltDoFunc", 53), ("pCltDoFunc", 68), ("pCltHitFunc", 40), ("pCltHitFunc", 51),
    ("pSrvDoFunc", 9), ("pSrvDoFunc", 21), ("pSrvDoFunc", 22), ("pSrvDoFunc", 32), ("pSrvHitFunc", 28), ("pSrvHitFunc", 39), ("pSrvHitFunc", 44),
    ("pSrvHitFunc", 45), ("pSrvHitFunc", 52), ("pSrvDmgFunc", 13),
}


def table(cache, name):
    try:
        raw = cache.read("data\\global\\excel\\" + name + ".txt")
    except (KeyError, FileNotFoundError):
        raw = None
    if not raw:
        if name in OPTIONAL:
            return []
        sys.exit(f"{name}.txt is missing or empty")
    lines = raw.decode("latin-1").split("\r\n")
    head = lines[0].split("\t")
    return [dict(zip(head, line.split("\t"))) for line in lines[1:] if line and not line.startswith("Expansion")]


def code_ids(exe, ids):
    """The ids that are an immediate where a missile is made, and where."""
    calls = collections.defaultdict(set)
    for line in (RE_DIR / "game-calls.tsv").read_text().splitlines()[1:]:
        caller, callee, *_ = line.split("\t")
        if re.fullmatch(r"[0-9a-f]{8}", caller) and re.fullmatch(r"[0-9a-f]{8}", callee):
            calls[int(caller, 16)].add(int(callee, 16))
    starts = []
    for line in (RE_DIR / "game-functions.tsv").read_text().splitlines():
        fields = line.split("\t")
        if re.fullmatch(r"[0-9a-fA-F]{8}", fields[0]) and TEXT[0] <= int(fields[0], 16) < TEXT[1]:
            starts.append((int(fields[0], 16), next((int(f) for f in fields[1:] if f.isdigit()), 0)))
    starts.sort()
    makers = set(CORE)
    for _ in range(2):
        makers |= {caller for caller, callees in calls.items() if callees & makers}
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    found = collections.defaultdict(list)

    def scan(at, size, known):
        code = list(md.disasm(exe.read(at, size), at))
        if not known and not any(ins.mnemonic in ("call", "jmp") and re.fullmatch(r"0x[0-9a-f]+", ins.op_str) and int(ins.op_str, 16) in makers for ins in code):
            return
        for ins, following in zip(code, code[1:] + code[-1:]):
            last = ins.op_str.split(",")[-1].strip()
            if ins.mnemonic not in ("mov", "push", "add", "lea") or not re.fullmatch(r"0x[0-9a-f]+|\d+", last) or int(last, 0) not in ids or ins.address in NOT_IDS:
                continue
            if ins.mnemonic == "push" and following.mnemonic == "push" and re.fullmatch(r"0x6[0-9a-f]{5}", following.op_str) \
                    and re.match(rb"[ -~]+\.(cpp|CPP|c|h)\0", exe.read(int(following.op_str, 16), 128)):
                continue
            found[int(last, 0)].append(ins.address)

    for at, size in starts:
        if size and calls[at] & makers:
            scan(at, size, True)
    # The gaps: bytes between functions, each run of code after its int3 padding.
    text = exe.read(TEXT[0], TEXT[1] - TEXT[0])
    ends = [at + size for at, size in starts]
    for end, (following, _) in zip(ends, starts[1:]):
        while end < following:
            while end < following and text[end - TEXT[0]] == 0xCC:
                end += 1
            if end < following:
                stop = text.find(b"\xcc\xcc", end - TEXT[0], following - TEXT[0])
                stop = following if stop < 0 else stop + TEXT[0]
                scan(end, stop - end, False)
                end = stop
    return found


def main():
    args = sys.argv[1:]
    exe = emu.Emu(args[args.index("--exe") + 1] if "--exe" in args else None)
    cache = emu.mpq_cache()
    rows = table(cache, "Missiles")
    by_name = {row["Missile"].lower(): row for row in rows}
    by_id = {int(row["Id"]): row for row in rows}
    why = {}

    def reach(name, reason):
        todo = [(name.lower(), reason)]
        while todo:
            name, reason = todo.pop()
            if name in why or name not in by_name:
                continue
            why[name] = reason
            row = by_name[name]
            todo += [(row[col].lower(), f"{name} {col}") for col in row if CHILD.match(col) and row[col]]

    for name in TABLES:
        for row in table(cache, name):
            for column, cell in row.items():
                if column.startswith("*") or not cell:
                    continue
                if column == "missiletype" and cell.isdigit() and int(cell) in by_id:
                    reach(by_id[int(cell)]["Missile"], f"{name} missiletype")
                elif cell.lower() in by_name and column.lower() not in ("skill", "name", "id", "namestr", "code"):
                    reach(cell, f"{name} {column}")
    for number, sites in code_ids(exe, set(by_id)).items():
        reach(by_id[number]["Missile"], f"code {sites[0]:#x}")
    for name in list(by_name):
        stem = re.sub(r"\d+$", "", name)
        if stem != name and any(re.fullmatch(re.escape(stem) + r"\d*", other) for other in list(why)):
            reach(name, f"sibling of {stem}")

    missing = set(EXPECTED)
    print(f"{len(rows)} rows, {len(why)} created")
    for column, at in SLOTS.items():
        users = collections.defaultdict(list)
        for row in rows:
            if row.get(column, "").isdigit() and int(row[column]) > 0:
                users[int(row[column])].append(row["Missile"])
        for slot, names in sorted(users.items()):
            if any(name.lower() in why for name in names):
                continue
            function = struct.unpack("<I", exe.read(at + 4 * slot, 4))[0]
            print(f"{column} {slot}: {function:08x}  {', '.join(f'{name} ({by_name[name.lower()]['Id']})' for name in names)}")
            missing.discard((column, slot))
    if missing:
        sys.exit(f"named by a created row: {sorted(missing)}")
    print("ok")


if __name__ == "__main__":
    main()
