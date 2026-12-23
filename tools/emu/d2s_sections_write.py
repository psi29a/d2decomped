# SPDX-License-Identifier: GPL-3.0-or-later
"""A save's quests, waypoints and skills sections, run by game.exe's own code.

    uv run python d2s_sections_write.py [--mutation-check]
    uv run python d2s_sections_write.py inc > d2s_sections_cases.inc.new && mv d2s_sections_cases.inc.new ../../tests/d2s_sections_cases.inc

# gaps-runs: FUN_00569320
# gaps-runs: FUN_005693e0
# gaps-runs: FUN_005696f0

Three of the .d2s writer's section writers (FUN_00569ad0, d2s-save-write.md), each fastcall with EDX the
player unit and the cursor's address and the buffer's end on the stack, `RET 8`, run for real with every
callee: nothing is hooked. The unit is type 0 with its player data at +0x14 (FUN_006221a0).

- FUN_00569320, quests: room for 0x12a bytes or it answers 1; then "Woo!", 6, u16 0x12a and, per difficulty,
  the 96 bytes the record at player data +0x10 + 4 * difficulty points to (FUN_0065c560).
- FUN_005693e0, waypoints: room for 0x50 or 1; then "WS", 1, u16 0x50 and per difficulty a 24-byte slot: the
  16-byte record at player data +0x1c + 4 * difficulty (FUN_006610b0, which sets the record's first word
  0 or 0x101 to 0x102 and asserts on any other), then 8 zero bytes.
- FUN_005696f0, skills: room for 2 + [data +0xba8] bytes or 1; then "if" and, for each of the class's skills
  (class: the byte at +8 of player data +0x9c, FUN_005531c0 / FUN_005385f0; 7 or more answers 2; the
  count [data +0xba4][class], the ids [data +0xbac] at (class * [+0xba8] + n) * 2), the skill node
  FUN_006439b0 finds on the unit's list (+0xa8, +4: id the first short of node +0, owner +0x34 == -1) and
  FUN_006442a0's level with a 0 (the 0 FUN_006439b0's `RET 4` leaves pushed): node +0x28, below 1 is 0,
  at FUN_00611830(0) (the MaxLvl table at [0x96c8a8], row 0) or more that; a missing node is 0. One byte
  each.

The claim (d2s::write_save, components/d2s/d2s_write.hpp): the same bytes, with d2d's inputs: the quest
bytes, each waypoint record's flag bytes 2..6 (Header::waypoints) and the template's bytes 7..15, the 30
base levels of Stats::skills (0..255, d2d's u8) and ItemTables::max_level. The class tables are stock-shaped
(30 skills a class, as d2d's header +0x2A); a room refusal has no d2d counterpart (d2d's buffer grows),
so the model checks it against game.exe here only.

`inc` writes the cases for tests/test_d2s_sections.cpp: MaxLvl, the 30 base levels, then game.exe's 0x17a
quest + waypoint bytes and its 32 skill bytes. The quest and waypoint inputs are read back from those
bytes: the check below holds game.exe to copying them.
`--mutation-check` breaks the model one defect at a time and requires each to differ.
"""
import argparse
import random
import struct
import sys

import emu

QUESTS, WAYPOINTS, SKILLS = 0x569320, 0x5693E0, 0x5696F0
PER_CLASS = 30
MUTATIONS = ("woo-version", "waypoint-word-kept", "waypoint-tail-kept", "skill-uncapped", "skill-negative-kept",
             "skill-owner-ignored", "skill-order")


def model_quests(quests, room, mutation=None):
    if room < 0x12A:
        return 1, b""
    return 0, b"Woo!" + struct.pack("<IH", 7 if mutation == "woo-version" else 6, 0x12A) + b"".join(quests)


def model_waypoints(records, room, mutation=None):
    if room < 0x50:
        return 1, b""
    out = b"WS" + struct.pack("<IH", 1, 0x50)
    for record, tail in records:
        word = record[:2] if mutation == "waypoint-word-kept" else b"\x02\x01"
        out += word + record[2:] + (tail if mutation == "waypoint-tail-kept" else bytes(8))
    return 0, out


def model_skills(cls, ids, nodes, max_level, room, mutation=None):
    if room < 2 + PER_CLASS:
        return 1, b""
    if cls >= 7:
        return 2, b""
    out = bytearray(b"if")
    order = sorted(ids) if mutation == "skill-order" else ids
    for skill in order:
        level = 0
        for node_id, owner, base in nodes:
            if node_id == skill and (owner == -1 or mutation == "skill-owner-ignored"):
                level = base
                break
        if level < 1 and mutation != "skill-negative-kept":
            level = 0
        if level >= max_level and mutation != "skill-uncapped":
            level = max_level
        out.append(level & 0xFF)
    return 0, bytes(out)


class Rig:
    def __init__(self):
        self.e = m = emu.Emu()
        self.data = m.alloc(0x1000)
        self.counts = m.alloc(4 * 7)
        self.ids = m.alloc(2 * 7 * PER_CLASS)
        m.w32(self.data + 0xBA4, self.counts)
        m.w32(self.data + 0xBA8, PER_CLASS)
        m.w32(self.data + 0xBAC, self.ids)
        for cls in range(7):
            m.w32(self.counts + 4 * cls, PER_CLASS)
        m.w32(0x744304, self.data)
        self.levels = m.alloc(4 * 7)
        m.w32(0x96C8A8, self.levels)
        self.unit = m.alloc(0x100)
        self.player = m.alloc(0x100)
        self.client = m.alloc(0x20)
        m.w32(self.unit + 0x14, self.player)
        m.w32(self.player + 0x9C, self.client)
        self.quest_records = [m.alloc(8) for _ in range(3)]
        self.quest_bytes = [m.alloc(0x60) for _ in range(3)]
        self.waypoint_records = [m.alloc(0x10) for _ in range(3)]
        for at in range(3):
            m.w32(self.quest_records[at], self.quest_bytes[at])
            m.w32(self.player + 0x10 + 4 * at, self.quest_records[at])
            m.w32(self.player + 0x1C + 4 * at, self.waypoint_records[at])
        self.skill_list = m.alloc(8)
        m.w32(self.unit + 0xA8, self.skill_list)
        self.nodes = [m.alloc(0x40) for _ in range(48)]
        self.rows = [m.alloc(4) for _ in range(48)]
        self.buffer = m.alloc(0x400)
        self.cursor = m.alloc(8)

    def _run(self, entry, room):
        m = self.e
        m.mu.mem_write(self.buffer, b"\xcc" * 0x400)
        m.w32(self.cursor, self.buffer)
        answer = m.call(entry, self.cursor, self.buffer + room, edx=self.unit)
        return answer, m.read(self.buffer, m.r32(self.cursor) - self.buffer)

    def quests(self, quests, room):
        for at in range(3):
            self.e.mu.mem_write(self.quest_bytes[at], quests[at])
        return self._run(QUESTS, room)

    def waypoints(self, records, room):
        for at, (record, _) in enumerate(records):
            self.e.mu.mem_write(self.waypoint_records[at], record)
        return self._run(WAYPOINTS, room)

    def skills(self, cls, ids, nodes, max_level, room):
        m = self.e
        m.mu.mem_write(self.client + 8, bytes([cls]))
        for at in range(7 * PER_CLASS):
            m.mu.mem_write(self.ids + 2 * at, struct.pack("<h", ids[at % PER_CLASS] if at // PER_CLASS == cls else -1))
        m.w32(self.levels, max_level)
        m.w32(self.skill_list + 4, self.nodes[0] if nodes else 0)
        for at, (skill, owner, base) in enumerate(nodes):
            node = self.nodes[at]
            m.mu.mem_write(node, bytes(0x40))
            m.mu.mem_write(self.rows[at], struct.pack("<h", skill))
            m.w32(node, self.rows[at])
            m.w32(node + 4, self.nodes[at + 1] if at + 1 < len(nodes) else 0)
            m.w32(node + 0x28, base)
            m.w32(node + 0x34, owner)
        return self._run(SKILLS, room)


def cases(count, seed, wide=True):
    """wide: also base levels d2d's u8 can't hold (negative, past 255), for game.exe against the model only."""
    rng = random.Random(seed)
    for _ in range(count):
        quests = [bytes(rng.choice((0, 0, 1, 0x10, 0xFF, rng.randrange(256))) for _ in range(0x60)) for _ in range(3)]
        records = [(struct.pack("<H", rng.choice((0, 0x101, 0x102))) + bytes(rng.randrange(256) for _ in range(14)),
                    bytes(rng.randrange(256) for _ in range(8))) for _ in range(3)]
        cls = rng.randrange(7)
        ids = rng.sample(range(400), PER_CLASS)
        nodes = []
        for skill in rng.sample(ids, rng.randint(0, PER_CLASS)) + rng.sample(range(400, 420), rng.randint(0, 3)):
            if rng.random() < 0.15:   # another owner's copy first: skipped
                nodes.append((skill, rng.choice((0, 1, 5)), rng.randrange(256)))
            bases = (0, 1, 20, 98, 99, 100, 255, rng.randrange(256)) + ((-1, -300, 256, 1000, -(1 << 31), (1 << 31) - 1) if wide else ())
            nodes.append((skill, -1, rng.choice(bases)))
        rng.shuffle(nodes)
        max_level = rng.choice((99, 99, 1, 20, 50, 255, 300))
        rooms = (rng.choice((0x12A, 0x200, 0x129)), rng.choice((0x50, 0x200, 0x4F)), rng.choice((32, 0x200, 31)))
        yield quests, records, cls, ids, nodes[:48], max_level, rooms


def run_case(rig, case):
    quests, records, cls, ids, nodes, max_level, rooms = case
    return rig.quests(quests, rooms[0]), rig.waypoints(records, rooms[1]), rig.skills(cls, ids, nodes, max_level, rooms[2])


def model_case(case, mutation=None):
    quests, records, cls, ids, nodes, max_level, rooms = case
    return (model_quests(quests, rooms[0], mutation), model_waypoints(records, rooms[1], mutation),
            model_skills(cls, ids, nodes, max_level, rooms[2], mutation))


def check(rig, mutation=None):
    return [(case, got) for case in cases(2000, 1) if (got := run_case(rig, case)) != model_case(case, mutation)]


def d2d_levels(ids, nodes):
    """Stats::skills: each class skill's base level as d2d holds it (u8; another owner's node isn't the skill)."""
    return [next((base for skill, owner, base in nodes if skill == wanted and owner == -1), 0) for wanted in ids]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc"))
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig()
    if args.mode == "inc":
        print("// Stock game.exe 1.14d, FUN_00569320 / FUN_005693e0 / FUN_005696f0's bytes; generated by tools/emu/d2s_sections_write.py inc.")
        print("// MaxLvl, the 30 base levels, the quest + waypoint bytes (0x17a), the skill bytes (32)")
        for case in cases(120, 2, wide=False):
            quests, records, cls, ids, nodes, max_level, _ = case
            (_, quest_bytes), (_, waypoint_bytes), (_, skill_bytes) = run_case(rig, (*case[:6], (0x200, 0x200, 0x200)))
            block = quest_bytes + waypoint_bytes
            assert len(block) == 0x17A and len(skill_bytes) == 32
            print(f"    {{ {max_level}, {{ {', '.join(map(str, d2d_levels(ids, nodes)))} }}, {{ {', '.join(map(str, block))} }}, "
                  f"{{ {', '.join(map(str, skill_bytes))} }} }},")
        return 0
    wrong = check(rig)
    if wrong:
        for case, got in wrong[:3]:
            print(f"differ: game.exe {got}, model {model_case(case)}")
        sys.exit(f"{len(wrong)} cases differ")
    print("ok: 2000 cases of FUN_00569320, FUN_005693e0 and FUN_005696f0, no difference")
    if args.mutation_check:
        for name in MUTATIONS:
            if not check(rig, name):
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
