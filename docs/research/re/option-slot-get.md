# Selector slot getter `FUN_0041bf00`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x41bf00..0x41bf9e` with `objdump -d` and cross-checked against the Ghidra
decompilation, 2026-12-08. `XrefsTo 0x41bf00` found no caller and a byte scan of the image
found no stored pointer to it (measured 2026-12-08), so the exe has no static path into it;
the name below is the one the tracing agent chose. No getter for these option slots was
found in the tree.

```sh
cd tools/emu
.venv/bin/python option_slot_get.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041bf00` | `option_slot_get` | Three stack dwords, cleaned with `ret 0xc`: selector at `[EBP+8]`, out pointer at `[EBP+0xc]`, state pointer at `[EBP+0x10]`. Selector 1..5 copy the globals `0x77909c`, `0x7790a0`, `0x779098`, `0x7790a4`, `0x7790ac` into `*out` when `*state >= 4` (unsigned compare), then set `*state = 4`. A NULL out or state pointer reports error `0x57` through `FUN_0041c340` and returns 0; the entry report `0x57` also runs on live paths before the switch, and the tail clears the error (report `0`) returning 1. Any other selector jumps past the stores to the clearing report — no memory writes at all. XrefsTo: 0 (measured 2026-12-08) | no counterpart found in the tree |

## The disassembly

```text
41bf00 PUSH EBP                    41bf41 CMPL $4,(ESI)         ; sel=1 gate: *state < 4?
41bf01 MOV EBP,ESP                 41bf44 JB   epilogue0        41bf6b CMPL $4,(ESI)      ; sel=4
41bf03 PUSH ESI                    41bf46 MOV EDX,[77909c]      41bf6e JB   epilogue0
41bf04 MOV ESI,[EBP+0x10]          41bf4c MOV [EDI],EDX         41bf70 MOV EDX,[7790a4]
41bf07 PUSH EDI                    41bf4e JMP tail_state        41bf76 MOV [EDI],EDX
41bf08 MOV EDI,[EBP+0xc]           41bf50 CMPL $4,(ESI)         41bf78 JMP tail_state
41bf0b MOV EAX,EDI                 41bf53 JB   epilogue0        41bf7a CMPL $4,(ESI)
41bf0d NEG EAX                     41bf55 MOV EAX,[7790a0]      41bf7d JB   epilogue0
41bf0f SBB EAX,EAX                 41bf58 JMP store_eax         41bf7f MOV EAX,[7790ac]
41bf11 MOV ECX,ESI                 41bf61 ... (sel=3 pattern)   41bf84 MOV [EDI],EAX
41bf13 NEG ECX                     41bf5c CMPL $4,(ESI)         41bf86 MOVL $4,(ESI)      ; tail_state
41bf15 SBB ECX,ECX                 41bf5f JB   epilogue0        41bf8c PUSH $0            ; clearing report
41bf17 AND EAX,ECX                 41bf67 MOV [EDI],ECX         41bf8e CALL FUN_0041c340
41bf19 PUSH $0x57                  ...                         41bf93 POP EDI
41bf1b JNE entry_report            epilogue0: POP EDI / XOR     41bf94 MOV EAX,1
41bf2a ENTRY_REPORT:               EAX/EAX / POP ESI / RET $C   41bf9e (unreached pad)
41bf2d CALL FUN_0041c340           (reports 0x57 again)         41bfa0 <jump table>
41bf32 ADD EAX,-1                                           ; selector - 1
41bf35 CMP EAX,4 / JA clearing_report                       ; selector > 5 goes to the tail
41bf3a JMP *table[selector-1]      ; five case bodies above
```

## What it does

A leaf accessor over a small table of globals registered at startup. The three incoming
dwords are checked together first: `NEG`/`SBB` builds a -1/0 mask per pointer and `AND`
collapses them, so either NULL sends the function to `FUN_0041c340(0x57)` (Storm's
last-error setter used across SFILE.CPP) and returns 0. On the live path the same error code
is reported once more right before the switch — the `PUSH $0x57` runs on both branches, so
the jump at `0x41bf1b` keeps the frame balanced and the callee consumes the code with its
own `RET 4`.

The switch keys on selector-1: five bodies (one below) each gate on `*state >= 4` with an
unsigned compare, store their global into `*out`, then fall through to `*state = 4`. The
default arm (`0x41bf35 JA`) jumps past that store straight to the clearing report, so a
selector outside 1..5 returns 1 without touching either pointer — including leaving `*state`
untouched when it held something else. Where the values come from: `d2d_storm_options_setup`
(`0x406870`) calls the setter twin `FUN_0041bfc0` three times with selectors 2, 1 and 3 and
local dwords `0x8000`, `1`, `1`, which land in `0x7790a0`, `0x77909c`, `0x779098`. The
setter requires the same third argument equal to 4 and, for selector 2, a power-of-two value
(`(v-1) ^ v == 2*v-1`), hints the slots hold size/flag data; their domain meaning is not
established beyond that, so this doc names the function after its observable contract.

The oracle exercises the real function through `emu.Emu`: per-case slot sentinels written
into the globals, NULL-pointer combinations (never dereferenced on those paths), aliased out/
state pointers (the store-then-write order inside the bodies is observable there) and random
selectors across the whole dword range. Error codes are recorded through a hook on
`FUN_0041c340` rather than letting the reporter run, so the comparison covers the code
sequence as part of the contract.

Three planted model bugs are caught on default runs: a signed `*state` comparison (misses
`0xFFFFFFFC`), swapping the selector-2 and selector-3 slot addresses, and storing `*state = 4`
on the default path where the real code skips it.

The setter twin `FUN_0041bfc0` (`option_slot_set`, names.tsv) has its own oracle:
`tools/emu/option_slot_set.py --mutation-check`. It pins the `0x57` report both entry
branches make, the size-equals-4 gate, the selector-2 power-of-two rule and the default-arm
clearing report; five planted model bugs are caught on default runs. d2d_storm_options_setup
calls it with selectors 2, 1 and 3 (values `0x8000`, `1`, `1`), matching the note above.