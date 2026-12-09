# FUN_0058fb50 — `quest_record_bit0_gate`

A small predicate callback stored at record +0xec by the constructor FUN_0058fb80,
whose field layout mirrors FUN_0058fa20's (+0xcc handler, +0xdc data table, +0xe8
a byte clear twin of T252, +0xec this gate; `XrefsTo 0x58fb50` shows the single
store `0058fbd1 -> 0058fb50 [DATA]`).

## The disassembly (0x58fb50..0x58fb76)

| Address   | Instruction                        | Role                                            |
|-----------|------------------------------------|--------------------------------------------------|
| 0x58fb53  | `cmp edx,0x9b; jnz out`            | the id must be 0x9b                              |
| 0x58fb5b  | `mov eax,[ebp+0xc]`                | second stack argument: a flags word pointer      |
| 0x58fb63  | `call FUN_0065c310` (word, 0, 0)   | quest-0 bit-0 test                               |
| 0x58fb6a  | `jnz out`                          | only an answer of exactly 0 passes               |

ECX is unused; the first and third stack slots are ignored; `ret 0xc` pops three.
False returns jump to a shared `xor al,al` tail at 0x58fb72.

## The oracle

`tools/emu/quest_record_bit0_gate.py` hooks FUN_0065c310 with a synthetic result
and checks the gate output plus the argument tuple (word pointer, 0, 0), including
that no bit-test call happens for ids other than 0x9b. Mutants `bit_result_ignored`,
`id_gate_ignored` and `inverted_result` are each caught at the default count and at
`--count 1`.