# FUN_006611e0 — `overhead_text_copy`

Two stack arguments, `RET 8`, no callee-saved registers touched beyond the frame.
XrefsTo on `0x6611e0` on 2026-12-14 returns three call sites, listed below. The
function copies one NUL-terminated string out of a unit's overhead text record and
into a buffer of the caller: the bytes at `record + 0x10`, the terminating zero
included. Nothing bounds the copy and no CRT helper is called, so the loop is the
whole behaviour. chat.md:58 already calls this the copy that carries the node's text
to the two drawers that read it back.

## The callers

| Caller | Instruction | What it passes |
|---|---|---|
| `FUN_004a0b30` (the player text) | `0x4a0b45` `MOV ESI,[EBX+0xa4]`, then `0x4a0be2`..`0x4a0bea` `LEA EAX,[EBP-0x110]` / `PUSH EAX` / `PUSH ESI` | the record field and a stack buffer it reads byte by byte from `0x4a0bf1` |
| `FUN_004a0d20` (the object text) | `0x4a0dcf`..`0x4a0dd7` `LEA EAX,[EBP-0x298]` / `PUSH EAX` / `PUSH EBX` | a buffer handed to `_atol` at `0x4a0de3`, the string-id test chat.md:58 describes |
| `unit_overhead_send` (`FUN_00571620`, names.tsv) | `0x571642` `MOV EDI,[ESI+0xa4]`, then `0x5716e0`..`0x5716e8` `LEA EDX,[EBP-0x106]` / `PUSH EDX` / `PUSH EDI` | the same field and a stack buffer whose contents go on to `FUN_0053c750` |

Both drawers take the record from `unit + 0xa4`, the field `unit_text_free`
(`FUN_0049f3d0`, ui-module-frontier.md) releases.

## The disassembly (0x6611e0..0x6611fd)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x6611e0..0x6611e6 | `PUSH EBP` / `MOV EBP,ESP` / `MOV EAX,[EBP+0x8]` / `MOV EDX,[EBP+0xc]` | the frame; EAX is the record, EDX the caller's buffer |
| 0x6611e9..0x6611ec | `ADD EAX,0x10` / `SUB EDX,EAX` | EAX walks the source from `record + 0x10`; EDX becomes `buffer - (record + 0x10)`, the offset that turns the walking pointer into the store address |
| 0x6611ee | `MOV EDI,EDI` | a self-move with no effect |
| 0x6611f0..0x6611fa | `MOV CL,[EAX]` / `MOV [EDX+EAX*1],CL` / `ADD EAX,0x1` / `TEST CL,CL` / `JNZ 0x006611f0` | one byte at a time: read, store, step, test the byte just read, repeat. The store happens before the test, so the zero is stored too |
| 0x6611fc..0x6611fd | `POP EBP` / `RET 0x8` | EAX leaves one past the terminator; the two stack words are popped |

The neighbours in the same block are the accessors of the same record: `FUN_006611c0`
returns `+0`, `FUN_006611d0` returns `+4`, `FUN_00661200` returns `+0xc`,
`FUN_00661210` stores `+0xc`, `FUN_00661220` returns the byte `+8` and `FUN_00661230`
stores it; `FUN_00661240` allocates 0xc bytes through `FUN_0040b430` (its third
argument is the string at `0x6edea8`) and links a back pointer at `+0`. `FUN_006611e0` is the only one of
them that walks bytes, and the only one that takes a buffer.

```sh
cd tools/emu
.venv/bin/python copy_overhead_text.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006611e0` | `overhead_text_copy` | Two stack words, `RET 8`: it takes the overhead text record and a caller buffer, sets `EDX = buffer - (record + 0x10)` and then walks the source byte by byte, storing at `[EDX+EAX]` before testing the byte it read, so the NUL-terminated string at `record + 0x10` lands in the buffer with its terminator and EAX comes back one past that terminator. The copy carries no bound. Callers `unit_overhead_send`, `FUN_004a0b30` and `FUN_004a0d20`, the latter two reading the buffer back as a chat string id. No counterpart found in the tree |