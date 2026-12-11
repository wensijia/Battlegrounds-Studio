> [中文](0003-log-discovery-driver.md) · **English**

# ADR 0003 — Log discovery is driven by the running game process

- Status: accepted
- Date: 2026-12-10
- Deciders: implementation

## Context

The first discovery implementation used the Windows registry (`InstallLocation`),
known Steam libraries and Program Files paths. On the development machine
Hearthstone is installed through Battle.net at `F:\Battle.net\Hearthstone` and
the registry had no Blizzard key, so every candidate was `exists=False` and the
agent could not find `Power.log`.

Modern Hearthstone also writes one folder per launch
(`Logs\Hearthstone_YYYY_MM_DD_HH_MM_SS\Power.log`) instead of `Logs\Power.log`.

## Decision

1. Ask the running process for its executable path via `psutil` (`exe`), and add
   `<exe_dir>\Logs` with confidence 0.99 and `<exe_dir>\Hearthstone\Logs` with
   0.90. This works regardless of installer or drive.
2. Keep registry/Steam/Program Files and a shallow drive scan as lower-confidence
   fallbacks (0.55).
3. If a candidate directory does not contain `Power.log` directly, inspect its
   child folders and prefer the one whose `Power.log` has the newest mtime.
4. When the game process appears after being absent, invalidate the cached
   selection so a new timestamped folder is picked up.
5. A manual override always wins and is validated as an absolute existing
   directory.

## Consequences

- Battle.net installs on any drive are found without configuration.
- Discovery performs process enumeration and a shallow drive scan; both are
  cheap and bounded. It does not recursively walk disks.
- The selected folder is a child folder, which is what the "Use path" UI shows.
- If the game is not running and no manual path is set, discovery may legitimately
  return nothing; the agent reports `NOT_CONFIGURED` instead of guessing.
