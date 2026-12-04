Parent: [`memory.md`](../memory.md) — a session whose folder is away, not deleted (its drive or cloud app not there now): how the cause is found, the card's flag, the refusal when it is opened; current behaviour.

# claude-plus-fa: folders that are away

What is true now; the trial behind it in [`trials.md`](../trials.md) (2026-12-04, folders that are away).

## Scope
Owns: the § "a folder that is away, not deleted" block in `agent-panel.pyw` (`GDRIVE_TOP`, `ONEDRIVE_VARS`, `AWAY_KEEP`, `cloud_app()`, `reg_value()`, `mapped_letters()`, `drive_mount()`, `away_cause()`, `away_of()`), the `away` field of `Panel.state()`, its use in `Panel.click()`, `Panel.open()`, `Panel.back()` and `ReplyApi.link()`; `aside`, `usable` and the flag in `flagsOf()` in `agent-panel.html`; `tools/test-away.py`, `tools/away-trial.py`. Not how a session's `cwd` is found or the set-aside section itself (`memory.md` § Field Agents: sessions), nor the menu (§ Field Agents: menu and clicks).

## What counts as away
- `away_cause(path)`, tried in order, each answer `{flag, why, say}` or `None` (= the folder itself is gone, *folder deleted*):
  1. The drive letter's root is not there: Google Drive when the first folder is one of Drive for desktop's own (`GDRIVE_TOP`: My Drive, Shared drives, Other computers, `.shortcut-targets-by-id`) or the letter is the administrator's `DefaultMountPoint` (`Software\Google\DriveFS`, HKCU then HKLM); else a network drive when Windows keeps the letter mapped (`HKCU\Network\<letter>`); else a drive.
  2. A `\\host\share` that does not answer: a network folder.
  3. The drive or share is there: the outermost cloud folder on the path, by OneDrive's variables (`OneDrive`, `OneDriveCommercial`, `OneDriveConsumer`) or by name (`cloud_app()`: My Drive / Shared drives, OneDrive / OneDrive - <org>, Dropbox / Dropbox (<team>), iCloudDrive / iCloud Drive). Missing: away; there: deleted. No cloud folder on the path: deleted.
- Measured on the maintainer's PC 2026-12-04: Google Drive for desktop's G: (FAT32, "Google Drive") holds only `My Drive` and exists only while GoogleDriveFS runs (the Google Drive pause quits it, so G: comes and goes); its settings hold no mount letter unless an administrator set one. OneDrive's folder (`%OneDrive%`) stays on C: with OneDrive closed, so a OneDrive folder is rarely away. No Dropbox or iCloud installed there.
- `away_of(s)` keeps each folder's answer `AWAY_KEEP` 15 s (the full scan's period), so a card follows its drive by the next scan; a WSL-distro session is never away.

## The card
- `state()` sends `away` (the answer, or `null`) beside `here`; the page keeps such a card in the main list (`aside`: hidden, or neither `here` nor `away`, or headless), ordered as usual, styled as usable (`usable()`: `.here`), the flag in place of *folder deleted*: *Google Drive not running*, *Google Drive folder missing* (a mirrored My Drive), *OneDrive folder missing*, *Dropbox folder missing*, *iCloud Drive folder missing*, *network drive Z: not connected*, *drive E: not connected*, *network folder not reachable*.
- Opening it starts nothing: a single click, Enter or Space (`click()`), a double click (`open()`, before any lock or launch) and *Back to Claude* (`back()`) answer `say`, red under the card: *Google Drive is not running, so G:\My Drive is not there. Start Google Drive, then open this again.*; *<App>'s folder, <path>, is not there. Start <App> and sign in, then open this again.*; *Drive E: is not connected. Connect it, then open this again.* (network drive alike); *\\host\share is not reachable. Connect to its network, then open this again.* An open session whose folder went away still comes forward on a click. The cloud app is never started by us.
- Rename, Hide / Unhide and Delete work as on any closed card (they touch only Claude Code's files).
- A link in the Reply window (its head's folder too) to a path that is away gets `why` as its note in place of *File not found* (*Google Drive is not running*).

## Limits
- Google Drive's top folders are known by their English names; a localised name (another account language) on an absent letter reads *drive G: not connected* unless an administrator set `DefaultMountPoint`.
- A cloud folder moved to a name of its own is known only for OneDrive (its variables); a renamed Dropbox or iCloud folder that is missing reads *folder deleted*.
- A `\\host\share` that does not answer can take seconds; `away_of()` asks it at most once per 15 s.
