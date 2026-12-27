# The simulate-hotkey thunk, `FUN_006b00e4`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b00e4 0x6b00ea`, `XrefsTo 0x6b00e4` (two references, both in one caller), plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/imm_simulate_hotkey_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python imm_simulate_hotkey_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b00e4` | `imm_simulate_hotkey_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc104]`, the import slot pefile names `IMM32.dll!ImmSimulateHotKey` (imported by name). game-functions.tsv already lists the entry under that name. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no IME layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b00e4  JMP dword ptr [0x6cc104]   ; ff 25 04 c1 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `ImmSimulateHotKey`, and a call reaching it
without a handler makes the harness report `emu: unstubbed import ImmSimulateHotKey`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists two references, 0x47b241 and 0x47b284, both inside `FUN_0047b090` (IME
initialization). They are the fallback of the same gate seen at the IsIME thunk's sites: after
`ImmIsIME` answers zero for a `GetKeyboardLayout` handle, this call fires one hotkey before
`imm_set_open_status` runs. The two branches differ only in the id they push:

```
0047b235  TEST EAX,EAX               ; FUN_0047b090: ImmIsIME said "not an IME" ...
0047b237  JNZ 0x0047b246             ; ... otherwise the hotkey step is skipped
0047b239  PUSH 0x70                  ; the first branch pushes the hotkey ID (0x70) first ...
0047b23b  CALL 0x004f59a0            ; ... then gets the window handle (no-argument getter) ...
0047b240  PUSH EAX                   ; ... and pushes that HWND last, on top
0047b241  CALL 0x006b00e4            ; ImmSimulateHotKey(hWnd, dwHotKeyID)
0047b246  PUSH EBX / PUSH ESI        ; imm_set_open_status (0x6b00f0) follows either way
```

The second reference (0x47b284) is the same shape with `PUSH 0x10` in place of `PUSH 0x70`.
Both calls hand two stack words — the hotkey ID pushed first and the window handle pushed
last — to the import, so the six bytes have to leave the registers and those words untouched.

## The oracle

`tools/emu/imm_simulate_hotkey_thunk.py` checks that the stock bytes of the jump are what the
item claims and that its operand is still the 0x6cc104 slot, that the slot resolves to
`ImmSimulateHotKey`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing into the caller's
data, which at these sites is the difference between the following
`imm_set_open_status` call running with its handle intact and not.

The `--mutation-check` run plants 15 defects in the model, each of them caught: the jump not taken,
the import reached twice, a word popped before it, EAX cleared first, the return word not being the
harness's (`thunk_not_taken`, `import_called_twice`, `a_word_popped_first`,
`eax_cleared_before_the_jump`, `return_word_not_magic`), the answer lost or replaced by the
caller's EAX, the registers dropped on the way out and EBP reset (`answer_lost`,
`answer_is_the_callers_eax`, `registers_dropped`, `ebp_reset`), a store under the entry ESP or over
the caller's words, the buffer filled in, the return word replaced and ESP left four bytes out
either way (`frame_written`, `words_above_zeroed`, `buffer_written`, `entry_word_replaced`,
`esp_off_by_four`, `esp_not_restored`). On 2026-12-22 that run caught 15 of 15 at the default count
of 300 and again at `--count 1`.

Re-check with:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b00e4 0x6b00ea /tmp/d.txt
```