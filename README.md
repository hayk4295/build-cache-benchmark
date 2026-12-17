# Build Cache Benchmark

See what a content-based build cache actually saves. This lab compiles local
UTF-8 notes into escaped HTML fragments; it does real rendering and file I/O.
It does not invoke a compiler, shell, external build, or network service.

```sh
python build_cache.py pages.example.txt --copies 40
python -m unittest discover -v
```

Requires Python 3.10+ and no third-party packages. The CLI accepts one or more
local input files. It makes distinct copies by giving each source/copy pair a
unique rendered heading. With one source and 40 copies, expect:

| Phase | Hits | Misses | What happens |
| --- | ---: | ---: | --- |
| Fresh | 0 | 40 | Render every document into an empty cache |
| Warm | 40 | 0 | Rebuild the same inputs using cached fragments |
| After one edit | 39 | 1 | Append a paragraph to the first input in memory; render only that copy |

The original input is not modified. Every record's key hashes the exact input
bytes plus a version for the renderer. The warm output must equal the fresh
output byte for byte. After the edit, the tool also verifies the result against
an independent clean build outside the reported phases. Each phase includes a
fingerprint of the ordered output, with explicit document boundaries. Built
fragments and cache entries stay in private temporary folders and are removed
at exit; nothing is reused across invocations.

## Timing and limits

Elapsed milliseconds include key hashing, cache I/O, rendering on misses, and
the output fingerprint; source loading and the independent verification are
excluded. Runtime varies with storage, the OS page cache and CPU load. A tiny
file may be faster to render than to read from disk; a high hit rate does not
guarantee a speedup. This is not a measurement of a real CI server. No cache
eviction, dependency graph or concurrent writers are modeled. A source can be
up to 250,000 bytes; the entire generated workload is limited to 1,000
documents and 8,000,000 bytes. Invalid inputs exit 2.

## Try it

Run with 1, 40, and 200 copies. Predict the edited phase's hit count before
each run, then compare the fresh and warm times across several repetitions.
Explain why the warm fingerprint stays the same in each run even when the
elapsed time changes, and why the edited fingerprint changes on exactly one
document.
