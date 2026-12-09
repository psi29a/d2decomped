# One instruction that raises `DAT_007bce28` `FUN_0048a6e0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x48a6e0..0x48a6ea` with `objdump -d`, 2026-12-09.

```text
0048a6e0 MOV DWORD PTR ds:0x7bce28,0x1     ; the store is the whole body
0048a6ea RET
```

Eleven bytes, no argument, no other read and one global written.

```sh
cd tools/emu
.venv/bin/python set_7bce28.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0048a6e0` | `set_7bce28` | Sets `DAT_007bce28` to 1 and returns; no argument, no call, no branch. XrefsTo: no direct call site and no absolute pointer in the image (both measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

Its mirror sits ten bytes later: `clear_7bce28` (`FUN_0048a6f0`) writes 0 and unnamed-frontier.md lists its three
call sites at 0x4b88ca, 0x4b899b and 0x4b8d63. `DAT_007bce28` is read once in the whole text, at 0x48fb3c inside
the handler around 0x48fac0: the dword decides between two hover-text positions (one built from
`DAT_007a2858 + 0x113`, the other from `DAT_007a2858 + 0xdf`), and the same handler tests `DAT_007bcd34` right
after — the first word of the pair panel-pair-store writes.

So this setter has no caller inside the executable, which means whatever raises it goes through an indirect path
not present as a pointer in the image. That is worth recording alongside the instruction rather than filling in
a role for it.

## Oracle

`tools/emu/set_7bce28.py` calls the function with no arguments and reads back `DAT_007bce28` plus the two words on
either side of it, which start at a sentinel so a stray write shows up. Three mutants are planted on the value:
the store left out, 0 written (what `clear_7bce28` does) and -1 instead of 1. Each is caught at `--count 1`.