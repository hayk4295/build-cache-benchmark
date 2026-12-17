"""Compare fresh, warm and one-edit builds of a local text-to-HTML workload."""
import argparse
from dataclasses import asdict, dataclass
import hashlib
import html
import json
from pathlib import Path
import tempfile
import time

RENDER_VERSION = b"text-html-v1\x00"
MAX_SOURCE = 250_000
MAX_WORKLOAD = 8_000_000


def render(source: bytes) -> bytes:
    """Build a simple HTML fragment; even input tags are rendered as text."""
    text = source.decode("utf-8")
    lines = []
    for line in text.splitlines():
        if line.startswith("# "):
            lines.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.strip():
            lines.append(f"<p>{html.escape(line)}</p>")
    return ("<article>\n" + "\n".join(lines) + "\n</article>\n").encode("utf-8")


def cache_key(source: bytes) -> str:
    return hashlib.sha256(RENDER_VERSION + source).hexdigest()


@dataclass(frozen=True)
class Phase:
    documents: int
    hits: int
    misses: int
    elapsed_ms: float
    output_sha256: str


def build(documents: list[bytes], cache: Path) -> tuple[Phase, list[bytes]]:
    started = time.perf_counter_ns()
    artifacts = []
    hits = 0
    for source in documents:
        entry = cache / cache_key(source)
        try:
            artifact = entry.read_bytes()
        except FileNotFoundError:
            artifact = render(source)
            entry.write_bytes(artifact)
        else:
            hits += 1
        artifacts.append(artifact)
    fingerprint = hashlib.sha256()
    for artifact in artifacts:
        # Separates document boundaries even when the outputs contain newlines.
        fingerprint.update(len(artifact).to_bytes(8, "big"))
        fingerprint.update(artifact)
    elapsed_ms = round((time.perf_counter_ns() - started) / 1_000_000, 3)
    return Phase(len(documents), hits, len(documents) - hits, elapsed_ms,
                 fingerprint.hexdigest()), artifacts


def benchmark(documents: list[bytes]) -> dict:
    edited_documents = list(documents)
    edited_documents[0] += b"\nThe first page was edited during this benchmark.\n"
    with tempfile.TemporaryDirectory(prefix="local-build-cache-") as directory:
        cache = Path(directory) / "cache"
        cache.mkdir()
        fresh, fresh_artifacts = build(documents, cache)
        warm, warm_artifacts = build(documents, cache)
        edited, edited_artifacts = build(edited_documents, cache)

        clean_cache = Path(directory) / "reference"
        clean_cache.mkdir()
        _, clean_artifacts = build(edited_documents, clean_cache)

    changed_outputs = sum(before != after for before, after in
                          zip(fresh_artifacts, edited_artifacts))
    if warm_artifacts != fresh_artifacts or edited_artifacts != clean_artifacts:
        raise RuntimeError("cache output mismatch against a fresh build")
    return {
        "fresh": asdict(fresh),
        "warm": asdict(warm),
        "after_edit": asdict(edited),
        "after_edit_matches_clean_build": True,
        "changed_outputs": changed_outputs,
    }


def load_workload(paths: list[Path], copies: int) -> list[bytes]:
    if not 1 <= copies <= 500:
        raise ValueError("--copies must be from 1 to 500")
    if len(paths) * copies > 1000:
        raise ValueError("the workload cannot contain more than 1,000 documents")
    documents = []
    total = 0
    for index, path in enumerate(paths, 1):
        if not path.is_file():
            raise ValueError("each source must be a readable text file")
        with path.open("rb") as source_file:
            source = source_file.read(MAX_SOURCE + 1)
        if len(source) > MAX_SOURCE:
            raise ValueError("a source exceeds 250,000 bytes")
        source.decode("utf-8")  # Fail before starting the measurement.
        for copy in range(1, copies + 1):
            # Unique provenance yields a real first-build miss for each document.
            document = f"# Source {index}, copy {copy}\n".encode() + source
            total += len(document)
            if total > MAX_WORKLOAD:
                raise ValueError("the generated workload exceeds 8,000,000 bytes")
            documents.append(document)
    return documents


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="+", type=Path, help="local UTF-8 text input(s)")
    parser.add_argument("--copies", type=int, default=40,
                        help="distinct copies per input (default: 40)")
    options = parser.parse_args()
    try:
        result = benchmark(load_workload(options.source, options.copies))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(2, f"build-cache: {exc}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
