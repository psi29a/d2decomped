# FUN_0047bdc0 — `chat_box_clear`

No argument, plain `RET`. Measured 2026-12-14 over `0x47bdc0..0x47bde9`: it wipes the
chat box and puts its two bookkeeping words back to zero. chat-commands.md:24 describes
the box — UTF-16 text at `0x7bb638`, 0x202 bytes, its character count at `0x7bb5e8` —
and :26 names this as the clear `FUN_00455f20` runs when it turns UI 5 on.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x47bdc0..0x47bdd3 | `PUSH 0x202` / `PUSH 0x0` / `PUSH 0x7bb638` / `CALL 0x00681ef0` / `ADD ESP,0xc` | the box text cleared by the CRT memset (`0x681ef0`, cel-descriptor-draw.md:66), 0x202 zero bytes |
| 0x47bdd4..0x47bddc | `MOV dword ptr [0x007bb5e8],0x0` | the character count goes to 0 |
| 0x47bdde..0x47bde8 | `MOV dword ptr [0x007bb5ec],0x0` / `RET` | the word that gates whether the box takes characters (chat-commands.md:30) goes to 0 |

The two words sit below the text, so a clear that runs long reaches other data before
the count is touched.

## The caller

`FUN_00455f20` calls it once, at `0x45604c`, right after `CMP EDI,0x5` / `JNZ`: the UI
index 5 branch of the UI on/off switch (Disasm 0x455f20..0x4562c0, 2026-12-14).

## The oracle

`tools/emu/chat_box_clear.py` writes junk over the text and 0x16 guard bytes past its
end, plants the two words, calls the real function and restores the span afterwards.
The mutants `length_short`, `length_long`, `value_one`, `buffer_shifted`,
`memset_skipped`, `count_kept` and `open_kept` bend the length, the fill byte, the
start of the clear or one of the two words; each is caught at the default count and at
`--count 1`.

```sh
cd tools/emu
.venv/bin/python chat_box_clear.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047bdc0` | `chat_box_clear` | No argument, plain `RET`: the CRT memset at `0x681ef0` zeroes the 0x202 bytes of box text at `0x7bb638`, then `0x7bb5e8` (the character count) and `0x7bb5ec` (the word that gates typing) are stored with 0. One call site, `FUN_00455f20` at `0x45604c` for UI 5. | No counterpart found in the tree |