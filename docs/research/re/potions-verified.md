# The potion handlers, checked against game.exe

`tools/emu/potion_drink.py` runs game.exe's own handlers and
`tests/game/test_potion_drink_cases.cpp` replays the same cases through
d2d's drink.

## Healing and mana (FUN_005be3f0, pSpell 3)

calc1 in 256ths, the class's share (FUN_0062a5d0 life, FUN_0062a620
mana), doubled when rand(vitality or energy) >> 1 beats rand(100) on the
drinker's seed. The healthpot / manapot state then gives
(old per frame × frames left + amount) / (len + frames left) a frame,
toward zero, for len + frames left frames. The hireling is the same with a
non-player's class bonus; d2d spread the exact amount over its frames and
so gave the remainder too. It now keeps the whole rate and
adds it to the life in 256ths each frame.

## Rejuvenation (FUN_005beac0, pSpell 5)

Each share of a maximum is FUN_00483360(maximum, pct, 100), the whole
maximum at 100. FUN_00483360 divides first once the maximum is over
0x100000 (4096 life), so the share is up to pct / 256 of a life below
maximum × pct / 100. d2d took the latter; it now takes game.exe's, for the player and the
hireling (whose share it also cut to whole life).

## State potions (FUN_005bef90, FUN_005beda0, pSpell 6)

cstate1 and cstate2 end; then `state` goes on for len frames more, each
stat whose calc isn't 0 set in it, and staminarecoverybonus above 0 fills
a stamina bar under its maximum to the maximum + 0x100. d2d agrees.

## Not checked

The golem's share of a drink (FUN_005c6870, `classic_percent_split.py`
hooks its callees) and the life-bar percent sent after a heal (stat
0x160).
