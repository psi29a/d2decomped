# ghidra: decompiling game.exe

Turns game.exe (1.14d) back into readable C, so d2d can be written to
do exactly what it does.

## Run it

Decompile one function to a file:

```sh
H=$(command -v ghidra-analyzeHeadless || echo "$(brew --prefix ghidra)/libexec/support/analyzeHeadless")
$H tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
   -scriptPath tools/ghidra/scripts -postScript DecompileRange.java 00584870 00584a00 /tmp/f.c
cat /tmp/f.c
```

First time ever? Do "One-time" and "Import" below first (~1 minute).

Reading many functions? `tools/ghidra/decompile.sh` (a minute) decompiles
all of game.exe into `tools/ghidra/project/game_all.c` with d2d's names
on the functions it ports and a `/* d2d ported: file:line */` note on
each one d2d cites; then `tools/ghidra/fn.py 00584870 FUN_0057af80` prints
them. Rerun it after porting: the names come from the code, and from
`docs/research/re/names.tsv` for functions traced but not ported.
`tools/ghidra/fn.py --tail=80 00633730` shows only a function's last
80 lines, useful when a table field schema fills most of its decompilation.
Set `D2_GHIDRA_DECOMP_C=/path/to/game_all.c` when working in a separate
worktree whose local `project/` directory has no imported program.
`tools/ghidra/calls.py 00499450 --to 00502ef0` walks the calls from a
function in the C's text order (a nested `f(g())` lists f first) and lists
each call to the target it reaches, with a shortest path to it (which
SetFont is current at a draw, which event a think schedules); without
`--to` it prints the call tree.
`tools/ghidra/win32.py > docs/research/re/win32.tsv` lists the Win32
wrappers (a platform API call, and nothing below but library code or other
wrappers) that `tools/gaps.py` keeps out of its totals; rerun it after a new
decompile.
`tools/ghidra/orphans.py /path/to/game.exe 0041d880 ...` (or `-` and
stubs.md rows on stdin) byte-scans game.exe for any call, jump or pointer
to each function, the check behind a stubs.md orphan. It needs no Ghidra.

## Why it exists

- game.exe is the ground truth. Every rule in d2d cites the game.exe
  function it came from (`FUN_00584870` and so on).
- Headless scripts make it scriptable: one command, one answer, no GUI.

## The scripts (tools/ghidra/scripts)

| Script | Args | Gives you |
|---|---|---|
| `DecompileRange.java` | `<start> <end> <out.c>` | C for every function in a range |
| `DecompileAt.java` | addresses | C for functions at entry points (creates them if Ghidra missed them) |
| `Disasm.java` | `<start> <end>` | raw instructions (shows register args the decompiler hides) |
| `Xrefs.java` / `XrefsTo.java` | address | who uses this address |
| `CallArgs.java` | targets, range | the arguments at every call to a function |
| `FieldUses.java` | base, field | every use of a struct field |
| `FindPattern.java` | hex bytes | where a byte pattern sits |
| `DumpBytes.java` | range, file | raw bytes as hex |
| `ApplySymbols.java` | `symbols.tsv` | d2d's names and citations on the functions (`decompile.sh` runs it) |
| `DecompileAll.java` | `<out.c>` | C for every function, with those notes |
| `ExportCalls.java` | out dir | `game-calls.tsv` (every caller → callee) and `game-srcfiles.tsv` (the source file each function's asserts name), for `tools/gaps.py` |

Each run takes ~2.5 s; batch several `-postScript` calls in one run.

## When it breaks

| You see | Fix |
|---|---|
| Empty output for an address | Code reached only through a table isn't a function yet: use `DecompileAt.java` or `Disasm.java` |
| `analyzeHeadless` not found | `brew install ghidra`; the `H=` line above finds it under `brew --prefix ghidra` |
| Project missing | Run `tools/ghidra/import.sh` once |

## Reference

### One-time

```
brew install ghidra    # 12.x, ships analyzeHeadless + JDK
```

Run the launcher first so `game.exe` (v1.14d, ~3.5 MB monolith) lands in
`<dataPath>/bin/`. Everything below reads from that.

### Import + auto-analyze

```
tools/ghidra/import.sh
```

Creates `tools/ghidra/project/` (gitignored), imports `game.exe`, runs
default analysis, then runs `ExportOverview.java` and `ExportCalls.java`,
which drop:

- `docs/research/re/game-overview.md`
- `docs/research/re/game-{functions,strings,imports,exports,calls,srcfiles}.tsv`

Rerun any time — `-overwrite` replaces the imported program. TSVs are
grep-friendly and check into git, except `game-strings.tsv`: those are
game.exe's own bytes (LEGAL.md), so it stays local. The Ghidra project
itself never goes in.

### Interactive session

```
ghidraRun
```

Open project: `tools/ghidra/project/D2Decomp.gpr`. Do RE work there.
Findings → `docs/research/re/<subsystem>.md`.

### Data Type archives

Structs/enums we recover live under `gdt/` as `.gdt` files (Ghidra
Data Type archives). Attach in Ghidra: *File → Open File System… →
.gdt* then drag types onto listing.

### Tables copied from game.exe

A constant table copied from game.exe into the code gets an entry in
`tests/test_exe_tables.cpp` (`kTables`: name, address, check). The test
compares it element-wise with the real game.exe 1.14.3.71
(`D2_GAME_EXE`, else `$D2_MPQ_DIR/bin/game.exe`, else
`~/Workspace/private/diablo2/bin/game.exe`; it skips without one). A
table local to a function moves to namespace scope in its header so the
test can see it.

### What NOT to commit

- The Ghidra project directory (`project/`).
- Any Blizzard-owned bytes (the imported program lives inside the
  project — that's why the whole dir is gitignored), including
  `game-strings.tsv`.
