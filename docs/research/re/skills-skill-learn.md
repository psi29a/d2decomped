# skill_learn — FUN_00570080 (game.exe 1.14d)

`FUN_00570080` (0x570080..0x5701a5, fastcall: ECX the unit, EDX the skill
id, no stack words, plain `RET`) spends stat 5 to learn a skill. The
record table hangs off the global at `0x744304`: `[+0xb98]` the record
array base, `[+0xba0]` the record count, records 0x23c bytes:

```asm
00570080  skill < 0 or skill >= [[0x744304]+0xba0]: return 0
005700a4  rec = [[0x744304]+0xb98] + 0x23c*skill; rec == 0: return 0
005700b8  [rec+0x170] == -1: cost = 1, else:
005700d1    entry = FUN_006439b0 (unit, skill, -1)
005700de    level = FUN_006442a0 (unit, entry, 1) when entry != 0 else 0
005700f2    cost = FUN_00646ca0 (unit, [rec+0x170], skill, level)
005700ff  stat5 = FUN_006253b0 (unit, 5, 0); stat5 < cost (signed): return 0
00570113  FUN_006272b0 (unit, 5, -cost, 0)      ; the point spend
0057011a  granted = FUN_00647110 (unit, skill)  ; the granted skill entry
00570122  FUN_00646f20 (unit)                   ; the passive refresh sweep
00570127  unit != 0 and [unit] == 0 (a player):
00570132    FUN_00554010 (unit) -> game
0057013b    FUN_00575900 (game, unit)           ; the pet-limit sweep
00570140  granted == 0: FUN_006272b0 (unit, 5, +cost, 0) returns the
          cost; return 0
0057015d  level2 = FUN_006442a0 (unit, granted, 0)
00570172  FUN_005531c0 (unit, ".\SKILLS\Skills.cpp", 0xd73, skill, level2, 0)
0057017b  FUN_0053c4a0 (its result, unit)
00570181  ps = FUN_00643690 (skill); ps != 0: FUN_00639db0 (unit, ps, 1)
00570195  FUN_00646d60 (unit, skill)
0057019c  return 1
```

`skills.md` ("Skill accessors") describes this function in prose and lists
it as not ported; stat id 5 is the skill-point reserve. Open PR 1124
mentions `FUN_00570080` in a comment in `rules/items/tome_count.cpp`
without touching this function's rows.

## Oracle

`tools/emu/skill_learn.py` seeds the record table (base, count and the
per-record cost offset at `+0x170`), the global at `0x744304` and the
unit block per case; the fourteen callees are hooked and answer from the
case spec. The observables are the logged calls with their arguments, in
order, and EAX (0 on the exits, 1 once the skill is granted). 10 fixed
cases; 17 planted model defects, each caught at `--count 1` and at the
default count.

Trace date: 2026-12-16.