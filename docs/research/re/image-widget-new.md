# FUN_004fd770 — `image_widget_new`

The kind-13 control builder. `char-create-table.md`'s record processor
(`FUN_004f93c0`) routes descriptor kind 13 here, pushing five words taken from
the descriptor; XrefsTo finds that one call site at 0x4f94af and nothing else.
The source tag it passes is `.\Src\D2WinImage.cpp`, line 0x3b.

## The disassembly (0x4fd770..0x4fd818)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4fd77f..0x4fd789 | `PUSH 0x3b` / `MOV EDX,0x6dc858` / `LEA ECX,[EDI+0x54]` / `CALL FUN_0040b380` | the debug allocator: size 0x54 in ECX, the file string in EDX, line 0x3b and 0 on the stack |
| 0x4fd78e..0x4fd794 | `PUSH 0x54` / `MOV ESI,EAX` / `PUSH EDI` / `PUSH ESI` / `CALL FUN_00681ef0` / `ADD ESP,0xc` | `_memset` clears the 0x54-byte block; the answer is unused |
| 0x4fd79f..0x4fd7b9 | `MOV dword ptr [ESI],0x2` / `MOV EAX,[0x6ce268]` / `OR dword ptr [ESI+0x8],EAX` / `MOV EAX,[ESI+0x8]` / `OR EAX,[0x6ce270]` / `MOV [ESI+0x8],EAX` | the kind marker 2 at +0, then the flags word at +8 ORed with the two live table words |
| 0x4fd7bc..0x4fd7ce | the field stores | +4 = `[EBP+0x10]`, +0xc = ECX, +0x10 = EDX, +0x14 = `[EBP+8]`, +0x18 = `[EBP+0xc]` |
| 0x4fd7d1..0x4fd7df | `PUSH ESI` then `MOV dword ptr [ESI+0x1c],0x4fd470` / `MOV dword ptr [ESI+0x24],0x4fd5d0` | the record handed to the control list append, then the two methods: `image_band_tile_draw` and `widget_entry_hit_dispatch` |
| 0x4fd7df..0x4fd7fb | the zero stores, then `MOV dword ptr [ESI+0x44],0x5` | +0x28, +0x2c, +0x30, +0x34, +0x3c, +0x40 and +0x48 stay 0; the mode word at +0x44 is 5 |
| 0x4fd802 / 0x4fd805 | `MOV dword ptr [ESI+0x4c],EDX` / `MOV dword ptr [ESI+0x50],EAX` | the two split words, from `[EBP+0x14]` and `[EBP+0x18]` |
| 0x4fd808 | `CALL 0x004f9210` | the control list append, one stack word |
| 0x4fd80e..0x4fd815 | `MOV EAX,ESI` / `MOV ESP,EBP` / `POP EBP` / `RET 0x14` | the record in EAX; five stack words popped |

One hundred and sixty-eight bytes (0xa8 through the three-byte `RET 0x14` at 0x4fd815, exclusive end 0x4fd818), fastcall on
ECX and EDX plus five stack dwords. The two flag words at `0x6ce268` and
`0x6ce270` are the same pair `widget_entry_hit_dispatch` gates on and
`control_set_hidden` tests, so a fresh control starts with the screen's current
visibility bits already in place.

The kind-13 record is the sibling of the kind-2 sprite control
`FUN_004fd6c0`: same source file, same marker 2, same two method pointers at
+0x1c and +0x24, except that one installs `sprite_control_draw` at +0x1c and
carries 0x4c bytes with line 0x1d. Here the +0x1c slot holds
`image_band_tile_draw`, whose cut arrays read the control's +0xc, +0x10, +0x14,
+0x18 and +0x4c/+0x50 words — the five values this constructor takes as
arguments (image-band-tile-draw.md).

```sh
cd tools/emu
.venv/bin/python image_widget_new.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fd770` | `image_widget_new` | Fastcall ECX and EDX plus five stack dwords, `ret 0x14`, returns the record. Debug allocates 0x54 bytes tagged `.\Src\D2WinImage.cpp` line 0x3b, clears them, writes the marker 2 at +0, ORs `[0x6ce268]` and `[0x6ce270]` into the flags at +8, stores the arguments at +4/+0xc/+0x10/+0x14/+0x18/+0x4c/+0x50, installs `image_band_tile_draw` at +0x1c and `widget_entry_hit_dispatch` at +0x24, sets the mode 5 at +0x44 and appends the control to `DAT_007d55bc` through `FUN_004f9210`. One caller, the kind-13 arm of `FUN_004f93c0` at 0x4f94af (measured 2026-12-24) | no counterpart found in the tree |

## What belongs to it

`FUN_004f9210` is the control-list append: with `DAT_007d55bc` null it adopts
the record as head, otherwise it walks the `+0x3c` next chain to the last link
and splices after it; it answers 1 either way. `d2win_timer_new`
(`FUN_004fd9d0`, kind 8) calls the same function with the same shape, so the
append is the family's registration step rather than anything specific to this
kind.

The two method pointers are the interesting pair. `image_band_tile_draw`
requires word 0 to be 2 and then cuts the control's rectangle into a 3x3 band
grid from the +0xc/+0x10/+0x14/+0x18 corners and the +0x4c/+0x50 split words;
`widget_entry_hit_dispatch` gates on the flags word this constructor ORs in and
then tests a point against the entry array at +0x48, which stays 0 here. Both
therefore depend on fields this function writes, which is why the record's
layout is worth pinning down.

## Oracle

`tools/emu/image_widget_new.py` hooks the allocator (recording the size, line,
ECX and file-string arguments and handing back a junk-filled block), `_memset`
(recording ptr, value and size) and the list append (recording the pushed
record), then calls the function with the seven inputs and checks the returned
pointer, each field of the 0x54-byte record against a byte-exact expectation,
and the link. Five fixed cases cover a plain build, a null register pair, an
a word set of zeros, a second control built after the first (the first must
still read the same) and both flag words set; the random sweep varies the seven
inputs and the two flag words.

Nine mutants each plant one defect — `kind_not_two`, `flags_or_skipped`,
`pair_swapped`, `stack_words_shifted`, `draw_pointer_wrong`,
`dispatch_pointer_wrong`, `mode_five_missing`, `memset_size_wrong` and
`list_link_missing` — and a fixed case catches each of them, so `--count 1`
reports the same nine.