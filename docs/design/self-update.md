# The launcher's own update

The launcher's **Check for updates** button replaces D2D's files with the
latest release's in place, so a player doesn't download and unpack each
release by hand.

## What it does, in order

1. **Only on a click.** Nothing is asked at start. A click asks
   `D2LAUNCHER_UPDATE_URL` (apps/launcher/CMakeLists.txt, GitHub's
   `releases/latest`) for the release. The same tag as this build: "you
   have the latest".
2. **Where it runs from.** It installs only from its own package, in a
   folder it can write:
   - Windows: the zip, `d2d.exe` and `LICENSE` beside the launcher;
   - Linux: the tar.gz, `d2d`, `LICENSE` and `lib/` beside it, and neither
     an AppImage (`$APPIMAGE`) nor the Flatpak (`/.flatpak-info`);
   - macOS: `D2D.app`, the folder holding it written to (a translocated
     or read-only app isn't).

   Anything else (an AppImage, the Flatpak, a distro's package, a build
   tree, Android) is offered the release page.
3. **The package.** The asset named as CPack names this build's,
   `d2d-<version>-<CMAKE_SYSTEM_NAME>-<CMAKE_SYSTEM_PROCESSOR>.<zip | tar.gz
   | dmg>`, over https (`selfupdate::pick_asset`).
4. **Checked.** It must have GitHub's asset `digest` (`sha256:...`, in
   the same API answer); the download's SHA-256 must match it, or nothing
   is changed. This catches a broken or truncated download. It doesn't
   protect against a compromised release, which would need a signed
   manifest and a release key.
5. **Unpacked** into `<folder>/.d2d-update/unpacked` by the system's own
   tool, so the launcher ships no archive code: Windows' `tar.exe` (bsdtar,
   which reads zip), the Linux `tar`, or on macOS `hdiutil attach` and
   `ditto` of `D2D.app` out of the mounted image.
6. **Swapped** (`selfupdate::swap_in`): each top-level entry of the
   package (its one `d2d-<...>/` folder's contents, or `D2D.app`) moves
   into the folder, the entry it replaces first moved to
   `.d2d-update/old`. Both are renames on one volume; a running program
   can be renamed, even on Windows. A failure puts every moved entry back.
   Files the package doesn't have (the user's own) aren't touched.
7. **Restarted**: the new launcher starts (macOS: `open -n D2D.app`) and
   this one quits. The next start removes `.d2d-update`.

Saves and settings live in the user folder (components/userdir), never in
D2D's own, so an update doesn't reach them.

## Not done

- A signed manifest (minisign) over the release's checksums.
- AppImage's own update (zsync update info), Flatpak's `flatpak update`,
  Android's APK install.
- A file an old package had and a new one dropped stays behind in the
  folder.
