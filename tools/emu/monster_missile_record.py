# SPDX-License-Identifier: GPL-3.0-or-later
"""Whose skill a missile's record takes (FUN_0064b860): test_monster_record_skill's, test_carried_missile's.

    D2_MPQ_DIR=... D2_BUILD=... D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe \
        .venv/bin/python monster_missile_record.py [--mutation-check]
    ... monster_missile_record.py inc > ../../tests/monster_missile_record_cases.inc   (for test_monster_record_skill)

game.exe's tables loaded (skill_tips.boot); FUN_0064b860 runs for real over every Missiles row with a Skill
(+0x194 over 0) and a few without, with a monster owner, the missile's skill stat (FUN_0064a280) absent, 0, or
another skill, and SrcDamage as written or 0xff. The damage getters are hooked to return markers naming the
skill and level they were asked for, so the whole 0x7c-byte record is compared with a model of the
disassembly: the row's Skill; a MissileSkill row's (+5 bit 7) the missile's own when over 0; its EType
(+0x1dc) picking the element's fields, its SrcDam (+0x1a5; 0 when the row's SrcDamage is -1) taking the owner's
stats 21 / 22 << 8 over 128 beside the skill's physical; no Skill, the row's getters and EType (+0xe4).
"""
import struct
import sys

import skill_tips

BUILDER = 0x64B860
MUTATIONS = ("caster_always", "row_skill_always", "zero_caster_counts", "row_element_kept", "no_owner_share",
             "minus_one_shares", "shift_dropped")
# The record's dword for each EType's (min, max, length); None has no field.
FIELDS = {1: (3, 4, 5), 2: (6, 7, None), 3: (8, 9, None), 4: (10, 11, 12), 5: (13, 14, 15), 6: (17, 18, None),
          7: (19, 20, None), 8: (21, 22, None), 9: (None, None, 23), 11: (24, 25, 26), 12: (10, 11, 12)}
OWNER_MIN, OWNER_MAX = 10, 20
PHYS_LO, PHYS_HI, ELEM_LO, ELEM_HI, LENGTH = range(1, 6)
ROW_MARKS = (0x7001, 0x7002, 0x7003, 0x7004, 0x7005)


def mark(skill, lvl, what):
    """The value a hooked getter returns for `skill` at `lvl`."""
    return (skill << 16) | (lvl << 8) | what


class Run:
    """One booted game.exe with the getters hooked."""

    def __init__(self):
        """Boot the tables and hook the getters, the stat reads and the weapon callees."""
        e = self.e = skill_tips.boot()
        tables = e.r32(0x744304)
        self.records, self.rows = e.r32(tables + 0xB64), e.r32(tables + 0xB6C)
        self.skills, self.skill_count = e.r32(tables + 0xB98), e.r32(tables + 0xBA0)
        self.record, self.owner, self.missile = (e.alloc(0x100) for _ in range(3))
        e.view("unit", self.owner).type = 1
        e.view("unit", self.missile).type = 3
        self.owner_damage = OWNER_MIN, OWNER_MAX
        self.caster = 0
        e.hook(0x64A280, lambda h: self.caster & 0xFFFFFFFF, 1)
        for address, what in ((0x647BC0, PHYS_LO), (0x647D00, PHYS_HI), (0x644D50, ELEM_LO), (0x644E40, ELEM_HI), (0x644F20, LENGTH)):
            e.hook(address, lambda h, what=what: mark(h.arg(1), h.arg(2), what), 4)
        for address, value in zip((0x64AF20, 0x64AFF0, 0x64B100, 0x64B1D0, 0x64B2A0), ROW_MARKS, strict=True):
            e.hook(address, lambda h, value=value: value, 4)
        e.hook(0x625480, lambda h: dict(zip((0x15, 0x16), self.owner_damage, strict=True)).get(h.arg(1), 0) if h.arg(0) == self.owner else 0, 3)
        for address, args in ((0x64ABA0, 0), (0x64A850, 1), (0x63EE90, 1), (0x623C80, 2), (0x622E90, 2), (0x64A930, 0), (0x64AA60, 0)):
            e.hook(address, lambda h: 0, args)

    def build(self, row, lvl):
        """game.exe's record of Missiles.txt `row` at `lvl`."""
        self.e.view("unit", self.missile)["class"] = row
        self.e.call(BUILDER, self.record, self.owner, 0, self.missile, lvl, limit=200000, require_return=True)
        return struct.unpack("<31I", self.e.read(self.record, 0x7C))


def model(run, row, lvl, defect):
    """The record the disassembly says the builder leaves."""
    e = run.e
    record = run.records + row * 0x1A4
    own = struct.unpack("<h", e.read(record + 0x194, 2))[0]
    missile_skill = e.read(record + 5, 1)[0] & 0x80
    src_damage, hit_flags = e.read(record + 0x12D, 1)[0], e.read(record + 0x12F, 1)[0]
    out = [0] * 31
    out[0] = sum(flag for bit, flag in ((1, 0x100), (2, 0x200), (4, 0x400)) if hit_flags & bit)
    if own < 1 and not missile_skill:
        phys_lo, phys_hi, element = ROW_MARKS[0], ROW_MARKS[1], ROW_MARKS[2:]
        etype, share = e.read(record + 0xE4, 1)[0], src_damage
    else:
        caster = run.caster
        takes_caster = missile_skill and (caster > 0 or (defect == "zero_caster_counts" and caster == 0))
        if defect == "row_skill_always":
            takes_caster = False
        if defect == "caster_always":
            takes_caster = caster > 0
        skill = caster if takes_caster else own
        entry = run.skills + skill * 0x23C
        phys_lo, phys_hi = mark(skill, lvl, PHYS_LO), mark(skill, lvl, PHYS_HI)
        element = tuple(mark(skill, lvl, what) for what in (ELEM_LO, ELEM_HI, LENGTH))
        etype, share = e.read(entry + 0x1DC, 1)[0], e.read(entry + 0x1A5, 1)[0]
        if src_damage == 0xFF and defect != "minus_one_shares":
            share = 0
        if defect == "row_element_kept":
            etype, element = e.read(record + 0xE4, 1)[0], ROW_MARKS[2:]
    if defect == "no_owner_share":
        share = 0
    if share:
        out[0] |= 1
    shift = 1 if defect == "shift_dropped" else 256
    out[1] = phys_lo + (OWNER_MIN * shift * share >> 7)
    out[2] = phys_hi + (OWNER_MAX * shift * share >> 7)
    for field, value in zip(FIELDS.get(etype, (None,) * 3), element, strict=True):
        if field is not None:
            out[field] = value
    return tuple(out)


def cases(run):
    """(row, its SrcDamage byte or None as written, the missile's skill, level) for every case."""
    e = run.e
    rows = []
    plain = 0
    for row in range(run.rows):
        record = run.records + row * 0x1A4
        named = struct.unpack("<h", e.read(record + 0x194, 2))[0] > 0 or e.read(record + 5, 1)[0] & 0x80
        if named:
            rows.append(row)
        elif plain < 12 and e.read(record + 0xE4, 1)[0]:
            rows.append(row)
            plain += 1
    # Skill 36 (Fire Bolt) and two skills with a SrcDam of their own, as the missile's skill.
    casters = [skill for skill in range(run.skill_count) if e.read(run.skills + skill * 0x23C + 0x1A5, 1)[0]][:2]
    for row in rows:
        for src_damage in (None, 0xFF):
            for caster in [-1, 0, 36] + casters:
                for lvl in (1, 9):
                    yield row, src_damage, caster, lvl


def check_all(run, defect):
    """Every case against the model; how many ran."""
    count = 0
    for row, src_damage, caster, lvl in cases(run):
        address = run.records + row * 0x1A4 + 0x12D
        written = run.e.read(address, 1)[0]
        if src_damage is not None:
            run.e.mu.mem_write(address, bytes([src_damage]))
        run.caster = caster
        try:
            found, want = run.build(row, lvl), model(run, row, lvl, defect)
        finally:
            run.e.mu.mem_write(address, bytes([written]))
        if found != want:
            raise AssertionError(f"row {row} SrcDamage {src_damage} skill {caster} level {lvl}: game.exe {found}, model {want}")
        count += 1
    return count


def inc(run):
    """Print, once each, whose damage game.exe's record took and the owner's share in it."""
    print("// Stock game.exe 1.14d, FUN_0064b860; generated by tools/emu/monster_missile_record.py inc.")
    print("// the row's Skill (0 none), MissileSkill, the missile's skill, SrcDamage, the taken skill's SrcDam;")
    print("// the skill taken (0: the row's own damage), the owner's 10 / 20 in its physical, 256ths")
    kept = []
    for row, src_damage, caster, lvl in cases(run):
        record = run.records + row * 0x1A4
        written = run.e.read(record + 0x12D, 1)[0]
        run.caster = caster
        if src_damage is not None:
            run.e.mu.mem_write(record + 0x12D, bytes([src_damage]))
        try:
            run.owner_damage = 0, 0
            bare = run.build(row, lvl)
            run.owner_damage = OWNER_MIN, OWNER_MAX
            shared = run.build(row, lvl)
        finally:
            run.e.mu.mem_write(record + 0x12D, bytes([written]))
        own = max(struct.unpack("<h", run.e.read(record + 0x194, 2))[0], 0)
        missile_skill = run.e.read(record + 5, 1)[0] >> 7
        taken = bare[1] >> 16
        if not taken:                          # a plain row's share is its own SrcDamage's: monster_shot_phys, not this
            kept.append((own, missile_skill, caster, 0, 0, 0, 0, 0))
            continue
        srcdam = run.e.read(run.skills + taken * 0x23C + 0x1A5, 1)[0]
        kept.append((own, missile_skill, caster, written if src_damage is None else src_damage, srcdam, taken,
                     shared[1] - bare[1], shared[2] - bare[2]))
    for case in dict.fromkeys(kept):
        print("    { " + ", ".join(map(str, case)) + " },")


def main():
    """The baseline, then with --mutation-check each mutant, which some case must catch."""
    if sys.argv[1:] not in ([], ["--mutation-check"], ["inc"]):
        sys.exit("usage: monster_missile_record.py [--mutation-check | inc]")
    run = Run()
    if sys.argv[1:] == ["inc"]:
        check_all(run, None)
        inc(run)
        return 0
    print(f"monster_missile_record: {check_all(run, None)} records match")
    if "--mutation-check" not in sys.argv[1:]:
        return 0
    survived = []
    for defect in MUTATIONS:
        try:
            check_all(run, defect)
        except AssertionError:
            print(f"caught {defect}")
        else:
            survived.append(defect)
    if survived:
        print("survived:", ", ".join(survived))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
