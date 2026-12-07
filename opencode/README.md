# SEOMEAT for OpenCode

This repository is a full copy of the SEOMEAT «Убийца копирайтеров» 1.5.43
plugin tree plus the OpenCode integration layer.

## Requirements

- OpenCode 2.x (the guard plugin uses the V2 `setup(ctx)` hook API)
- Python 3.10+ available as `python3`
- macOS or Linux

## Install

Clone the repository to the OpenCode config directory and run the installer:

```sh
git clone https://github.com/xxldrago/seomeat-opencode-plugin.git \
  ~/.config/opencode/seomeat-killer-copywriters
bash ~/.config/opencode/seomeat-killer-copywriters/opencode/install.sh
```

Then reload OpenCode.

## What gets installed

- `skills/content-*` symlinks to the 14 SEOMEAT modules (hidden from automatic
  invocation via `metadata.opencode/autoinvoke: false`).
- The `seomeat` router skill — the only auto-advertised entry point. Invoke
  SEOMEAT explicitly: «запусти SEOMEAT», «SEOMEAT: …», `@seomeat`.
- The `seomeat-guards.js` plugin: a PreToolUse adapter that arms only when a
  Run Pack marker (`.seomeat-active-run.json`) exists in the working folder.
- `director/` and the runtime script links resolved through `$PLUGIN_ROOT`.

## Run

In a working folder, start the Director:

```sh
python3 -X utf8 ~/.config/opencode/seomeat-killer-copywriters/director/scripts/director_runtime.py --help
```

See `INSTALL-OPENCODE.md` for the detailed layout, update and uninstall steps.
