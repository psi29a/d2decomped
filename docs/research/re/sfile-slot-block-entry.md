# The hash-slot block entry, `FUN_004155b0`

One-line summary: turns an MPQ hash slot into the address of its block entry — the base
at archive +0x13c plus 0x2c times the slot's offset word at +0xc of the 16-byte table.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x4155b0 0x4155c8` and `XrefsTo 0x4155b0` (two call sites). The oracle is
`tools/emu/sfile_slot_block_entry.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python sfile_slot_block_entry.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_004155b0` | `sfile_slot_block_entry` | Twenty-three bytes: loads the archive's hash-slot table pointer from +0x140 into EDX, shifts the EAX slot index by 4, reads the u32 at table + slot×16 + 0xc, multiplies it by 0x2c and adds the base word at +0x13c; plain `RET`. EDX leaves as the table pointer whatever it held on the way in | no counterpart (the MPQ hash-lookup arithmetic) |

## Disassembly

```
004155b0  mov edx,[ecx+0x140]      ; the archive's 16-byte hash-slot table
004155b6  shl eax,4               ; EAX = the hash slot index
004155b9  mov eax,[edx+eax+0xc]   ; the slot's block-offset word at +0xc
004155bd  imul eax,eax,0x2c       ; one entry of the 0x2c-byte block table
004155c0  add eax,[ecx+0x13c]     ; plus the archive's block-table base
004155c6  ret
```

Stock bytes: `8b 91 40 01 00 00 c1 e0 04 8b 44 02 0c 6b c0 2c 03 81 3c 01 00 00 c3`
(read from the image on 2026-12-23).

## What storm-file.md says

The reached-code table of [storm-file.md](storm-file.md) reads it as "returns archive
+0x13c + 0x2c × the u32 at +0xc of the slot's 16-byte entry (table at archive +0x140),
the slot's block entry", and its `FUN_004155d0` row describes the hash lookup that walks
those very 16-byte entries until one is free — the same table this function indexes into.

## The call sites

XrefsTo on 2026-12-23 lists two sites, both after a hash lookup hands back a slot index:
`0x4174ea` inside `storm_verify_signature` (`FUN_004172f0`, names.tsv), which looks the
`(signature)` entry up and then works on its block, and `0x4180d4` inside `FUN_00417f10`.

## How the oracle checks it

`tools/emu/sfile_slot_block_entry.py` allocates an archive struct and a slot table per
case, seeds the +0x13c base, the +0x140 table pointer, the slot's +0xc entry word and
neighbouring words (+0x8 of the entry, +0x138 of the archive) with different values so a
wrong offset or stride shows, runs the stock body natively and compares EAX, ECX, EDX —
which leaves as the table pointer — the other registers, ESP and the untouched base word
against a model transcribed from the twenty-three bytes. Sixteen mutations cover a wrong
entry offset, an unread entry word, 0x2b or no stride, the neighbour's base, a dropped
base or index, EDX surviving from its preset, zeroed registers and an off-by-one `ret`.