# unit_client_event_hook — FUN_004ae4f0 (game.exe 1.14d)

`FUN_004ae4f0` (0x4ae4f0..0x4ae62c, fastcall ECX unit plus a naked EAX
event code) dispatches on the event code through two jump tables and runs
one of seven bodies; codes outside the tables reach a bare `RET`. The
static trace in `collision.md` ("A per-event client hook", batch 13)
matches this reading; the table bytes below are decoded from the exe:

```asm
004ae4f0  code == 0x158: body d
          code <= 0x158 (signed): idx = code - 0x96; idx <= 0xb5:
            byte = [0x4ae63c + idx]; jump [byte*4 + 0x4ae62c]
          code > 0x158 (signed): idx = code - 0x19d; idx <= 0x9d:
            byte = [0x4ae704 + idx]; ECX = byte; jump [byte*4 + 0x4ae6f4]
          table 0x4ae62c = c, b, a, ret; byte table 0x4ae63c (0xb6 bytes):
            0x96 -> c; 0x9d, 0x9e, 0x13f -> b; 0x14b -> a; rest -> ret
          table 0x4ae6f4 = f, e, g, ret; byte table 0x4ae704 (0x9e bytes):
            0x19d -> f; 0x1f1..0x1f4 -> e; 0x23a -> g; rest -> ret

body a (0x4ae522)  player = FUN_00463dd0 (client_player); player == 0: return
                   FUN_00620c10(unit, player); FUN_00465bf0(unit, 0)
body b (0x4ae544)  FUN_00649190(unit, 5); FUN_00648ce0([unit+0x2c], 0)
body c (0x4ae55c)  [0x7c0c5c] = unit
body d (0x4ae567)  player = FUN_00463dd0 (no null check); the 64-bit counter
                   at player+0x20/+0x24 steps: new = low*0x6ac690c5 + high,
                   the carry folded into high, written back. dir = the new
                   low byte & 0x3f overwrites the low byte of [ebp-4], the
                   prologue's saved-unit slot; the following MOV EAX,[ebp-4]
                   passes the merged dword (unit & 0xffffff00) | dir to
                   FUN_006488a0(path, slot) — path.md:68: the callee masks
                   its direction argument with & 0x3f. Bracketed by
                   FUN_00649030(path, 1) then FUN_00649030(path, 0)
                   (path.md:93: a zero argument sets flag 0x40).
body e (0x4ae5cd)  FUN_004ae400 with ECX = the jump-table byte (1 here);
                   the unit stays in ESI at that point
body f (0x4ae5d7)  r1 = FUN_0045ae20(unit, 0, 1); r2 = FUN_0045adf0(unit, r1);
                   r3 = FUN_004cdb40(unit, r2, 0x188); r3 != 0:
                   FUN_00621ce0(r3, unit)
body g (0x4ae607)  the same chain with tag 0x265, no tail call
```

Body d's stack-slot reuse is the delicate part: `[ebp-4]` holds the unit
from the prologue `PUSH ECX`, the direction byte lands in its low byte,
and the dword read of the slot passes the merged value. The collision.md
trace describes the direction as "the new low dword's low byte, masked
`& 0x3f`" — that is the value `FUN_006488a0` effectively uses after its
own mask; the oracle pins the merged dword as passed. Body e's `ECX` is
the byte-table value rather than the unit, which the disassembly shows
directly (`MOVZX ECX,byte[...]` then `CALL` with no reload).

## Oracle

`tools/emu/unit_client_event_hook.py` runs the function with the event code
in EAX and the unit in ECX. Fixtures per case: a unit block (+0x2c the path
block, +0x28 a decoy word), a player block (+0x20/+0x24 the seed words) and
the global at 0x7c0c5c seeded with a decoy. The model dispatches on the
table bytes read from the mapped image, so dispatch follows the exe
contents. The hooked callees answer from the case spec; the observables are
the logged call list, the global at 0x7c0c5c and the player seed words
after the run. 15 fixed cases; 23 planted model defects, each caught at
`--count 1` and at the default count.

Trace date: 2026-12-16.