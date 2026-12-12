# SPDX-License-Identifier: GPL-3.0-or-later
"""The Greater Mummy think's search (Radament's and an Unraveler's) per difficulty, from game.exe's own entry FUN_005f2b10.

    uv run python radament_search.py                > radament_search.txt     (one line per case)
    uv run python radament_search.py --inc          > ../../tests/radament_search_cases.inc

The think runs from its first instruction in a real booted game (Sewers level 3 up, upstream drlg.boot / monsters.new_game) with
real units made by FUN_00555230; the run stops after the search call at 0x5f2c85 and reads the search block at ebp-0x40 (the
corpse, the hurt unit, the corpse count, the in-reach count). Nothing of the search is hooked: the callback FUN_005f2a00, the
unit walk FUN_005dd0b0 -> FUN_005dcee0, FUN_00650d70, FUN_006259b0, FUN_0063a770 / 63a320, FUN_005b0bd0, FUN_00625480 / 625d10,
FUN_0063e990 and FUN_005a0180 run as game.exe has them; the block's reach, class flag (+0x14) and unique-test flag (+0x18) are
written by the think itself from the game's difficulty byte (game + 0x6d) and the MonStats row. Hooked and only recorded: the
three outputs of Radament's quest hook FUN_00599420 (FUN_00544350, FUN_00544300, FUN_005537d0), which the think calls before
the search. The control block the AI tick hands the think is built here (the target at +8, +0x14 = 5 so the roll block is
skipped, +0x1c the row): the search does not read the rest.
The candidate's monster data word +0x16 comes from game.exe's own makers where they run in this thin level: the champion maker
FUN_005a48c0 (leaves 0xd) and the unique maker FUN_005a4940 (leaves 0x9, sometimes 0xd after its mod roll) are called on the candidate. The top maker FUN_005a43e0
aborts here, and the superunique maker FUN_005a49b0 creates its own unit of a fixed class, so the superunique rows write 0xb, the
value that maker leaves (bit 8 is written only by FUN_005a0320: callers 0x5a48f4, 0x5a496e, 0x5a0b61, 0x5a487b; FUN_005a0180(unit, 8)
tests it).

Line: `who diff cand boss state dist aip5 sqdist inreach corpse aid flags`.
"""
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)
import drlg  # noqa: E402
import monsters  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.x86_const import UC_X86_REG_EBP  # noqa: E402

THINK = 0x5F2B10
WHO = {"radament": 229, "unraveler": 103}                      # MonStats rows; an Unraveler is a Greater Mummy that is not Radament
CAND = {"panther": 83, "skeleton": 3, "vampire": 131}          # not undead, lUndead, hUndead only
BOSS = {"none": 0, "champion": 0xD, "unique": 0x9, "superunique": 0xB}
STATES = ("full", "hurt", "corpse", "spent")
STATE_NODRAW = 104                                             # the state corpse_nodraw (group 0xd4 and 0x150)
AIP5 = (24, 27, 31)                                            # both rows, per difficulty (read back from the reach and asserted)


def boot():
    e = drlg.boot()
    g = monsters.new_game(e, 3, 0)
    act = monsters.act_of(e, g, 49, 1)
    lvl = drlg.find_level(e, e.r32(act + 0x48), 49)
    drlg.bring_up(e, lvl, 3, "list")
    rooms = []
    r1 = e.call(0x61A180, act)
    while r1:
        c = e.r32(r1 + 0x20)
        rooms.append((r1, *(e.s32(c + 4 * i) for i in range(4))))
        r1 = e.r32(r1 + 0x7C)
    return e, g, rooms[0]


class Rig:
    def __init__(self):
        self.e, self.g, self.room = boot()
        e = self.e
        self.rows = e.r32(e.r32(0x744304) + 0xA78)
        self.cap = {}
        e.hook(0x544350, lambda c: 0, 2)
        e.hook(0x544300, lambda c: 0, 3)
        e.hook(0x5537D0, lambda c: 0, 2)

        def at_pre(mu, addr, size, _):
            ebp = mu.reg_read(UC_X86_REG_EBP)
            self.cap["pre"] = [e.r32(ebp - 0x40 + 4 * i) for i in range(7)]

        def at_post(mu, addr, size, _):
            ebp = mu.reg_read(UC_X86_REG_EBP)
            self.cap["post"] = [e.r32(ebp - 0x40 + 4 * i) for i in range(7)]
            mu.emu_stop()

        e.mu.hook_add(UC_HOOK_CODE, at_pre, begin=0x5F2C80, end=0x5F2C80)
        e.mu.hook_add(UC_HOOK_CODE, at_post, begin=0x5F2C85, end=0x5F2C85)

    def mk(self, cls, dx):
        r, x0, y0, w, h = self.room
        return self.e.call(0x555230, x0 + w // 2 + dx, y0 + h // 2, self.g, r, 1, 1, 0, ecx=1, edx=cls)

    def run(self, who, diff, cand, boss, state, dist):
        e = self.e
        e.mu.mem_write(self.g + 0x6D, bytes([diff]))
        r_u = self.mk(WHO[who], -15)
        c_u = self.mk(CAND[cand], -15 + dist)
        data = e.r32(c_u + 0x14)
        assert e.r16(data + 0x16) == 0, hex(e.r16(data + 0x16))                  # a fresh unit carries no boss bits
        if boss == "champion":
            e.call(0x5A48C0, 0, ecx=self.g, edx=c_u)
        elif boss == "unique":
            e.call(0x5A4940, ecx=self.g, edx=c_u)
        elif boss == "superunique":
            e.mu.mem_write(data + 0x16, BOSS[boss].to_bytes(2, "little"))
        made = e.r16(data + 0x16)
        # The unique maker's mod roll (FUN_005a0760) can also add bit 4 (0xd seen); the search tests bit 8 only, so the rows
        # print the nominal value and the maker's result must carry at least the nominal bits.
        assert made & BOSS[boss] == BOSS[boss], (boss, hex(made))
        flags = BOSS[boss]
        maxhp = e.call(0x625D10, c_u)
        if state == "hurt":
            e.call(0x627260, c_u, 6, maxhp - 256, 0)
        if state in ("corpse", "spent"):
            e.call(0x627260, c_u, 6, 0, 0)
            e.w32(c_u + 0x10, 12)
        if state == "spent":
            e.call(0x639DB0, c_u, STATE_NODRAW, 1)
        ctrl = e.alloc(0x40)
        e.w32(ctrl + 8, c_u)
        e.w32(ctrl + 0x14, 5)
        e.w32(ctrl + 0x18, 0)
        e.w32(ctrl + 0x1C, self.rows + WHO[who] * 0x1A8)
        self.cap.clear()
        e.call(THINK, ctrl, ecx=self.g, edx=r_u)
        pre, post = self.cap["pre"], self.cap["post"]
        sq = e.call(0x5B0BD0, ecx=r_u, edx=c_u)
        for u in (r_u, c_u):                                   # out of the later cases' search: unit flag bit 1 is the callback's first test
            e.w32(u + 0xC4, e.r32(u + 0xC4) & ~2)
        aip5 = int(round(pre[4] ** 0.5)) - (10 if who == "radament" else 0)
        return aip5, sq, post[3], int(post[0] == c_u), int(post[1] == c_u), flags


def main():
    inc = "--inc" in sys.argv
    rig = Rig()
    if inc:
        print("// game.exe 1.14d, FUN_005f2b10 -> FUN_005f2a00, generated by tools/emu/radament_search.py --inc.")
        print("// radament, difficulty, undead (0 none, 1 lUndead, 2 hUndead only), boss (0 none, 1 champion, 2 unique, 3 superunique),")
        print("// state (0 full, 1 hurt, 2 corpse, 3 spent corpse), aip5, dist, want_in_reach, want_corpse, want_aid, name")
    for who, diff, cand, boss, state, step in itertools.product(WHO, (0, 1, 2), CAND, BOSS, STATES, (0, 1, 2)):
        edge = AIP5[diff] + (10 if who == "radament" else 0)   # the reach in subtiles: one unit inside it, one outside
        dist = (10, edge, edge + 1)[step]
        aip5, sq, inreach, corpse, aid, flags = rig.run(who, diff, cand, boss, state, dist)
        assert aip5 == AIP5[diff] and sq == dist * dist, (who, diff, aip5, sq)
        if inc:
            code = {"panther": 0, "skeleton": 1, "vampire": 2}[cand]
            name = f"{who}_d{diff}_{cand}_{boss}_{state}_{dist}"
            print(f"    {{ {int(who == 'radament')}, {diff}, {code}, {list(BOSS).index(boss)}, {STATES.index(state)}, {aip5}, {dist}, {inreach}, {corpse}, {aid}, \"{name}\" }},")
        else:
            print(f"{who} {diff} {cand} {boss} {state} {dist} {aip5} {sq} {inreach} {corpse} {aid} {flags:#x}")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
