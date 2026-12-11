# Offline backup and restoration

GAIA Explorer can be saved as a self-contained, verified snapshot and restored
into a separate directory. Two tools do the work: `tools/backup_snapshot.py`
and `tools/restore_snapshot.py`. Both are generic — they take every path from
an argument and contain no machine-specific value.

The backup itself is **private**. It holds the Gaia catalogue (CC BY-NC 3.0
IGO), the caches, and the internal documentation; it must never be committed,
published or uploaded.

## What a snapshot contains

A snapshot has two roots, `project/` and `data/`, plus three files of its own
at the top level (`MANIFEST_SHA256.csv`, `RESTORE_NOTICE.txt`,
`VERIFICATION_REPORT.txt`).

| Included | Why |
|---|---|
| Source code, tests, tools, configuration | Everything needed to rebuild and run |
| Public documentation (`README.md`, `docs/*.md`) | Part of the codebase |
| Internal documentation (`docs/internal/`) | Carries the operating and restore procedures |
| Private Windows scripts (`scripts/*.ps1`) | Not in Git; needed to run the supervised instance |
| Scheduled-task export | Not in Git; needed to rebuild the task |
| `.git/` (objects, refs, index, logs) | Full history; a clone is not required to restore |
| Locked dependencies (`requirements*.txt`, `web/package*.json`) | Reproducible rebuild |
| `data/raw/*.parquet` | The catalogue; a byte-identical re-acquisition is not guaranteed |
| `data/cache/gaia_dr3/` | HEALPix cache; expensive and not exactly reproducible |
| `data/cache/simbad/` | Resolved names and designations |
| `data/audits/` | Integrity reports |

| Excluded | Why |
|---|---|
| `.venv/`, `venv/` | Rebuilt from `requirements-lock.txt` |
| `web/node_modules/` | Rebuilt with `npm ci` |
| `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/` | Derived from the source |
| `.idea/`, `.freebuff/` | Editor and agent state |
| `data/logs/`, `*.log`, `*.log.N` | Runtime noise, no restore value |
| `*.tmp`, `*.bak`, `Thumbs.db`, `.DS_Store` | Temporary files |

The exclusion list is fixed in `tools/backup_snapshot.py`; nothing is excluded
because of its name pattern inside `data/cache/` or `data/raw/`.

## Creating a snapshot

`--dest` must be the root of an **authorised volume**: a directory containing a
file named `GAIA_BACKUP_VOLUME`. Create that file once, by hand, on the volume
you intend to use; the tool refuses any destination without it, and any
destination inside the project or the data directory.

```powershell
# one-off, on the backup volume
New-Item -ItemType File -Path E:\GAIA_BACKUP_VOLUME

# dry run: inventory, estimated size, free space — writes nothing
python -m tools.backup_snapshot --dest E:\ --dry-run

# real snapshot
python -m tools.backup_snapshot --dest E:\
```

Options: `--project` (default: the repository containing the tool),
`--data-dir` (default: `GAIA_DATA_DIR` or the platform default), and
`--without-catalogues`. Exit codes: `0` complete, `1` copy or verification
failed, `2` invalid destination, invalid input, name collision or insufficient
space.

`--without-catalogues` omits every `raw` directory under the data root, which
is where the DR3 and DR4 catalogues live. The omission is written in
`RESTORE_NOTICE.txt` and in the plan, so a compact copy can never be mistaken
for a complete one.

`--critical-only` is the copy for `G:`. It omits, by data sub-path:

| Omitted | Why | Size on 9 December 2026 |
| --- | --- | ---: |
| `data/raw`, `data/DR4/raw` | The catalogues, re-acquirable | 295 MB |
| `data/cache`, `data/DR4/cache` | Rebuilt by a re-acquisition | 368 MB |
| `data/validations` | Derived work files of the DR4-02 validation | 184 MB |
| `data/derived`, `data/processed`, `data/DR4/processed` | Empty or reproducible | 0 |

It keeps the code, the tests, the documentation, the configuration, the Git
history, the scripts, and `data/manifests`, `data/audits`, `data/stats`,
`data/benchmarks` and `data/observability`: 27 343 603 bytes, 1 144 project
files and 22 data files. Every omission is listed in the plan and in
`RESTORE_NOTICE.txt`.

A file is never dropped to reach a size target. The test is "can the project be
rebuilt from this copy plus a re-acquisition", not "is this copy small enough".
A critical copy is not restorable on its own: it needs the catalogues, which
come from the local volume or from a new acquisition.

What the tool does, in order:

1. validates the destination and the volume marker;
2. inventories both roots without following links, and estimates the size;
3. checks free space against the estimate plus a 64 MiB margin;
4. refuses a name collision (`GAIA_Explorer_<stamp>` already present);
5. copies into `.<name>.partial`, hashing each file while writing it, then
   re-hashing the copy and comparing;
6. re-reads the size and modification time of every source to detect a file
   changed during the copy;
7. writes `RESTORE_NOTICE.txt`, then the manifest, then verifies the whole
   partial directory against that manifest;
8. writes `VERIFICATION_REPORT.txt` and renames `.partial` to the final name.

A failure at any step leaves the `.partial` directory in place and prints its
path: an incomplete backup is always visible and is never renamed. Nothing is
ever deleted, and no earlier snapshot is overwritten.

Symbolic links and directory junctions are skipped (and counted in the report).
Ordinary files of a synchronised folder are copied, including reparse-tagged
ones: reading a file whose content has not been downloaded yet triggers that
download.

## Manifest format

`MANIFEST_SHA256.csv`, UTF-8 with BOM, one row per file:

```
"Path","Size","SHA256"
"project\src\api\server.py","12345","A1B2…"
```

Paths are relative to the snapshot root, with `\` separators and uppercase
hexadecimal digests. This is the convention of the earlier manual backups, so
an old manifest can still be read and verified.

### Hidden names and relative paths (11 December 2026)

An older reader normalised a manifest path with `lstrip("./")`. That removes
**every** leading `.` and `/`, not the two-character `./` prefix: `.gitignore`
became `gitignore`, `.github/workflows/ci.yml` became
`github/workflows/ci.yml` and `.env.example` became `env.example`. Three
historical manifests lost the dot that way — `2026-11-28_182116`,
`2026-11-28_192154` and `2026-11-29_121810`, which write the dot in a
`Fichier` / `RelativePath` column next to a category. The four newer
`Path/Size/SHA256` manifests were never affected, because their path starts
with the category and not with a dot.

The reader now removes the `./` prefix as a whole (`_normalise_relative`),
then joins the category, then validates the result. The writer validates every
path before writing it, so a generated manifest can never hold a path that the
reader would refuse.

| Input | Result |
| --- | --- |
| `.gitignore` | `.gitignore`, unchanged |
| `./.github/workflows/ci.yml` | `.github/workflows/ci.yml` |
| `project\.gitignore` | `project/.gitignore` |
| `project\..\evil.txt` | rejected: `..` component |
| `/etc/passwd`, `C:\Windows\x` | rejected: absolute path, drive letter |
| `.config/./settings.json` | rejected: `.` component inside the path |

A manifest written by the defect is never rewritten: the three files stay as
they are. The verifier tries to put a lost dot back, under four rules:

1. an exact match always wins, so `gitignore` never takes the place of
   `.gitignore` when both exist;
2. at most one candidate is accepted — the dot may be added to one, two or
   three components of the path;
3. the size and the digest are still compared, so a resolved name never hides
a different content;
4. every resolution is printed and listed in the report.

If two files could match, nothing is chosen: the entry stays in **missing**,
the pair is listed as an **ambiguity**, and the snapshot is reported as not
valid. A human decides.

## Verifying a snapshot

```powershell
python -m tools.backup_snapshot --verify E:\GAIA_Explorer_2026-12-07_120000
```

Every listed file is re-hashed and compared to its size and digest. The report
lists **missing**, **extra** (present but not listed), **corrupt** (size or
digest mismatch) and **link** entries; the tool exits `0` only when all four
lists are empty, `1` otherwise, `2` if the manifest is absent or malformed.
A manifest row with an absolute path, a drive letter, or a `..` component is
rejected.

The verifier reads the four manifest formats found on the volumes:
`Path/Size/SHA256`, `Fichier/Octets/SHA256_Source/…`,
`Categorie/Fichier/Taille_octets/SHA256_source` and
`Category/RelativePath/SizeBytes/SHA256`. The columns are found by name, and a
category column is joined to the path. Three historical manifests show a lost
leading dot (`gitignore` where the file is `.gitignore`); the pair is reported
as a **naming difference** and the hash is still compared. A pair with two
possible files is reported as an **ambiguity** and is never resolved.

Two different statements are kept apart, and never merged:

| Statement | When | How it is shown |
| --- | --- | --- |
| Historical integrity | The snapshot ships a manifest | `verify` re-hashes every file against it |
| Identity source → copy | The snapshot has no manifest | `migrate_backups` hashes both sides and compares them |

A snapshot with no manifest gets the message "Integrite historique non
demontrable" and exit code `2`. That is not a corruption: it says that no
record exists to prove the state of the files before the copy. The identity
check proves that the copy equals the source **now**, and nothing about the
past. No manifest is ever written after the fact for those snapshots.

## Restoring

The target must be a new or empty directory, and must not be inside the
project, the data directory or the snapshot. The original project and the
original `GAIA_DATA_DIR` are never modified.

```powershell
# check the snapshot without writing anything
python -m tools.restore_snapshot --snapshot E:\GAIA_Explorer_… --target D:\restauration --dry-run

# restore the files, verify them, check the Git repository
python -m tools.restore_snapshot --snapshot E:\GAIA_Explorer_… --target D:\restauration

# also rebuild the Python and JavaScript dependencies (network required)
python -m tools.restore_snapshot --snapshot E:\GAIA_Explorer_… --target D:\restauration --with-dependencies

# also start the restored server on a free local port and check the routes
python -m tools.restore_snapshot --snapshot E:\GAIA_Explorer_… --target D:\restauration --with-application-check
```

| Stage | What it does | Network |
|---|---|---|
| Verification | Re-hashes the whole snapshot against its manifest | no |
| Extraction | Copies each listed file into the target, re-hashing it, and rejects absolute paths, `..` components, drive letters and links | no |
| Git | `git fsck --full --strict` and `rev-parse HEAD`, compared with the HEAD recorded in the snapshot's report | no |
| Dependencies (`--with-dependencies`) | `python -m venv`, `pip install -r requirements-lock.txt`, `npm ci` in `web/` | **yes** |
| Application (`--with-application-check`) | Starts `uvicorn` with `GAIA_DATA_DIR` pointed at the restored data, then checks the routes | no outbound request |

The application stage checks, in order: `/api/metadata` answers `200` with the
expected source count (372 226 for the reference catalogue, `--expected-count`);
`/explorer/` answers `200`; `/api/positions` answers `200`; the Three.js asset
`/vendor/three/build/three.module.js` answers `200`; `/api/source/0` returns a
numeric identifier and `/api/search?q=<that id>` returns the same source. Only
local routes are called: no Gaia query, no SIMBAD lookup.

The Three.js asset is served from `web/node_modules`, which is never backed up
because it is reinstallable. A restore without `--with-dependencies` therefore
reports `Asset Three.js indisponible` at that check, and every route before it
has already answered when the server starts. Use `--with-dependencies` for a
complete check: it rebuilds the virtual environment, runs
`pip install -r requirements-lock.txt` and `npm ci`, then the asset answers.

A missing route is reported as a failed check, not as a trace: `fetch_status`
returns the HTTP code of a 4xx or 5xx answer instead of raising.

The port is chosen free automatically; `--port` lets you impose one, and the
tool refuses a port already in use. The server process is the one created by
the tool and is the only one stopped at the end (`terminate`, then `kill` after
20 s).

Exit codes: `0` restored and verified, `1` restoration refused or failed,
`2` invalid manifest or invalid input. An interrupted restoration leaves the
target partially filled and says so; nothing is rolled back and nothing outside
the target is touched.

## Verified in practice (7 December 2026)

The whole cycle was executed on the reference installation, with the real
catalogue.

**Snapshot no. 15** — 1 080 files, 82 291 460 bytes, manifest generated and
verified: no missing, extra, corrupted or linked entry, and the final directory
was verified a second time in full. The HEAD recorded is `4a413bc`. Fifteen
snapshots are kept on the volume, none was deleted, and 488.42 MiB remained
free afterwards.

**Restore** — the simulation passed, then 1 080 files were restored and
verified, `git fsck` came back clean and the HEAD was identical. A new virtual
environment was built from `requirements-lock.txt`, `npm ci` passed, and the
restored server answered on `127.0.0.1:49951`: `/api/metadata` reported
372 226 sources, source 0 was `18510969743939072` and the same identifier came
back through `/api/search`, the Three.js asset and the binary buffers answered,
and the server was stopped afterwards.

What this establishes, and what it does not: one verified recovery point, on
one machine, for the reference catalogue. Dependency rebuilding used network
access; no graphical session was exercised on the restored copy; no restore has
been made on a second physical machine. Snapshot no. 15 covers commit
`4a413bc` — documentation commits made after it are **not** in it. It is a
verified recovery point, not a guarantee against every form of data loss.

## Limits

- The volume marker proves intent, not identity: any directory holding the
  marker is accepted.
- Free space is checked against an estimate computed before copying; a volume
  that shrinks during the copy fails at write time, leaving a `.partial`.
- The source-stability check compares size and modification time. A file
  rewritten with the same size and the same timestamp during the copy would go
  unnoticed.
- Copying one file at a time is deliberate (it makes the copy readable); no
  parallelism, so a large catalogue takes as long as the disk allows.
- `--with-dependencies` needs Internet. It is not part of the offline
  validation, which only reads the restored files.
- Retention is a policy, not a feature of the tool: the policy below decides
  what may be removed, and nothing is removed without an explicit order.
- The backup is not encrypted by the tool. Encrypting the volume is the
  owner's responsibility.

## Two volumes, two levels (9 December 2026)

| Volume | Kind | Size | Role |
| --- | --- | --- | --- |
| `G:` | VeraCrypt, USB key | 1.4 GB | Critical offline copies. Survives the loss of the computer |
| `J:` | VeraCrypt, local | 10 GB | Full and intermediate copies, catalogues included |
| `C:\GAIA_Data` | Working data | — | Not a backup |

**`J:` is on the same physical disk as the working data.** It protects against a
mistake, a bad script or a corrupted file. It does **not** protect against the
failure of that disk. Only `G:` does.

### What each volume holds

`G:` keeps what is small, irreplaceable or expensive to rebuild: source code,
the full Git history, the scientific and technical documentation, the
configuration, the tests, the acquisition and rebuild scripts, the data
manifests, the SHA-256 fingerprints, the restore information, and the milestones
that were validated scientifically or technically.

`G:` does not keep, by default: the DR3 and DR4 catalogues, reproducible caches,
virtual environments, reinstallable dependencies, temporary files, reproducible
exports, ordinary logs, and redundant intermediate copies.

`J:` keeps everything: the old snapshots, the full snapshots, the DR3 and DR4
catalogues, the ACQ02 and later enrichments, the expensive caches, the
scientific audits, the benchmark results, the manifests and fingerprints, and
the intermediate copies. A catalogue is stored once per version and SHA-256,
and the manifests reference that exact version; a catalogue referenced by a
snapshot is never deleted automatically.

### Policy

| Situation | `J:` | `G:` |
| --- | --- | --- |
| Current development | yes | no |
| Important acquisition | before and after | no |
| Risky change | yes | if the change can lose code |
| Major scientific milestone | full | compact critical copy |
| Stable publication | full | compact critical copy |

No automatic deletion. A snapshot is removed only after an explicit decision,
and never while it is the only copy of something.

### Retention policy (11 December 2026)

The policy is permanent until the owner changes it. It fixes what each volume
must hold, what may rotate, and what a removal costs.

**`G:` — the copy that survives the computer.** It keeps:

| Kept | Detail |
| --- | --- |
| History archive | One `tar.xz` of every state up to the first Git commit, with its `.sha256`, its inventory and its restore note |
| Major milestones | Every state validated scientifically or technically: the closing state of each DR4, ACQ02, MR and PERF mission |
| Current critical copy | The newest verified `--critical-only` snapshot |
| Git history | `.git/` inside that snapshot: objects, refs, configuration, index |
| Rebuild material | Code, tests, configuration, documentation, acquisition and rebuild scripts |
| Irreplaceable data | `data/manifests`, `data/audits`, and the ACQ02 enrichment, which is expensive to reconstruct |

The three most recent current critical snapshots rotate. A state already kept
as a major milestone is not counted twice: if the newest snapshot is also a
milestone, the rotation takes the two previous ones.

Free space on `G:` is kept at or above **500 MiB**, or one complete critical
snapshot plus 64 MiB, whichever is larger. Irreplaceable data wins over this
target: the policy never trades a milestone or the history archive for space.

**`J:` — the local copy.** It keeps the history archive and its control files,
the full snapshots, the DR3 and DR4 catalogues, the caches, the scientific
validations, the ACQ02 enrichment, the useful intermediate states, and a
verified copy of every snapshot removed from `G:`.

Capacity is the limit of `J:`. On 11 December 2026 it used 3.87 GB of 10 GB:
three full snapshots with the catalogues (932, 989 and 990 MB) and seventeen
compact ones. A new full snapshot needs about 1 GB, so `J:` holds about six of
them, or many more compact ones. It has room for the next missions, not for a
long accumulation of intermediate states. The first response to pressure is to remove
intermediate states whose content is already in a later snapshot, never a
catalogue, never ACQ02, never the history archive.

`J:` sits on the same physical disk as the working data. It protects against a
mistake, a bad script or a corrupted file, not against the failure of that
disk. Only `G:` does.

**Before any removal**, in this order:

1. check that the remaining copies exist and are readable;
2. list the contents that exist only in the candidate, and keep them elsewhere;
3. prove that a restoration is possible from what remains;
4. compare the fingerprints of the remaining copies;
5. obtain the explicit authorisation of the owner.

No script removes a snapshot. No removal is decided on age alone. A snapshot
kept on one volume only is never a candidate.

### Migrating snapshots between volumes

`tools/migrate_backups.py` inventories a source volume, hashes every file,
copies each snapshot, re-hashes the copy and compares it with the source and
with the manifest. It never deletes and never overwrites a different
destination.

```powershell
python -m tools.migrate_backups --source G:\ --dest J:\ --dry-run
python -m tools.migrate_backups --source G:\ --dest J:\
```

It writes `MIGRATION_REPORT.json` and `MIGRATION_REPORT.txt` on the destination.
It reads the four manifest formats found on the volumes (`Path/Size/SHA256`,
`Fichier/Octets/…`, `Categorie/Fichier/…`, `Category/RelativePath/…`), joins a
category column to the path, and reports a lost leading dot (`.gitignore`
written `gitignore`) as a naming difference, not as corruption. When a manifest
cannot be mapped to the files, it says so and relies on the copy hashes only.

## History archive of the pre-Git states (11 December 2026)

The states written before the first Git commit are not in Git and cannot be
rebuilt from it. They are kept as one standard archive on both volumes:
`<volume>:\GAIA_History_2026-12-01\`, holding
`GAIA_Explorer_history_2026-12-01.tar.xz`, its `.sha256` file, a CSV inventory
and a restore note.

| Measure | Value |
| --- | ---: |
| States in the archive | 13 |
| Files | 4 761 |
| Logical bytes | 734 267 211 |
| Distinct contents | 721, for 63 380 605 bytes |
| Archive bytes | 84 554 416 |
| SHA-256 | `334a0a39…c28a75f` |

`tar --format=posix --sort=name`, then `xz -9 -e -T0`. No proprietary format
and no home-made deduplication: the archive can be opened by any `tar` that
reads `xz`. Each state sits under its own directory, with `project/` and
`data/` below it, exactly as the volume layout had it.

The thirteenth state is `GAIA_Explorer_2026-12-01_171647`. It already has a Git
repository, but 503 of its 604 repository files are not in the first commit:
the state is not reconstructible from GitHub either, so it belongs to the
archive.

### Verifying the archive

`xz -t` proves that the compressed stream is intact. It does not prove that
the content is the content of the sources. The complete check is:

1. `xz -t` on the copy;
2. extract into an isolated temporary directory;
3. compare every row of the inventory: path, size and SHA-256.

That check was run from the `G:` copy: 4 761 files extracted, 0 missing,
0 size difference, 0 digest difference. A stream check alone is never reported
as a proof of restoration.

### Never run a Git command inside a historical state

`git status` looks read-only and is not. In a state whose `.git/index` is
older than its working tree, it refreshes the index and writes a new file. One
run on `G:\…2026-12-01_171647` replaced its index (`3CD182EC…` became
`5B23AF59…`). The index was restored from the second copy and the state was
re-verified, 604 files of 604.

The rule that follows: a historical state is read as files only. Any Git
inspection runs on an extracted copy in a temporary directory, or on the
current repository. The commands to avoid on a backup are `git status`,
`git add`, `git diff`, `git gc`, `git fsck`, and anything else that may write
the index, the logs or the packfiles.

### Two kinds of integrity

| Kind | Source of truth | What it proves |
| --- | --- | --- |
| Historical integrity | The manifest written with the snapshot | The files are the files that were copied then |
| Current integrity | A fresh hash of source and copy | The copy equals the source now |

An archive with no manifest gives the second one only, and says so. The two
statements are never merged, and a missing manifest is never repaired after
the fact.

### Distinct contents are not a compression limit

Three numbers describe this archive, and they answer different questions:

- 734 267 211 bytes of files, the logical size;
- 63 380 605 bytes of distinct content, the floor if every repeated byte were
  stored once;
- 84 554 416 bytes of archive, what `xz` produced in one pass.

The archive is 8.68 times smaller than the logical size, because the 13 states
share most of their files. It is 133.4 % of the distinct-content floor,
because `xz` compresses each file on its own and cannot reach a deduplicated
floor. Neither ratio measures the quality of `xz`, and the floor is not a
target: a tool that promised the floor would be a home-made deduplication
store, which this archive deliberately is not.

### Volume markers do not identify a volume

The marker `GAIA_BACKUP_VOLUME` is an empty file, and both volumes carry one
with the same name and the same content. It proves that the directory is meant
as a backup destination; it does not tell `G:` from `J:`, and it does not
detect a swapped or duplicated volume. Before a removal, a volume is
identified by its size, its free space and a hash of a file it holds — never by
the marker alone.

### Removing the originals from `G:` (11 December 2026)

The 13 states were removed from `G:` only after: both archives checked by hash
and by stream; both inventories and restore notes present; the 4 761 files of
the `G:` originals matching the inventory exactly; the 13 originals on `J:`
compared file by file with the same inventory (0 difference); no reparse point
anywhere in the 13 trees; and the restored index verified.

| Measure | Value |
| --- | ---: |
| Directories removed | 13, each named explicitly |
| Free space before | 117 497 856 bytes |
| Free space after | 862 687 232 bytes |
| Recovered | 745 189 376 bytes |
| Expected from allocated sizes | 745 408 512 bytes |

The 219 136 bytes of difference are allocation that no file owned: the sum of
the allocated sizes overestimates what the file system returns as free space.
The measured free space is the figure that counts.

After the removal, `G:` holds six snapshots and the history archive; `J:` keeps
the 13 originals, unchanged and re-verified, plus its 20 snapshots. The archive
is a third copy of the history, not a replacement for a verified original.

A removal never follows a pattern, a date or a script. Each path is named,
checked to be a plain directory inside the expected root, and removed one by
one; the script that does it refuses to run when one check fails.

### Result of the first migration (9 December 2026)

Fifteen snapshots were copied from `G:` to `J:`: 15 of 15 verified, 0 failure,
940 MB. Every snapshot matches its own manifest, except the five oldest, which
have no manifest at all: their integrity rests on the source-to-copy hash
comparison made during the migration. The current verifier
(`backup_snapshot --verify`) reads only the `Path/Size/SHA256` format, so it
accepts the five most recent snapshots and rejects the ten older ones as
"manifest absent or invalid". That is a limit of the verifier, not a corruption
of the copies.
