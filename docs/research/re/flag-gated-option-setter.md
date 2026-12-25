# The flag-gated option setter, `FUN_0044d760`

One-line summary: a zero byte at context +8 returns doing nothing; any other byte tail-calls the small global setter.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x44d760 0x44d76c`, `XrefsTo 0x44d760` (one computed call plus three data references)
and a local disassembly of the jump target at 0x4776e0. The oracle is
`tools/emu/flag_gated_option_setter.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python flag_gated_option_setter.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_0044d760` | `flag_gated_option_setter` | Twelve bytes: `cmp byte ptr [ecx+8],0`, `jz +5`, `jmp 0x004776e0`, `ret`. A zero flag returns with each of its registers as it arrived; any other value tail-calls the setter, which ends `DAT_00712ccc` and `DAT_007bb38c` at 1 and answers with 1 in EAX | no counterpart: d2d has no option gating layer yet (not ported) |

## Disassembly

```
0044d760  cmp byte ptr [ecx+8],0     ; the context's flag byte gates ...
0044d764  jz  0x0044d76b             ; ... a zero flag straight to this ret ...
0044d766  jmp 0x004776e0             ; ... any other byte tail-calls the setter
0044d76b  ret
```

The target is self-contained — no imports, no stack traffic:

```
004776e0  mov eax,1
004776e5  mov [0x00712ccc],eax       ; DAT_00712ccc holds 3 at load; it becomes 1
004776ea  mov [0x007bb38c],eax       ; DAT_007bb38c holds 0 at load; it becomes 1
004776ef  ret
```

## The call sites

`XrefsTo 0x44d760` reports one computed call, from the loop inside run_option_setters
(FUN_0044d9f0, run-option-setters.md), and three data references: the slots at 0x70f488,
0x70f48c and 0x70f490 of the 52-entry option table each hold 0x0044d760. The loop calls each
non-null entry with ECX unchanged, so this gate sees the same options context as its neighbours
and decides per byte whether the option it serves applies:

```
0044da0c  (computed call from the table walk inside FUN_0044d9f0)
```

## The oracle

`tools/emu/flag_gated_option_setter.py` checks that the stock bytes of the thunk are what the
item claims and that its jmp names 0x4776e0, then reuses one emulator across cases: each case
restores both globals to their load-time values (3 and 0), hands a no-zero-byte context block
whose +8 byte is zero or not in ECX, and puts one preset value in each register. Because the
target runs natively, the observable set is the final EAX, the registers handed back, both global
words and the final ESP: the zero arm returns untouched, the setter arm ends with 1/1/1.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x44d760 0x44d76c /tmp/d.txt
```