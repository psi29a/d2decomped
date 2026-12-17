# FUN_005a61f0 — `path_ctx_clear`

A thiscall on a unit (ECX) with a plain `RET`. Measured 2026-12-14 over
`0x5a61f0..0x5a621b`: it zeroes the three fields of the unit's path context and
returns the context pointer. monster-ai.md:276 describes that context — the monster
data's `+0x2c`, holding the path type at `+0x18`, the pace percent at `+0x1c` and the
step count at `+0x20`, which `FUN_005a6260` writes and `FUN_005a63f0` takes back — and
monster-ai.md:275 lists this as the call `FUN_005deb60` makes for a move of mode 0xf
that meets state 0x3c.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5a61f0..0x5a61fa | `XOR EDX,EDX` / `CMP ECX,EDX` / `JZ 0x005a620f` / `CMP dword ptr [ECX],0x1` / `JNZ 0x005a620f` | a null unit, or a unit whose type word is not 1 (a monster, structs.tsv), takes the second path |
| 0x5a61fb..0x5a6201 | `MOV ECX,[ECX + 0x14]` / `CMP ECX,EDX` / `JZ 0x005a620f` | the unit's data pointer; null takes the second path |
| 0x5a6202..0x5a620e | `MOV EAX,[ECX + 0x2c]` / `MOV dword ptr [EAX + 0x18],EDX` / `MOV dword ptr [EAX + 0x1c],EDX` / `MOV byte ptr [EAX + 0x20],DL` / `RET` | the path type and the pace percent go to 0 as words, the step count as one byte, and EAX keeps the context pointer |
| 0x5a620f..0x5a621a | `XOR EAX,EAX` / the same three stores / `RET` | the second path stores through a null base: `EAX` is 0, so the writes land at `0x18`, `0x1c` and `0x20` |

Those three stores at `0x18` are an access violation in the shipped binary; the four
callers keep the unit a monster with data, so the path is not reached.

## The callers

| Caller | Call site |
|---|---|
| `FUN_005deb60` (the move helper of act1-end.md:347) | `0x5deb86`, after `FUN_00639df0(mon, 0x3c)` returns nonzero |
| `d2d_merc_hireable_think` (`FUN_005dede0`) | `0x5dee00` |
| `pet_teleport_check` (`FUN_005deeb0`, names.tsv) | `0x5deed0` |
| `FUN_005df680` | `0x5df78e` |

## The oracle

`tools/emu/path_ctx_clear.py` builds a unit, its data and the context, maps a page at
0 so the second path's writes are observable, and checks the returned pointer, the
three fields and that the other blocks stay put. The mutants `type_gate_dropped`,
`data_gate_dropped`, `ctx_offset_wrong`, `type_store_dropped`, `pct_store_dropped`,
`steps_word_store` and `returns_null` are caught at the default count and at
`--count 1`.

```sh
cd tools/emu
.venv/bin/python path_ctx_clear.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005a61f0` | `path_ctx_clear` | Thiscall (ECX a unit), plain `RET`: for a monster (type word 1) with a data pointer, the context at data `+0x2c` gets its `+0x18` and `+0x1c` words and its `+0x20` byte set to 0 and that pointer comes back in EAX; a null unit, another type or a null data pointer stores through a null base instead. Four call sites, the move helper `FUN_005deb60` and `pet_teleport_check` among them. No counterpart found in the tree |