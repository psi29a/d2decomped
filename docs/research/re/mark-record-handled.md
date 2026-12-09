# Marks the record handled and hands it on `FUN_00488df0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x488df0..0x488e0b` with `objdump -d`, 2026-12-09.

```text
00488df0 PUSH EBP / MOV EBP,ESP
00488df3 MOV EAX,[EBP+8] / PUSH EAX      ; the record
00488df7 MOV DWORD PTR [EAX+0x18],0x1    ; handled
00488dfe MOV DWORD PTR [EAX+0x1c],0x0    ; result
00488e05 CALL FUN_00420290               ; the record, as handled
00488e0a POP EBP / RET 0x4
```

There is no gate, no branch and no global read. `grep -n "call.*0x488df0"` over an `objdump -d` dump of the
binary (one pass, 2026-12-09) lists no direct call site, so a handler installed in a table reaches it.

```sh
cd tools/emu
.venv/bin/python mark_record_handled.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00488df0` | `mark_record_handled` | One stack argument (ret 0x4), a message record: sets `+0x18` = 1 and `+0x1c` = 0, then calls `FUN_00420290(record)`. No condition and no global is involved. XrefsTo: 0 direct sites (measured 2026-12-09) | no counterpart found in the tree |

## What it belongs to

This is the shortest member of the family that names.tsv already describes: `syscmd_handled_gate`
(`FUN_0044c570`) masks a code word and then performs these same two writes plus the notify, and
`clear_messages_handler` (`FUN_00452090`) runs a timer step first and ends the same way. Both docs point at
`FUN_00420290` as the step that marks a message handled for the window procedure and hands it on, which is
also what d2common-items.md cites when it describes the drop-on-ground handler clearing its own globals.

So this function is that ending without any condition in front of it: whatever record reaches it comes back
marked handled with a zero result.

## Oracle

`tools/emu/mark_record_handled.py` hooks `FUN_00420290` and observes three things: the offset the callee
receives, both record fields, and whether the bytes past the record are still the sentinel they started as.
The record is placed 16 bytes into a larger allocation, which is what makes a handler that forwarded a
derived pointer instead of its own argument visible as a different offset rather than an identical trace.

The function takes no input beyond that pointer, so cases repeat it; the value being checked is the same each
time and four mutants carry the weight — the result write dropped, the handled write dropped, the notify call
dropped, and the argument shifted by one dword. Each is caught at `--count 1` as well as on the default run.