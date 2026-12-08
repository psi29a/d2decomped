# Two-slot SBig constructor `FUN_0041d4d0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x41d4d0..0x41d520` with `objdump -d`, 2026-12-08. `XrefsTo 0x41d4d0` found
three call sites in two unnamed functions (FUN_0041d590 twice, FUN_0041d6d0 once; measured
2026-12-08). The name below is the one the tracing agent chose; SBigNew (`FUN_00423950`) is
already named in names.tsv.

```sh
cd tools/emu
.venv/bin/python sbig_pair_ctor.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d4d0` | `sbig_pair_ctor` | thiscall over two adjacent dword slots: with the slot pair in ECX it calls `SBigNew` (`FUN_00423950`) with the pointer itself and then with pointer + 4, each writing a freshly allocated object pointer into its own slot; returns the original pointer in EAX. XrefsTo: 3 sites in FUN_0041d590 / FUN_0041d6d0 (measured 2026-12-08) | no counterpart found in the tree |

## The disassembly

```text
0041d4d0 PUSH EBP                    ; standard frame + MSVC exception-frame prologue
0041d4d1 MOV EBP,ESP                 ; (handler 0x6c9ef8, cookie from 0x749de0, TEB push)
0041d4f3 ... prologue bookkeeping ... ; the two pushed constants and the fs:[0] store are EH noise
0041d4f4 MOV ESI,ECX                 ; keep the slot pair
0041d4f6 MOV [EBP-0x10],ESI
0041d4f9 PUSH ESI                    ; stack arg = V
0041d4fa CALL 0x423950               ; SBigNew: allocates 0x168 bytes, *V = object pointer
0041d4ff LEA EAX,[ESI+4]             ; the second slot
0041d502 PUSH EAX                    ; stack arg = V+4
0041d503 MOV DWORD [EBP-4],0         ; frame local init, nothing reads it afterwards
0041d50a CALL 0x423950               ; SBigNew: *(V+4) = second object pointer
0041d50f MOV EAX,ESI                 ; return the slot pair unchanged
0041d514 ... fs:[0] restore, pops, RET
```

## What it does

A small constructor for a two-member structure whose members are SBig handles: the incoming
pointer V names two consecutive dword slots, and the function allocates one big-number object
for each of them in left-to-right order. SBigNew (documented in source-sbig-api.md) reserves
0x168 bytes through the internal allocator and stores the object pointer at the address it is
handed, so after one run `*V` and `*(V+4)` hold the two handles; the constructor itself returns
V. The return value of each SBigNew call is discarded — only the writes into the slots matter.

The three call sites pass stack locals (`lea -0x18(%ebp),%ecx` / `lea -0x20(%ebp),%ecx`) and
later hand the same local as ECX to FUN_00426070 and FUN_004260a0, so the pair lives exactly
as long as the caller's frame; nothing here installs it into a longer-lived structure. The
`MOV DWORD [EBP-4],0` between the two calls and the TEB/cookie pushes belong to the MSVC
exception-frame prologue and have no observable effect on the contract.

The oracle hooks SBigNew with a stand-in that records each incoming address and writes a
per-call marker into `*arg`, then checks the recorded sequence, the markers in both slots (the
slots start pre-dirtied in some runs to prove they are overwritten), and the EAX pass-through.
Planted model bugs — swapping the two construct calls, constructing slot V twice, constructing
only the first slot — are all caught on the default and count-1 runs.