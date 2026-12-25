# The game-list record clear, `FUN_00449d60`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x449d60 0x449d75`, `Disasm 0x681ef0 0x681f30` and `XrefsTo
0x449d60` on 2026-12-22. The oracle is `tools/emu/game_list_record_clear.py`; it
runs game.exe's own code with the CRT memset hooked:

```sh
cd tools/emu && .venv/bin/python game_list_record_clear.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00449d60` | `game_list_record_clear` | No stack word: pushes three words and calls the CRT memset on `DAT_0x799108`, then cleans those three words itself with `ADD ESP,0xc` — the record's 0x18c bytes are set to zero | no counterpart found in d2d (not compared) |

## The twenty-one bytes

```
PUSH 0x18c                 ; 68 8c 01 00 00   count, this word lands highest
PUSH 0x0                   ; 6a 00            value = 0
PUSH 0x799108              ; 68 08 91 79 00   destination, the last push is the first argument
CALL 0x00681ef0            ; e8 7f 81 23 00   the CRT memset
ADD ESP,0xc                ; 83 c4 0c         the caller cleans
RET                        ; c3
```

`0x681ef0` is the CRT `memset` that cel-descriptor-draw.md:66 documents. Its own
disassembly shows why the push order reads backwards relative to a C call: it takes
its destination from `[ESP+4]`, its fill byte from `[ESP+8]` and its count from
`[ESP+0xc]`, so the words above mean memset(`0x799108`, 0, `0x18c`). Unlike
`FUN_004fb180(r, g, b)` — which ends `RET 0xc` and cleans its own arguments — this
callee leaves them for the caller, which is what the `ADD ESP,0xc` undoes.

## What gets cleared

`XrefsTo 0x799108` aside, `game_list_record_get` (`FUN_00449d50`, names.tsv) returns
that address with a bare `MOV EAX,0x799108; RET`, and the docs already tie the two:
mcp-connect.md:65 records that it "returns it and `FUN_00449d60` zeroes it (the chat
loop, after reading)", mcp-connect.md:139 lists `DAT_0x799108` as 0x18c bytes, and
chatdlg.md:223 records the record being cleared after the loop reads it.

| Site | Function | What it does around the call |
|---|---|---|
| 0x4415fb, 0x441616, 0x441629, 0x44163a, 0x441654 | `bnet_poll` (`FUN_00441500`, names.tsv) | One unconditional call each, five of them; `XrefsTo 0x449d60` on 2026-12-22 lists nothing besides these five sites |

## The oracle

`tools/emu/game_list_record_clear.py` hooks the CRT memset with zero stack words,
matching its own epilogue, records the three words it receives and fills only as far
as those words say. Each case fills a 412-byte window — eight guard bytes before the
record, the record itself, then eight more after it — with a pattern that is not
zero: a pattern of 0x00 bytes, one of 0xff bytes, one arithmetic sequence, then random
patterns from `--seed`. The case compares the recorded words, the window afterwards,
EAX, the return word and ESP against the model. Eleven mutations are caught at the
default count and at `--count 1`: a count of 0x188 or 0x18d instead of 0x18c, a
destination four bytes over or eight under, the guard bytes cleared by an over-wide
fill, a non-zero fill byte, the memset not called or called twice, EAX taken as zero
rather than the destination, the return word missing and ESP off by four after the
`RET` (as if the callee had cleaned too).
