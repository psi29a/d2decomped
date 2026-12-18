# SOURCE: d2win button new — game.exe 1.14d

`FUN_00501290` is the constructor of the D2Win kind-6 button control. The gaps
row (`build/gaps/functions.tsv`, regenerated 2026-12-18) reads 270 bytes,
module SRC, file `Src/D2WinButton.cpp`, three callers; its status flips to
oracle with this document's companion `tools/emu/d2win_button_new.py`.
Related rows: `char-create-table.md:189` sends kind-6 records to
`FUN_00501290` ("Button (chrome + label + click)"), `char-select.md:160`
describes the type-6 press/release rule, `d2win-key-trigger.md:5` gives the
key the constructor stores at +0x50 and the +0x30 selector, and
`frontend-menu-table.md:179` gives the draw handler and the x/y/width/height/
label offsets of the built control. The names.tsv row of `control6_set_5c`
(`FUN_00500b20`) shows +0x5c is rewritten after construction.

Re-check the disassembly with:

```sh
H="${GHIDRA_INSTALL_DIR:+$GHIDRA_INSTALL_DIR/support/analyzeHeadless}"
if [ ! -x "$H" ]; then H=$(command -v ghidra-analyzeHeadless || command -v analyzeHeadless || echo "$(brew --prefix ghidra)/libexec/support/analyzeHeadless"); fi
"$H" tools/ghidra/project D2Decomp \
  -process game.exe -noanalysis -readOnly -scriptPath tools/ghidra/scripts \
  -postScript Disasm 0x501290 0x5013a0 /tmp/bk755-d.txt
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00501290` | `d2win_button_new` | ECX x, EDX bottom y plus nine stack words w0..w8 (RET 0x24): debug-allocates a 0x274-byte control tagged `.\Src\D2WinButton.cpp` and zeroes it; type 6 at +0, w2 at +4, the two live words `[0x6ce268]`/`[0x6ce270]` ORed into +8, x at +0xc, y at +0x10, width w0 at +0x14, height w1 at +0x18, the draw handler `0x500db0` at +0x1c, the press `0x501090` and release `0x501150` handlers at +0x24/+0x28, `0x5011f0` at +0x30 when the key w4 is nonzero and 0 without, the callback w3 at +0x34, w6 at +0x40, the key at +0x50, `((w1 + 0xff) >> 8) * ((w0 + 0xff) >> 8)` with the arithmetic shift at +0x54, doubled when +0x40 carries bit 0x20 and 0 without at +0x58, w5 at +0x5c, `wide_copy` of the string `FUN_00524a30` resolves w7 to at +0x64 when w7 is nonzero, and w8 at +0x268; `FUN_004f9210` appends the control to the control list and EAX hands it back | no counterpart: d2d's front end builds its buttons itself |

The name follows the file tag the function passes to the allocator
(`.\Src\D2WinButton.cpp`, the string at `0x6dc8b8`) and the sibling
constructors of the same family: `d2win_timer_new` (`FUN_004fd9d0`,
`D2WinTimer.cpp`), `list_control_new` (`FUN_005075e0`) and the kind-10
progress-bar constructor of `.\Src\D2WinProgressBar.cpp`.
`d2win-key-trigger.md:5` already calls `FUN_00501290` "the constructor that
builds a type-6 control".

## FUN_00501290

Head bytes at `0x501290`: `55 8b ec 53 56 57 6a 00 8b fa 8b d9 6a 24 ba b8`.

```text
00501290  push ebp / mov ebp,esp / push ebx / push esi / push edi
00501296  push 0 / mov edi,edx / mov ebx,ecx / push 0x24
0050129e  mov edx,0x6dc8b8 / mov ecx,0x274 / call 0x40b380   ; debug allocator
005012ad  push 0x274 / mov esi,eax / push 0 / push esi / call 0x681ef0  ; _memset
005012bc  mov ecx,[ebp+0x10] / mov edx,[ebp+0xc] / mov dword ptr [esi],6
005012c8  mov eax,[0x6ce268] / or [esi+8],eax / mov eax,[esi+8] / or eax,[0x6ce270]
005012d9  mov [esi+4],ecx / mov [esi+8],eax / mov eax,[ebp+0x18]
005012e2  add esp,0xc / mov [esi+0x10],edi / xor edi,edi
005012ea  mov ecx,eax / neg ecx / sbb ecx,ecx / and ecx,0x5011f0
005012f6  mov [esi+0x30],ecx / mov ecx,[ebp+0x20] / mov [esi+0x18],edx
005012ff  mov edx,[ebp+0x14] / mov [esi+0x40],ecx / mov ecx,[ebp+0x24]
00501308  cmp ecx,edi / mov [esi+0xc],ebx / mov ebx,[ebp+8]
00501310  mov [esi+0x34],edx / mov edx,[ebp+0x1c] / mov [esi+0x14],ebx
00501319  mov [esi+0x1c],0x500db0 / mov [esi+0x24],0x501090 / mov [esi+0x28],0x501150
0050132e  mov [esi+0x2c],edi / mov [esi+0x3c],edi / mov [esi+0x44],edi / mov [esi+0x48],edi
0050133a  mov [esi+0x50],eax / mov [esi+0x5c],edx / je 0x501351
00501342  call 0x524a30 / lea ecx,[esi+0x64] / mov edx,eax / call 0x5267e0  ; wide_copy
00501351  mov eax,[ebp+0xc] / add eax,0xff / lea ecx,[ebx+0xff]
0050135f  sar ecx,8 / sar eax,8 / imul eax,ecx / test byte ptr [esi+0x40],0x20
0050136c  mov [esi+0x54],eax / je 0x501375 / add eax,eax / jmp 0x501377
00501375  xor eax,eax / mov [esi+0x58],eax / mov eax,[ebp+0x28]
0050137d  push esi / mov [esi+0x268],eax / mov [esi+0x26c],edi / mov [esi+0x270],edi
00501390  call 0x4f9210 / pop edi / mov eax,esi / pop esi / pop ebx / pop ebp / ret 0x24
```

The frame keeps x in EBX and the bottom y in EDI across the allocator calls;
the nine stack words sit at `[ebp+8]..[ebp+0x28]` and `ret 0x24` removes
them. The debug allocator `FUN_0040b380` runs with ECX 0x274, EDX the file
string and the stack words 0x24 and 0 (celcmp.md and character-save-read.md
describe the same allocator); `_memset` then zeroes the whole 0x274 bytes, so
the words the constructor does not name read 0.

The two live table words ORed into +8 measured 1 and 4 under
`tools/emu/d2win_button_new.py` on 2026-12-18 (bit-ops.md:55-57 gives the
table's role). The +0x30 selector is the `neg`/`sbb`/`and` idiom: the key
handler `0x5011f0` (`control6_key_trigger`) lands there only when w4 is
nonzero, which is the rule `d2win-key-trigger.md:5` reads off this
constructor. The handlers at +0x24/+0x28 are the press `FUN_00501090` and
release `FUN_00501150` pair `char-select.md:160` describes; the draw handler
at +0x1c is `FUN_00500db0` per `frontend-menu-table.md:179`.

The area pair at +0x54/+0x58 uses `sar`, so the shifts are arithmetic and a
dimension word with its sign bit set wraps through the 32-bit `add 0xff`
before the `sar 8` (for example `0xffffffff + 0xff = 0xfe`, whose arithmetic
shift gives 0); +0x58 doubles +0x54 only when the word the constructor
stored at +0x40 (w6) carries bit 0x20. The test reads +0x40 back through the
control, so the value w6 brings in decides it at build time; the press and
release handlers keep state at +0x40/+0x44/+0x48 afterwards
(`d2win-key-trigger.md`), and `control6_set_5c` (`FUN_00500b20`, names.tsv)
rewrites +0x5c once the control exists — the constructor seeds that slot with
w5.

The label gate is w7 itself: nonzero, the code calls `FUN_00524a30` with w7
in ECX and `wide_copy` (`FUN_005267e0`, names.tsv) copies the resolved string
into the +0x64 buffer including its terminator unit; zero, the buffer stays
zeroed. The tail hands the control to `FUN_004f9210`, the control-list append
`char-create-table.md:214` names, and returns it in EAX.

## Callers

XrefsTo on `0x501290` (2026-12-18) gives three sites:

- `0x4f94fb` in `FUN_004f93c0`, the record processor of `char-create-table.md:177-189`
  (kind 6 = button). Its dispatch head loads ECX from the record's +0x1c and
  dereferences it once when nonzero, then the kind-6 block passes ECX the
  record's +4 (x), EDX its +8 (bottom y), w0 the +0xc (width), w1 the +0x10
  (height), w2 the dereferenced +0x1c word (0 when the pointer is 0), w3 the
  +0x20 (callback), w4 the +0x14 (key), w5 the +0x24, w6 the +0x2c, w7 the
  +0x18 (label id) and w8 the +0x28.
- `0x43fde2` in `FUN_0043fc20` and `0x441d5f` in `FUN_00441b70`, the chat
  front-end constructors that `d2win-key-trigger.md:6` names as the callers
  feeding `control6_set_5c` (`FUN_00500b20`) as well.

## Reproducing

```sh
cd tools/emu
.venv/bin/python d2win_button_new.py --exe /path/to/game.exe --mutation-check
```

200 cases and 20 planted defects, 18 of the cases fixed: plain, key_set,
key_max, label_set, label_one, double_020, double_plus, no_double_010,
dim_zero, dim_small, dim_256, dim_sign_w, dim_sign_h, dim_sign_both, xy_null,
words_distinct, max_words, second_plain. The mutants: kind_not_six,
masks_or_skipped, xy_swapped, wh_swapped, draw_wrong, press_release_swapped,
key_selector_inverted, key_not_stored, callback_offset, word6_offset,
word5_offset, label_check_dropped, label_id_wrong, area_shr,
area_off_by_one, double_bit_wrong, area_not_doubled, tail_not_stored,
list_link_missing, memset_size_wrong.