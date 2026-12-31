# SOURCE: edit box create — game.exe 1.14d

`FUN_005001d0` is the kind-1 control constructor of the D2Win screen
records: it turns one 0x30-byte record of the record processor's pool into a
0x284-byte edit box — text state, caret, font pair, the mouse and click
handlers, the test-and-clear handler — and adds it to the control list. The
gaps row (`build/gaps/functions.tsv`, regenerated 2026-12-18) reads 298 bytes,
status cited, one call site and three callees; the queue file attributes it to
Src/D2WinEditBox.cpp. Its status flips to oracle with this document's
companion `tools/emu/editbox_create.py`. Related rows:
`char-create-table.md:184` lists it as the kind-1 handler of the record
processor `FUN_004f93c0`, `src-frontier.md:99-101` and the names.tsv rows of
`editbox_test_and_clear_280` (`FUN_004fe350`), `editbox_click_at`
(`FUN_004fe710`) and `editbox_mouse` (`FUN_004ffbf0`) cover three of the
handlers it stores, and `editbox_pair_link` (`FUN_004fddd0`) wires the
+0x278/+0x27c pair links this constructor zeroes.

Re-check the disassembly with:

```sh
H="${GHIDRA_INSTALL_DIR:+$GHIDRA_INSTALL_DIR/support/analyzeHeadless}"
if [ ! -x "$H" ]; then H=$(command -v ghidra-analyzeHeadless || command -v analyzeHeadless || echo "$(brew --prefix ghidra)/libexec/support/analyzeHeadless"); fi
"$H" tools/ghidra/project D2Decomp \
  -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts \
  -postScript Disasm 0x5001d0 0x500300 /tmp/bk758-d.txt
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005001d0` | `editbox_create` | RET 0x24, nine stack words plus ECX and EDX: ECX the record's +4 (x), EDX the record's +8 (y), then s9 = record+0xc (w), s8 = record+0x10 (h), s7 = record+0x24, s6 = record+0x18, s5 = the record+0x1c cell's first dword (0 when record+0x1c is 0), s4 = record+0x24, s3 = record+0x20 (callback), s2 = record+0x2c, s1 = record+0x28 (a font pair pointer or 0). Debug-allocates 0x284 bytes (`.\Src\D2WinEditBox.cpp` at `0x6dc888`, line 0x39), memsets them and fills: +0 type 1, +4 the parent word, +8 the state masks ORed (`DAT_006ce268` then `DAT_006ce270`), +0xc x, +0x10 y, +0x14 w, +0x18 h, +0x1c and +0x24 the handler pair selected by bit 3 of s2 (with it: `FUN_004ff620` and `FUN_004fe710`; without: `FUN_004ffe50` and `FUN_004ffbf0`), +0x28 `FUN_004fe350`, +0x34 the callback, +0x40 s7, +0x44 s6, +0x48 0x100, +0x54 -1, a zero word at +0x5c, +0x25c 0 (caret), +0x260 s2, +0x264 s4, +0x270/+0x274 the font pair's dwords or {1, 0} when s1 is 0, +0x278/+0x27c 0; then `FUN_004f9210` adds the control and EAX hands it back | no counterpart: d2d has no edit box object (`src-frontier.md:99` groups the kind-1 helpers as cited-only) |

The name follows the sibling constructors of the same dispatch:
`account_list_create` (`FUN_00507ca0`, kind 12) and `d2win_timer_new`
(`FUN_004fd9d0`, kind 8) share the alloc-zero-fill-register shape; this one
fills the kind-1 edit box. `char-create-table.md:184` called it the
"Kind-1 marker"; the disassembly shows a control build: allocation, state,
handlers and the list add.

Bit 3 of the record's flags gives a box of several lines: `FUN_004ff620`
draws it and `FUN_004fe710` takes its clicks. The one kind-1 record in
game.exe with that bit is `0x70e740` (432, 387, 327 x 150), used only at
`0x445b76`, in Battle.net's `FUN_00445a80` (out-of-scope.tsv). So both are
Battle.net's, and d2d has neither.

## FUN_005001d0

Head bytes at `0x5001d0`:
`55 8b ec 51 53 56 57 33 ff 57 8b da 89 4d fc` — PUSH EBP; MOV EBP,ESP;
PUSH ECX/EBX/ESI/EDI; XOR EDI,EDI; PUSH EDI (the allocator's zero flag);
MOV EBX,EDX (y); MOV [EBP-4],ECX (x kept for +0xc).

```text
005001df  PUSH 0x39 ; MOV EDX,0x6dc888 ; MOV ECX,0x284
005001eb  CALL 0x40b380             ; debug alloc: D2WinEditBox.cpp line 0x39 (RET 8)
005001f9  CALL 0x681ef0             ; CRT memset(node, 0, 0x284); the ADD ESP at 0x50023e pops
00500204  MOV dword ptr [ESI],0x1   ; type 1
0050020f  OR  dword ptr [ESI+0x8],EAX ; +8 |= DAT_006ce268, then |= DAT_006ce270
00500233  MOV [ESI+0xc],EDX         ; +0xc = x ; 0x50024e: +0x10 = y (EBX)
00500241  AND EAX,0x8               ; bit 3 of s2 (record+0x2c)
0050025e  MOV EDX,0x4ff620 ; JNZ ; else 0x4ffe50 -> +0x1c
0050026f  MOV EAX,0x4fe710 ; JNZ ; else 0x4ffbf0 -> +0x24
0050028f  MOV dword ptr [ESI+0x28],0x4fe350 ; the test-and-clear handler
005002a2  MOV [ESI+0x34],EDX        ; +0x34 = the callback (s3)
005002b2  MOV [ESI+0x260],ECX       ; +0x260 = s2 ; 0x500284: +0x264 = s4
005002b8  JZ 0x5002cd               ; s1 (the font pointer) zero:
005002cd  MOV [ESI+0x270],0x1       ; +0x270 = 1, +0x274 = 0
005002ba  (present) +0x270/+0x274 = *s1, *(s1+4)
005002ea  CALL 0x4f9210             ; add to the control list (one stack word)
005002f7  RET 0x24
```

The parent word is the record+0x1c cell's first dword: the processor's
prologue reads `[EAX+0x1c]` and, when it is non-zero, replaces ECX with
`*ECX` before the pushes, so +4 holds the cell's content and 0 when the
record carries no cell. record+0x24 reaches the control twice: +0x40 (from
the seventh push) and +0x264 (from the fourth). +0x48 takes 0x100 and +0x54
takes -1; +0x5c takes a zero word; the caret index +0x25c, the filter word
+0x268 and the pair links +0x278/+0x27c start at 0.

## Callees

- `FUN_0040b380`: the debug allocator — ECX the size, EDX the file string,
  two stack words (line, flag), callee pops them (RET 8). Hooked in the
  oracle: it records size, string, line and flag and returns a poisoned block.
- `FUN_00681ef0`: the CRT `memset` (`cel-descriptor-draw.md:66`: ECX, the
  byte and the count read through ESP); cdecl here — the `ADD ESP,0xc` at
  `0x50023e` pops its three words. Hooked: it writes the case's zero fill.
- `FUN_004f9210`: the control-list add (`char-create-table.md:214`), one
  stack word, callee pops it. Hooked: it records the control pointer.

## Callers

XrefsTo on `0x5001d0` (2026-12-18) gives one site: `0x4f943f` in
`FUN_004f93c0`, the record processor of `char-create-table.md:180`, whose
jump table sends kind-1 records here. The case block pushes, from the
0x30-byte record: +0x28, +0x2c, +0x20, +0x24, the prologue's dereferenced
+0x1c cell, +0x18, +0x24 again, +0x10 and +0xc, with ECX = record+4 and
EDX = record+8 — the nine stack words above. Record +0x14 is not read.

## Reproducing

```sh
cd tools/emu
.venv/bin/python editbox_create.py --exe /path/to/game.exe --mutation-check
```

200 cases and 17 planted defects, 6 of the cases fixed: distinct words so a
swap shows, bit 3 of record+0x2c set and clear, a present and a null font
pair, a null cell and a cell whose dword is 0, the signed extremes and
record+0x24 zero. The mutants: kind_wrong, parent_ignored, state_or_dropped,
state_g1_only, xy_swapped, wh_swapped, flag8_ignored, click_pair_swapped,
test_handler_wrong, callback_from_r24, w44_from_r24, size_word_zero,
sentinel_54_zero, font_default_missing, font_fields_swapped, r2c_not_stored,
memset_size_short. `--count 1` runs the 6 fixed cases only.