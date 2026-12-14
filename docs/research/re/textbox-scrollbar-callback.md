# The text box scrollbar callback wiring, `FUN_004fc6e0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4fc6e0 0x4fc71a` on 2026-12-14.  The oracle is
`tools/emu/textbox_scrollbar_callback.py`; it runs game.exe's own code with no
files and no MPQs:

```sh
cd tools/emu && .venv/bin/python textbox_scrollbar_callback.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fc6e0` | `textbox_scrollbar_callback` | Fastcall ECX a control, EDX the callback.  Asserts the control (line `0x5aa`) and its kind 4 (line `0x5ab`), then tail-jumps to `scrollbar_set_5c` with ECX = the control's scrollbar at `+0x90` and EDX unchanged, so the callback lands in the bar's `+0x5c` | not ported |

## `FUN_004fc6e0` (`textbox_scrollbar_callback`)

58 bytes:

```
004fc6e0  TEST ECX,ECX
004fc6e2  JNZ  0x004fc703               ; a control: check its kind
004fc6e4  PUSH 0x5aa                    ; null control
004fc6e9  CALL 0x00408090               ; assert_caller_address: gives back a site dword
004fc6ee  PUSH EAX
004fc6ef  PUSH 0x6cc837                 ; the name, a byte that is NUL
004fc6f4  CALL 0x00408a60               ; the fatal report
004fc6f9  ADD  ESP,0xc
004fc6fc  PUSH -0x1
004fc6fe  CALL 0x00681e09               ; does not return
004fc703  CMP  dword ptr [ECX],0x4
004fc706  JZ   0x004fc70f
004fc708  PUSH 0x5ab                    ; not a kind 4
004fc70d  JMP  0x004fc6e9               ; the same report, that line
004fc70f  MOV  ECX,dword ptr [ECX + 0x90]
004fc715  JMP  0x00508000               ; scrollbar_set_5c, EDX still the value
```

Two asserts share one report body: `0x4fc6e4` falls into it with `0x5aa` and
`0x4fc708` jumps into `0x4fc6e9` with `0x5ab`.  The `ADD ESP,0xc` at `0x4fc6f9`
clears the three words the report pushed, so the path is balanced when the exit
runs.

The two registers that leave are the point.  `ECX` becomes the control's `+0x90`
field and `EDX` keeps the value the caller passed, which is what
`FUN_00508000` (`scrollbar_set_5c`, [src-frontier.md](src-frontier.md):165) wants:
it requires the dword at `[p]` to be 5 and stores `EDX` at `[p + 0x5c]`.  The
`+0x90` field of a kind-4 control is its scrollbar, the one `FUN_00507ee0`
destroys in `FUN_004fc960` (`textbox_destroy`, line 0xcc of the same file), and
`+0x5c` is the field `FUN_00508120` (`scrollbar_mouse`) calls back.

The caller is `FUN_0043ae30` at `0x43af40` (XrefsTo, measured 2026-12-14), which
loads `ECX` from `[DAT_00779c84]`, the record whose control `FUN_004fc6a0`
(`textlist_clear`) has just reset, and `EDX` with `0x439df0`.
[char-select.md](char-select.md):48 records that call for record `0xa7`: "Change
callback wired by `FUN_004fc6e0(0xa7, 0x439df0)`", with `0x439df0` the on-change
handler that steps the join-games list by two rows.

## The oracle

`tools/emu/textbox_scrollbar_callback.py` fills a control block (`0x98` bytes:
the kind at `+0`, the scrollbar at `+0x90`, a distinct word at `+0x94`) and a
scrollbar block (`0x60` bytes) with a sentinel byte, and hooks `FUN_00508000` with
a recording stand-in so the trace stays on this function.  Each case checks the
event log — the line the formatter receives, the reported name and the site dword,
the exit code, and for the forward the two registers the jump carries — plus EAX,
the ESP the call leaves, the incoming `EBX`, `EDX`, `ESI` and `EDI`, and both
blocks byte for byte, since the function writes nothing itself.

The seven fixed cases hold a null control (with kind 4 and with kind 7), a kind-4
control forwarding, a kind-5 control asserting, a kind-4 control whose `+0x90` is
null, one whose `+0x94` differs from `+0x90`, and one forwarding a value of its
own.  The random cases draw the control and the scrollbar (each a quarter null),
a kind from 0, 1, 2, 4, 5, 6 and `0xFFFF`, both words and the value.  Eleven
mutants are planted in the model: `null_check_dropped`, `null_line_wrong`,
`kind_check_dropped`, `kind_compare_is_five`, `kind_line_wrong`,
`report_text_wrong`, `site_dword_dropped`, `report_without_the_exit`,
`forwards_the_control`, `scrollbar_field_is_four_off` and `value_dropped`.  The
run prints `ok: 32 cases for FUN_004fc6e0 textbox_scrollbar_callback`, one
`caught FUN_004fc6e0.<claim>` line per mutant and `mutants ok`; `--count 1` gives
the seven fixed cases with the same eleven mutants.