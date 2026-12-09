# Message ID picked by index, resolved and copied wide `FUN_0043dd00`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x43dd00..0x43ddc7` with `objdump -d`, 2026-12-09. `XrefsTo 0x43dd00` found one
call site, `0x43dfb8` inside the unnamed FUN_0043ddd0 (measured 2026-12-09). The name below is the
one the tracing agent chose; `wide_copy` (`FUN_005267e0`) is already named in names.tsv and the
string getter `FUN_00524a30` is described by [controls.md](controls.md), which has no row for it in
names.tsv.

```sh
cd tools/emu
.venv/bin/python indexed_message_copy.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043dd00` | `indexed_message_copy` | two registers in, no stack argument: EAX an index and ESI the destination. An unsigned compare against 6 gates a read-only dword jump table at `0x43dda8`, so indices 0..6 pick one of seven message IDs while anything above them takes ID `0x1507`; the getter resolves that ID, its return value travels in EDX, ESI is restored into ECX and the function tail-jumps to `wide_copy`. XrefsTo: 1 site (measured 2026-12-09) | no counterpart found in the tree |

## The disassembly

```text
0043dd00 CMP EAX,6                    ; unsigned bound on the index
0043dd03 JA  0043dd95                 ; out of range -> the fallback arm with ID 0x1507
0043dd09 JMP [EAX*4 + 0x43dda8]       ; seven dwords of targets, then 0xcccccccc padding
0043dd10 MOV ECX,0xfab / CALL GETTER   ; index 0 -> ID 0x0fab; GETTER = FUN_00524a30
0043dd23 MOV ECX,0xfaa ...            ; index 1 -> 0x0faa
0043dd36 MOV ECX,0xfa9 ...            ; index 2 -> 0x0fa9
0043dd49 MOV ECX,0xfa8 ...            ; index 3 -> 0x0fa8
0043dd5c MOV ECX,0xfa7 ...            ; index 4 -> 0x0fa7
0043dd6f MOV ECX,0x2771 ...           ; index 5 -> 0x2771
0043dd82 MOV ECX,0x2772 ...           ; index 6 -> 0x2772
0043dd95 MOV ECX,0x1507 ...           ; fallback arm for any index above 6
        (each arm) MOV EDX,EAX / MOV ECX,ESI / JMP wide_copy   ; dst = ESI, src = the resolved text
```

The jump table sits inside `.text` at `0x43dda8`, eight bytes past the last instruction of the final
arm, and holds seven live entries followed by `0xcccccccc` padding — the padding is never reached
because the bound check runs first.

## What it does

A dispatch table over message IDs. Because the compare is unsigned and the index arrives in EAX, a
caller may pass any word: values 0 through 6 index the table, and every other value lands on the
single fallback ID `0x1507`. The getter `FUN_00524a30` receives the chosen ID in ECX — the same call
shape [controls.md](controls.md) documents for its own tail jumps — and returns a pointer that this
function forwards as the source of `wide_copy`, whose contract in names.tsv is "ECX dst, EDX src:
copies u16 units up to and including the 0".

The function itself reads and writes no global and keeps no state; both halves are register-only,
so its behaviour depends solely on the index and on what the getter returns for that ID. The caller
found at `0x43dfb8` illustrates the intended use: it reads an index byte at `record + 0x1ee` of
DAT_0077bbd8 (the frontend record [record_realm_gate.md](record-realm-gate.md) names) and hands a
stack local as the destination, so an out-of-range byte would still produce a well-defined string
rather than a wild pointer.

## Oracle

`tools/emu/indexed_message_copy.py` replaces the getter and `wide_copy` with stand-ins that record
their arguments and copy nothing, which keeps the observations on wiring: which ID reached the
getter, the destination offset handed to `wide_copy`, and the source pointer it received. The getter
returns a distinct fake pointer per ID, so both "forwarded the raw ID as the text" and "copied from
the destination instead of the resolved text" show up as a different source value.

Fixed cases cover each of the seven table arms plus 7, 8 and 255; random cases draw indices across
the whole byte so out-of-range values keep dominating their share. EIP is checked against the
harness return marker because the function ends in a tail jump instead of a RET. Five mutants are
planted — two neighbouring entries swapped, the fallback arm reading entry 0's ID, the raw ID
forwarded as the text, the source taken from the destination, and the table walked one entry too far
— and each is caught on its own fixed case at `--count 1` as well as on the default run.
