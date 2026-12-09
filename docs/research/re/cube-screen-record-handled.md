# The cube screen closes a record handled `FUN_0048a3b0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x48a3b0..0x48a3d4` with `objdump -d`, 2026-12-09.

```text
0048a3b0 PUSH EBP / MOV EBP,ESP
0048a3b3 CMP DWORD PTR ds:0x7bcbf0,0xe      ; menu.md: the cube panel's mode, set by FUN_0048a460
0048a3ba JNE  0x48a3d3                      ; any other mode: do nothing
0048a3bc MOV EAX,[EBP+8] / PUSH EAX        ; the record
0048a3c0 MOV DWORD PTR [EAX+0x18],0x1      ; handled
0048a3c7 MOV DWORD PTR [EAX+0x1c],0x0      ; result
0048a3ce CALL FUN_00420290                 ; marks the message handled and hands it on
0048a3d3 POP EBP / RET 0x4
```

Thirty-nine bytes, one stack argument (ret 0x4), one compare and one call. `grep -n "call.*0x48a3b0"` over an
`objdump -d` dump of the binary (one pass, 2026-12-09) returns no direct call site, so a table of handler
pointers reaches it as with the rest of this range.

```sh
cd tools/emu
.venv/bin/python cube_screen_record_handled.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0048a3b0` | `cube_screen_record_handled` | One stack argument (ret 0x4), a message record. When `DAT_007bcbf0` equals `0xe`, sets `+0x18` = 1 and `+0x1c` = 0 and calls `FUN_00420290(record)`; for any other panel mode the call is skipped and the record keeps whatever it arrived with. XrefsTo: no direct call site (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

The body is `mark_record_handled` (`FUN_00488df0`) behind a mode test, exactly as
trade-screen-record-handled.md describes the trade-screen variant of the same pair. The neighbour at
`FUN_0048a3e0`, which follows immediately, adds work after these three instructions under the same mode; see its
own entry in names.tsv.

So this handler is the closing step of that pair: a message reaching the cube panel comes back marked handled
with a zero result, and nothing else about it changes.

## Oracle

`tools/emu/cube_screen_record_handled.py` hooks `FUN_00420290` and reads both record fields back from a block
that starts at a sentinel, so an accepted mode shows the two writes and a refused one shows neither. Cases cycle
`DAT_007bcbf0` over `0xe` plus 0xd, 0xf and 0xa; four mutants are planted — a gate widened to also accept 0xf,
the handled store dropped, the result stored as 1 and the notify call dropped. Each is caught at `--count 1` as
well as on the default run.