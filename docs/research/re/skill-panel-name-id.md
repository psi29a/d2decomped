# FUN_004e6e30 — `skill_panel_name_id`

char-panel.md's skill panel write-up names it on the **Name** line: "SkillDesc
`str alt` (FUN_004e6e30: +0xe; 0x1506 \"an evil force\" if missing), upper-cased
through the table at 0x730578 (FUN_00452180), font6, colour 0, with no gate in front of it."
The caller is `FUN_004ed570` (0x4ed606, game-calls.tsv); the resolution it
performs is the one skills.md documents for the picker rows — index inside
`[0, [0x744304]+0xba0)`, Skills row `+0xb98 + id*0x23c`, its SkillDesc short
`+0x194` inside `[0, +0xb94)` with the row at `+0xb8c + idx*0x120`.

## The disassembly (0x4e6e30..0x4e6e7c, EAX the index, plain RET)

| Address   | Instruction                              | Reading                                                |
|-----------|------------------------------------------|--------------------------------------------------------|
| 0x4e6e32  | `JL` / `CMP [ECX+0xba0]`, `JGE`          | a negative index or one at/above the Skills count fails |
| 0x4e6e42  | `IMUL EAX,EAX,0x23c` / `ADD [ECX+0xb98]` | the Skills row; a null row fails                        |
| 0x4e6e52  | `MOVSX EAX,word [EAX+0x194]`, `JL`       | the SkillDesc short, sign gate                         |
| 0x4e6e5d  | `CMP EAX,[ECX+0xb94]`, `JGE`             | the SkillDesc count gate                               |
| 0x4e6e65  | `LEA ×9` / `SHL 5` / `ADD [ECX+0xb8c]`   | the SkillDesc row (×0x120); a null one fails           |
| 0x4e6e73  | `MOV AX,0x1506`                          | any failed step answers the default string id        |
| 0x4e6e78  | `MOV AX,[EAX+0xe]`                       | "str alt", returned in AX                              |

Two details worth keeping: the sign gate runs between the two range gates, so a
SkillDesc short with its top bit set fails even when its unsigned reading would
fit below the count; and the null checks look at computed pointers, so a null
Skills base plus index 0 answers the default before anything is read.

## The oracle

`tools/emu/skill_panel_name_id.py` scripts the four table slots and both row
arrays in memory with each SkillDesc entry's +0xe word distinct then models each
gate and pointer step. Fixed cases cover a valid middle index, a negative index,
an index at the Skills count, a negative SkillDesc short under a large SkillDesc
count, a SkillDesc at its own count, a null Skills base and a null SkillDesc base at index 0; random cases vary the
counts, indices (including −1) and short values around both sign boundaries.
Seven planted defects — clamping a negative index, each count gate letting one
row past it, walking a null row, reading the short unsigned, the wrong row stride
and reading +0x10 instead of +0xe — each diverge on a fixed case at both
`--count 60` and `--count 1`. Checks game.exe only.