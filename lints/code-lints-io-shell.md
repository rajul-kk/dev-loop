# Code lints: files, shells and locks
Review file publication, process boundaries and shared state wherever tools exchange data.

- **L12 Stream large inputs once.** Process records incrementally and retain only needed state to bound memory and avoid repeated scans. Example: accumulate counts while reading a log line by line.
- **L15 Keep escape-sensitive text out of nested shell input.** Write the intended bytes directly when a shell or launcher could reinterpret escapes in a here-document. Example: save a regular expression in a fixture instead of embedding it in a shell-generated script.
  Enforced by `hooks.py bash-guard` for recognized here-document escape sequences.
- **L19 Use the process ID the lock checker can see.** Register the owner in the checker's process namespace or a live reservation can look abandoned. Example: translate a sandbox process ID to its host ID before registering with a host supervisor.
  Enforced by `with_slot.sh` for shell-to-host ID translation; check manual `slots.py acquire` calls separately.
- **L31 Specify the encoding for text I/O.** Open text streams with an explicit encoding and close them reliably because system defaults and resource limits differ. Example: use `read_text(encoding='utf-8')` for a UTF-8 manifest.
- **L36 Coordinate through one stable lock path.** Use the same lock across processes for the entire read, check and update; per-process temporary roots allow concurrent writers. Example: lock a shared registry before checking for and appending a new key.
- **L39 Publish only after all writes succeed.** Wait for the complete batch and check each result so a consumer cannot snapshot stale or mixed versions. Example: enqueue a bundle only after both its data and manifest have been saved successfully.
- **L40 Check generated input with its real consumer.** Test accepted and rejected cases in the actual tool because a substitute parser can disagree with its semantics. Example: pass a valid configuration and one with an unsupported option through the tool's validation command.
- **L42 Replace files atomically.** Finish and close a temporary file in the destination directory before replacing the old file so a failed write leaves the previous version intact. Example: write a new state file beside the original and publish with `os.replace`.
- **L65 Keep diagnostics out of data streams.** Separate profiling, timing and progress output from machine-readable results so downstream parsers receive only data. Example: send timing details to a log while streaming CSV on standard output.
- **L131 Match checksum records literally.** Compare the whole expected line as plain text because filenames may contain pattern characters. Example: use `grep -Fxq --` with the expected checksum line and manifest as separate arguments.
- **L142 Pass arguments as data, not shell source.** Supply an argument vector directly to the executable so spaces and metacharacters cannot become shell syntax. Example: invoke a converter with a filename as a separate argument rather than concatenating a command string.
- **L150 Reserve control names when forwarding key-value pairs.** Reject collisions or nest user details so metadata cannot override function parameters. Example: refuse `log=` in event details when the destination log is a separate argument.
  Enforced by `eventlog.py emit` for `log=` (`test_wait_returns_once_every_job_has_finished`).
- **L185 An installer converges to the chosen state, and its undo spares what the user changed since.** Remove what is no longer chosen, matched exactly to what the tool made; record a digest of each file written and keep, with a note, any file changed since. Example: dropping an add-on removes its link, while rollback leaves a config file the user filled in.
