# monster_scatter_spawn — FUN_004af1b0 (game.exe 1.14d)

`FUN_004af1b0` (0x4af1b0..0x4af2db, four stack words: the unit, a value,
an x offset base, a y offset base; `RET 0x10`) walks the monster table and
calls a spawn helper once per entry of a count array. The static trace in
`collision.md` ("A monster's local scatter spawn", batch 31) matches this
reading:

```asm
004af1b0  unit == 0 or [unit] != 1: return
004af1cd  cls = [unit+4]; table = [0x744304]; base = [table+0xa78];
          count = [table+0xa80]
004af1da  0 <= cls < count and base + 0x1a8*cls != 0:
            id2 = signed short at (base + 0x1a8*cls)+2, else id2 = cls
004af1fa  id2 < 0, id2 >= count, or id2 != 0x3f: return
004af217  cls back in range and row2 = base + 0x1a8*cls != 0, else return
004af24c  FUN_00650e30 (&x)                  ; seeds the local state x
004af259  FUN_00650e40 (&x, 0x53454953)      ; the tag word
004af264  idx = FUN_0044dcd0 () & 0xff       ; the array index (AL)
004af26c  n = signed short at row2 + 0x62 + 2*idx; n <= 0: return
004af275  a = d = 5; t = [unit+0xc]; n times, with M = 0x6ac690c5:
            p = x*M (64-bit); s = lo(p) + t (32-bit, carry into hi(p))
            s odd: a = -a
            v = (s*M) + (hi(p) + carry) (64-bit); x, t = lo(v), hi(v)
            v odd: d = -d
004af2c9  FUN_004cdba0 (unit, value, a + xbase, d + ybase, 0, 1)
```

The two LCG steps pick the signs of fixed five-cell offsets from the
supplied bases; the created unit type and the final two spawn arguments
are the fixed 0 and 1 (collision.md). The call site is inside
`FUN_004af2e0` at `0x4af3e7`, which passes an id it resolved through the
item path plus two pointer words from `FUN_0045ae20` / `FUN_00648a10`.

## Oracle

`tools/emu/monster_scatter_spawn.py` seeds the monster table (base, count,
the per-row code short at `+2` and the count shorts at `+0x62+2*idx`), the
global at `0x744304` and the unit block per case; the four helpers are
hooked and answer from the case spec. The observable is the logged call
list with its arguments (the function is void). 9 fixed cases; 18 planted
model defects, each caught at `--count 1` and at the default count. The
commands `cd tools/emu && .venv/bin/python monster_scatter_spawn.py --exe
<game.exe> --mutation-check` print `ok: 60 cases for FUN_004af1b0
monster_scatter_spawn` and 18 `caught` lines (`| grep -c '^caught'` prints the
18); `--count 1` prints `ok: 9 cases`.

Trace date: 2026-12-16.