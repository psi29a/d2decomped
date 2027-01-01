[![D2Decomped](assets/icon/hero.png)](https://psi29a.github.io/d2decomped/)

# D2Decomp

[![game.exe code progress](https://psi29a.github.io/d2decomped/progress.svg)](https://psi29a.github.io/d2decomped/gaps.html)
[![ported code an oracle runs](https://psi29a.github.io/d2decomped/checked.svg)](https://psi29a.github.io/d2decomped/gaps.html)

![D2Decomp widescreen gameplay](https://mindwerks.net/assets/images/2026/10/d2decomp-widescreen-rogue-encampment.png)

D2Decomp is a cross-platform, open-source reimplementation of the Diablo II:
Lord of Destruction game engine. It aims to reproduce the original game's
behavior, using version 1.14d as its reference. The project's website is
[psi29a.github.io/d2decomped](https://psi29a.github.io/d2decomped/). The long-term goal is a
drop-in replacement, with optional features beyond the original game.

## Why

I want to play Diablo II with my daughter, natively on Linux. No Wine, no
emulation layer: a game engine that runs on our machines, reads the game
data we own, and lets us adventure together.

## What to expect

D2Decomp is an unfinished project—not the original game or a complete
replacement. All five acts play through: character setup, the Rogue
Encampment, Lut Gholein, the Kurast Docks, the Pandemonium Fortress and
Harrogath, every area from the Blood Moor to the Worldstone Chamber, and all
twenty-seven quests up to Baal's death. A classic game ends at Diablo; in Lord
of Destruction, Tyrael's portal leads on to Act V. Nightmare and Hell populate
their levels as the original does. d2d can also join a game hosted by the
original game over TCP/IP, and plays with a gamepad as well as mouse and
keyboard.

| Area | Progress |
|---|---|
| Launcher and asset formats | ✅ |
| Act I | ✅ 39 levels, 6 quests |
| Act II | ✅ 35 levels, 6 quests |
| Act III | ✅ 28 levels, 6 quests |
| Act IV | ✅ 6 levels, 3 quests |
| Act V | ✅ 28 levels, 6 quests |
| Nightmare and Hell | ✅ |
| Single player, softcore and hardcore | ✅ |
| Gamepad (Xbox, PlayStation, Switch, Steam Deck) | ✅ remappable ([apps/d2d](apps/d2d/README.md)) |
| Joining a game hosted by the original | 🚧 Acts I–IV checked live, Act V not yet |
| Sound | ✅ every sound the original plays: 3,416 of the base install's 3,520 rows; the other 104 are traced as never played by stock 1.14d ([unit-sounds.md](docs/research/re/unit-sounds.md)) |
| Multiplayer with a d2d host | 🚧 LAN hosting for d2d clients; original clients cannot join ([LAN host](docs/design/lan-host.md)) |
| Dedicated server | Not started |

Maps, placement, drops and monster AI have been checked against the original,
but there are still gameplay and fidelity gaps, including skills. See the
[open gaps](docs/research/re/todo.md) and [roadmap](docs/PLAN.md).

The first badge is the [gap map](https://psi29a.github.io/d2decomped/gaps.html)'s
estimate of the share of game.exe 1.14d function bytes marked ported or
verified, based on address citations in the repository, plus the library
code, stubs, Win32 wrappers, plumbing d2d replaces (docs/research/re/replaced.tsv)
and Battle.net with its Warden (docs/research/re/out-of-scope.tsv) left out of scope on purpose (counted as done, shown as their own band); it
is not a measure of gameplay
completeness or a guarantee of correctness. It updates when the gap map is
published after a push to `main`.

The second badge is about the code d2d has ported: the share of its bytes whose
game.exe function a script in `tools/emu` really runs, going by the script's
code. It doesn't say that d2d agreed in every case.

## Bring your own game

You need your own Diablo II + Lord of Destruction game data. D2Decomp does not
bundle Blizzard's game files or assets; it reads data from your installation or
media. The project is not affiliated with or endorsed by Blizzard
Entertainment. [Legal notes](LEGAL.md) explain how EU law allows
reverse engineering for interoperability, and how the project stays within it.

## How it works

[Ghidra](https://github.com/NationalSecurityAgency/ghidra) and
[Unicorn](https://www.unicorn-engine.org/) are the tools that make the reverse
engineering possible. Ghidra helps us understand the original game's code;
Unicorn runs original game functions so their behavior can be checked against
this reimplementation.

## Beyond the original game

**Available now:** Linux support alongside Windows and macOS, plus an optional
headless mode and local control channel for scripted play and testing, and
opt-in crash reports from the launcher (off by default; see
[apps/README.md](apps/README.md)), and gamepad play.
The graphics card can draw the game (Vulkan, Direct3D 12 or Metal; the
launcher's Renderer box). The CPU stays the default and the fallback. The 3D
drivers' look (coloured light, hit flash, smooth floors, perspective) is
optional.
Small comforts, each switchable in the game's Options > D2D Options, the
launcher's Game options or with `--toggle`: magic items on the ground glow in
their rarity's colour, gold is picked up by walking over it, roofs turn see-through around your character, lights reach
the screen's edges at any resolution, the world's sounds pause with the
game menu, and Configure Controls can put Attack and the right-hand skill on
a mouse's extra buttons.

**Planned:** let original game clients join a d2d host, run a dedicated
server, and support high-DPI displays. These features are not implemented yet.

## Linux

Download `d2d-<version>-x86_64.AppImage` from the
[latest release](https://github.com/psi29a/d2decomped/releases/latest), make it
executable (`chmod +x d2d-*.AppImage`) and run it: it opens the launcher. It
needs glibc 2.35 or newer (Ubuntu 22.04 and Debian 12 have it), and no FUSE 2.
Its debug info is a separate download, `d2d-<version>-x86_64.AppImage-debug.zip`:
to debug with gdb, run the AppImage with `--appimage-extract` and unzip the file
into the `squashfs-root` folder it makes.

## RecompLauncher

The release packages carry a `recomplauncher.json`, so
[RecompLauncher](https://github.com/elripalda/RecompLauncher) (a separate
project) can set D2D up: pick your Diablo II folder, and Blizzard's 1.14d patch
installer if your copy isn't on 1.14d. Saves and settings are then in its own
`recompdata` folder, not the usual one: copy your `save` folder there to go on
with a character.

## Steam Deck

Steam Deck support is experimental: there is no Flathub listing yet. The
Deck's own controls work as a gamepad. In Desktop Mode:

1. Download `d2decomped-x86_64.flatpak` from the
   [latest release](https://github.com/psi29a/d2decomped/releases/latest).
2. Open it to install with Discover, or run
   `flatpak install --user ~/Downloads/d2decomped-x86_64.flatpak`.
3. Exit Steam (Steam → Exit), start D2Decomp from the app menu and press
   **Add to Steam**: it adds D2Decomp to Steam's library with its artwork,
   so it launches from Gaming Mode. Pressing it again updates the entry
   instead of adding a second one, including one you added by hand.

Updates: `flatpak install --user --reinstall --bundle d2decomped-x86_64.flatpak`;
the Steam entry stays as it is.

You must provide your own Diablo II + Lord of Destruction data; point the
launcher at it (a D2 install folder or the ISOs).

Text boxes (character name, TCP/IP address, chat) open Steam's on-screen
keyboard in Gaming Mode; if one doesn't, press STEAM + X.

## Build and run

You'll need a C++23 compiler, CMake 3.28+, Ninja, SDL3, OpenAL, zlib, libcurl
and Qt 6.5+ for the launcher. The build fetches CLI11; Sentry is fetched only
when crash-report support is enabled (`-DD2D_SENTRY=ON`). On Linux and macOS
it also builds a small Bink-only FFmpeg. StormLib comes from your system if
it has one, or from source if not.

Debian / Ubuntu (CI uses Ubuntu 26.04; you need a release with `libsdl3-dev`,
which means Ubuntu 25.04+ or Debian 13+):

```sh
sudo apt-get install cmake ninja-build build-essential pkg-config libcurl4-openssl-dev \
  libsdl3-dev libopenal-dev zlib1g-dev libbz2-dev libstorm-dev qt6-base-dev libgl1-mesa-dev
```

macOS (Homebrew):

```sh
brew install cmake ninja sdl3 openal-soft qtbase stormlib
```

Windows: see the `Windows` steps in `.github/workflows/ci.yml` for the
prebuilt SDL3, OpenAL Soft and FFmpeg, plus zlib and StormLib from vcpkg.
Windows on ARM64 takes the same steps with `arm64` binaries, and OpenAL Soft
from vcpkg. CI builds and tests it natively, not under x64 emulation; nobody
has played it on ARM64 hardware yet, so the package isn't supported yet.

Then build and run:

```sh
cmake -S . -B build -G Ninja
cmake --build build
build/apps/d2d/d2d --data /path/to/your/MPQ-folder
build/apps/d2d/d2d --join 192.168.1.10   # an original game's TCP/IP host, your LAN only
```

You can also join from the menus: Other Multiplayer → TCP/IP Game → Join
Game, type the host's address, then pick a character. d2d remembers the
address as `last_tcp_ip` in `d2d.cfg`. Joining an original host also needs
your own 1.14d `game.exe`, found beside the MPQs or in `bin/`, or specified
with `--game-exe` or `D2_GAME_EXE`.

For d2d-to-d2d LAN play, use the TCP/IP menu's Host Game and Join Game, or
start the host with `--host 6113` and the joiner with `--connect <host-ip>`.
This protocol is for d2d clients only.

Alt+Enter switches between a window
and borderless fullscreen; `fullscreen = 1` in `d2d.cfg` starts that way.

Widescreen is an opt-in quality-of-life improvement (`--widescreen`, or
`widescreen = 1` in `d2d.cfg`): the in-game view widens to the window's aspect
(up to 1400 pixels wide, 600 high), revealing more of the world horizontally
while preserving the familiar 800×600 HUD and panel layout in the centre.
Menus and cinematics stay 800×600. The launcher has a Widescreen checkbox for
this setting; Esc, Options, D2D Options, Window has it too, with the width
(`view_width =`) and the window's size (`scale =`). `--view-width N` and `--scale N`
set them for one run.

d2d looks for the game data in this order, and the first hit wins:
1. `--data` (or `$D2_MPQ_DIR`).
2. A `d2data.mpq` beside the binary or in the working directory.
3. `data =` in `d2d.cfg`.

If the first hit is wrong, d2d stops with an error and doesn't try the
next one. The launcher (`d2d-launcher`) finds an installed Diablo II and writes `data =`
(and `patch =` for a non-1.14d install, pointing at `LODPatch_114d.exe`)
into `d2d.cfg`. Without 1.14d's data d2d won't start, and the launcher won't
launch it. That file lives in `~/Library/Preferences/d2d` on macOS,
`~/.config/d2d` on Linux, and `Documents\My Games\d2d` on Windows.
Your install is read in place and never changed. Its Fullscreen,
Widescreen and Skip intro movies boxes set `fullscreen =`, `widescreen =` and
`video =`. Launch saves the
settings, starts d2d and closes the launcher.

## Collaborate

Come and talk on the [D2Decomp Discord](https://discord.gg/EJxctR2hqn): questions,
playtests, bug reports, and what to work on next. New here? Start with
[CONTRIBUTING.md](CONTRIBUTING.md): with any AI agent you can contribute
without being a programmer.

- **Report a bug** as a [GitHub issue](https://github.com/psi29a/d2decomped/issues):
  what you did, what you expected, the d2d version, and `d2d.log` (in the
  settings folder: [apps/d2d/README.md](apps/d2d/README.md)). A screenshot of the
  original game doing it differently helps most.
- **Send a change** as a pull request against `main`. CI builds Linux, macOS
  and Windows and runs the tests; CodeRabbit reviews it.
- **The original game is the reference.** A behavior change says where in 1.14d
  it comes from (a function address, a table) and is checked against the
  original where it can be. The notes live in
  [docs/research/re](docs/research/re), the roadmap in [docs/PLAN.md](docs/PLAN.md).
- **No game files.** Never commit data from the MPQs, the installer, or
  `game.exe`; d2d reads them from your own install.

## License

D2Decomp is licensed under the GNU General Public License, version 3 or later
(GPL-3.0-or-later); the full text is in [LICENSE](LICENSE).

## Acknowledgments

Thanks to [SophieLovesMorrowind](https://github.com/Sophialovesmorrowind) for
finding the Act III quest-state bounds crash and preparing the initial fix.

Thanks to [CascaMori](https://github.com/CascaMori) for extensive playtesting and
reports leading to major fixes.
