# The cache-end wrapper, `FUN_00457420`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x457420 0x457435`, `Disasm 0x5fde10 0x5fde20`,
`Disasm 0x5ffe30 0x5ffe40`, `Disasm 0x44c890 0x44c8e0` and `XrefsTo 0x457420` on
2026-12-22, plus a scan of .text for calls to `0x5fde10`. The oracle is
`tools/emu/cache_end_wrapper.py`; it runs game.exe's own code with the three targets
hooked:

```sh
cd tools/emu && .venv/bin/python cache_end_wrapper.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00457420` | `cache_end_wrapper` | Saves ESI, copies ECX into it, passes that value as the one argument word to `lru_cache_end` and then to `spritecache_reset`, restores ESI from the same slot and tail-jumps to `FUN_00470290` | no counterpart found in d2d (not compared) |

## The twenty-one bytes

```
PUSH ESI                 ; 56            save the caller's ESI
MOV ESI,ECX              ; 8b f1         ECX -> ESI: the value both resets are given
PUSH ESI                 ; 56            one argument word for the first call
CALL 0x005fde10          ; e8 e7 69 1a   lru_cache_end (frontier-ring.md:348)
PUSH ESI                 ; 56            one argument word for the second call
CALL 0x005ffe30          ; e8 01 8a 1a   spritecache_reset (frontier-ring.md:166)
POP ESI                  ; 5e            restore it from that same slot
JMP 0x00470290           ; e9 5b 8e 01   tail jump, gfx.md
```

## What the two resets clean, and why the pair is lopsided

| Callee | Where its argument comes from | Its epilogue | Words it removes above its return address |
|---|---|---|---|
| `lru_cache_end` (`FUN_005fde10`) | `[EBP+8]`, tested for zero at 0x5fde1c | `POP ESI; POP EBP; RET 0xc` (0x5fdf3f..0x5fdf45) | twelve: three words |
| `spritecache_reset` (`FUN_005ffe30`) | `[EBP+8]`, read at 0x5ffe34 and tested at 0x5ffe39 | `POP EBP; RET 4` (0x5ffe84..0x5ffe87) | four: the one word |

So the wrapper hands `lru_cache_end` a single word while that callee removes three.
Nothing sits above the frame to supply the other two: its only caller is
`client_leave_game_teardown` (`FUN_0044c890`, names.tsv), whose `xor ecx,ecx; call
0x457420` at 0x44c8c2..0x44c8c4 leaves the stack empty above the return word, and a
scan of .text for calls to `0x5fde10` finds this single site (2026-12-22). The
measured consequence is the subject of the oracle: with the hooks popping what the
real epilogues pop, the wrapper's arithmetic leaves ESP eight bytes higher than the
save/restore pair assumes. The `POP ESI` at 0x45742f therefore restores a word from
above the frame rather than the one pushed at 0x457420, and the tail jump returns into
that stale word. What that means for a real session is outside this item — the
wrapper runs on the teardown path, where nothing checks the value it returns into.

## The oracle

`tools/emu/cache_end_wrapper.py` hooks `lru_cache_end` at three stack words and
`spritecache_reset` at one, matching their epilogues, and records for each of the
three targets its incoming ESP and argument words. The hook standing for the tail
target raises `ReachedTail` rather than returning, which unwinds the call without
letting control fall into the stale word. Each case passes a different ECX value from
`--seed`, because the wrapper takes no other input. Nine mutations are caught at the
default count and at `--count 1`: the two resets in the other order, the second reset
dropped, the tail jump missing, an extra `lru_cache_end` call, the argument not taken
from ECX, `lru_cache_end` assumed to clean one word only or a frame shifted by four,
`spritecache_reset` assumed to clean three words, and the wrapper's second call taking
no argument word.
