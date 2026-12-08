# Two-slot SBig destructor `FUN_0041d530`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x41d530..0x41d587` with `objdump -d`, 2026-12-08. `XrefsTo 0x41d530` found
five call sites (four in FUN_0041d590, one in FUN_0041d6d0, both unnamed; measured
2026-12-08) — the same two functions that call `sbig_pair_ctor`. The name below is the one
the tracing agent chose; `sbig_delete` (`FUN_00424e40`) is already named in names.tsv.

```sh
cd tools/emu
.venv/bin/python sbig_pair_dtor.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d530` | `sbig_pair_dtor` | thiscall over two adjacent dword slots: `sbig_delete` (`FUN_00424e40`) frees the pointer at slot + 4 first, then the one at slot + 0; neither slot is zeroed and the function does not clear them. XrefsTo: 5 sites in FUN_0041d590 / FUN_0041d6d0 (measured 2026-12-08) | no counterpart found in the tree |

## The disassembly

```text
0041d530 PUSH EBP                    ; frame + MSVC exception-frame prologue (handler 0x6c9f28)
0041d531 MOV EBP,ESP
0041d554 MOV ESI,ECX                 ; keep the slot pair
0041d556 MOV [EBP-0x10],ESI
0041d559 MOV EAX,[ESI+4]             ; the second member's pointer
0041d55c PUSH EAX                    ; stack arg
0041d55d MOV DWORD [EBP-4],0         ; frame local init, nothing reads it afterwards
0041d564 CALL 0x424e40               ; sbig_delete(second) — second member goes first
0041d569 MOV ECX,[ESI]               ; the head pointer
0041d56b PUSH ECX                    ; stack arg
0041d56c MOV DWORD [EBP-4],0xFFFFFFFF
0041d573 CALL 0x424e40               ; sbig_delete(head)
0041d578 ... fs:[0] restore, pops, RET — trailing EAX is whatever sbig_delete left behind
```

## What it does

The destructor half of the pair documented in [sbig-pair-ctor.md](sbig-pair-ctor.md): the
constructor allocated one SBig object per slot in the order V then V+4; this function frees
them in reverse order, second member first. `sbig_delete` skips NULL arguments internally (it
is named with that behavior), so slot pairs holding 0 are forwarded through untouched — the
oracle covers that case explicitly. Nothing zeroes the slots afterwards, and the two writes to
`[EBP-4]` between the calls belong to the MSVC exception-frame bookkeeping with no observable
effect; likewise the value left in EAX at the RET is incidental to the deletion contract.

The five call sites sit in the same unnamed functions as the constructor's three, so a pair
constructed on entry is destroyed on every exit path found there. The oracle hooks
`sbig_delete` with a stand-in that records each incoming pointer; the two slots start with
distinct fake handles (and one run uses NULL handles), and the planted bugs — deleting in
construction order, deleting only the head, deleting the second member twice — are all caught
on the default and count-1 runs.