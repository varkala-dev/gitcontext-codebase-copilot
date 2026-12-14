"""Bounded local code retrieval with extractive, line-cited answers."""
from __future__ import annotations

import argparse
import ast
import json
import math
import os
import re
import stat
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import islice
from pathlib import Path

SKIP_DIRS = {'build', 'dist', 'node_modules', 'vendor', '__pycache__', 'venv'}
SENSITIVE_NAME = re.compile(r'(?:^|[_.-])(?:secrets?|credentials?|passwords?|tokens?|private[_-]?keys?)(?:[_.-]|$)', re.I)
SENSITIVE_TEXT = re.compile(
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----|'
    r'^[ \t]*[\w-]*(?:api[_-]?key|password|secret|access[_-]?token)[ \t]*[:=][ \t]*[\x22\x27][^\x22\x27\n]{6,}',
    re.M | re.I,
)
CLEAN_CONTROLS = re.compile(r'[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]')
CAMEL = re.compile(r'(?<=[a-z0-9])(?=[A-Z])')
WORD = re.compile(r'[a-z0-9]+')
IDENTIFIER = re.compile(r'\b[A-Za-z][A-Za-z_0-9]*\b')
HEADING = re.compile(r'^#{1,6}\s+(.+?)\s*#*\s*$')
COMMON = frozenset('a about an and are as at be by can code could def do does explain file find for from get give has have how i in is it know me of on or please repo return should that the their this to use was what where which who will with work would you'.split())
ALIASES = {'attempts': 'attempt', 'charges': 'charge', 'days': 'day', 'declines': 'decline', 'events': 'event', 'labels': 'label', 'orders': 'order', 'passes': 'pass', 'rates': 'rate', 'retries': 'retry', 'refunds': 'refund', 'shipments': 'shipment', 'windows': 'window'}


class IndexUnavailable(ValueError):
    """An invalid root or exceeded hard budget makes the snapshot unavailable."""


@dataclass(frozen=True)
class Limits:
    entries: int = 5000
    candidates: int = 200
    bytes_per_file: int = 64 * 1024
    chunks: int = 1500
    depth: int = 10


@dataclass(frozen=True)
class Chunk:
    path: str
    symbol: str
    start: int
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Evidence:
    path: str
    symbol: str
    start: int
    end: int
    quote: str
    matched_terms: tuple[str, ...]
    score: float


@dataclass(frozen=True)
class Result:
    status: str
    message: str
    evidence: tuple[Evidence, ...] = ()


def tokens(value: str) -> list[str]:
    words = WORD.findall(CAMEL.sub(' ', value).casefold())
    return [ALIASES.get(word, word) for word in words if len(word) > 1 and word not in COMMON]


def candidates(root: Path, limits: Limits, stats: Counter):
    pending = [(root, 0)]
    visited = files = 0
    while pending:
        here, depth = pending.pop()
        try:
            with os.scandir(here) as listing:
                entries = list(islice(listing, limits.entries - visited + 1))
        except OSError:
            if here == root:
                raise IndexUnavailable('Cannot read the root directory') from None
            stats['unreadable'] += 1
            continue
        visited += len(entries)
        if visited > limits.entries:
            raise IndexUnavailable('Directory scan limit exceeded; choose a narrower root')
        for entry in sorted(entries, key=lambda item: item.name, reverse=True):
            name = entry.name
            if entry.is_symlink():
                stats['symlink'] += 1
            elif name.startswith('.') or SENSITIVE_NAME.search(name) or name.casefold() in SKIP_DIRS:
                stats['excluded_name'] += 1
            elif entry.is_dir(follow_symlinks=False):
                if depth >= limits.depth:
                    stats['depth_excluded'] += 1
                else:
                    pending.append((Path(entry.path), depth + 1))
            elif entry.is_file(follow_symlinks=False) and Path(name).suffix.casefold() in {'.py', '.md', '.txt'}:
                files += 1
                if files > limits.candidates:
                    raise IndexUnavailable('Eligible file limit exceeded; choose a narrower root')
                yield Path(entry.path)


def safe_read(path: Path, root: Path, limits: Limits, stats: Counter) -> str | None:
    # The final component is not followed on platforms exposing O_NOFOLLOW.
    # This is not an isolation boundary against a concurrently modified checkout.
    try:
        relative = path.relative_to(root)
        if path.resolve(strict=True) != root / relative:
            stats['symlink'] += 1
            return None
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, 'rb') as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                stats['unreadable'] += 1
                return None
            data = handle.read(limits.bytes_per_file + 1)
    except OSError:
        stats['unreadable'] += 1
        return None
    if len(data) > limits.bytes_per_file:
        stats['oversize'] += 1
        return None
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        stats['binary_or_non_utf8'] += 1
        return None
    if '\x00' in text:
        stats['binary_or_non_utf8'] += 1
        return None
    if SENSITIVE_TEXT.search(text):
        stats['potential_secret'] += 1
        return None
    return text


def file_chunks(path: str, text: str):
    lines = text.splitlines()
    marks: dict[int, str] = {0: '<module>' if path.lower().endswith('.py') else '<document>'}
    if path.lower().endswith('.py'):
        try:
            parsed = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            parsed = None  # Invalid or partial source is still eligible for line retrieval.
        if parsed is not None:
            for node in parsed.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    first = min([node.lineno] + [item.lineno for item in node.decorator_list])
                    marks[first - 1] = node.name
    elif path.lower().endswith('.md'):
        for i, line in enumerate(lines):
            if match := HEADING.match(line):
                marks[i] = match.group(1)
    starts = sorted(marks)
    for start, end in zip(starts, starts[1:] + [len(lines)]):
        for left in range(start, end, 36):
            window = tuple(lines[left:min(left + 44, end)])
            if any(line.strip() for line in window):
                yield Chunk(path, marks[start], left + 1, window)
            if left + 44 >= end:
                break


class Index:
    def __init__(self, chunks: list[Chunk], stats: Counter):
        self.chunks = sorted(chunks, key=lambda c: (c.path, c.start, c.symbol))
        self.stats = dict(sorted(stats.items()))
        self.terms = [Counter(tokens('\n'.join(chunk.lines))) for chunk in self.chunks]
        self.lengths = [sum(terms.values()) for terms in self.terms]
        self.avg_length = max(1, sum(self.lengths) / max(1, len(self.lengths)))
        self.df = Counter(term for terms in self.terms for term in terms)
        self.symbols = {chunk.symbol.casefold(): set(tokens(chunk.symbol))
                        for chunk in self.chunks if chunk.path.lower().endswith('.py') and not chunk.symbol.startswith('<')}

    @classmethod
    def build(cls, directory: Path, limits: Limits = Limits()) -> Index:
        if directory.is_symlink() or not directory.is_dir():
            raise IndexUnavailable('Root must be an existing, non-symlink directory')
        root = directory.resolve(strict=True)
        stats = Counter()
        chunks = []
        for path in candidates(root, limits, stats):
            if (source := safe_read(path, root, limits, stats)) is None:
                continue
            stats['files_indexed'] += 1
            for chunk in file_chunks(path.relative_to(root).as_posix(), source):
                chunks.append(chunk)
                if len(chunks) > limits.chunks:
                    raise IndexUnavailable('Chunk limit exceeded; choose a narrower root')
        return cls(chunks, stats)

    def idf(self, term: str) -> float:
        found = self.df[term]
        return math.log1p((len(self.chunks) - found + 0.5) / (found + 0.5))

    def ask(self, question: str, top: int = 2, *, symbol_boost: bool = True) -> Result:
        if not 1 <= top <= 5 or len(question) > 600:
            raise ValueError('Use a question up to 600 characters and 1–5 excerpts')
        terms = set(tokens(question))
        if not terms or not self.chunks:
            return Result('abstain', 'No searchable evidence for this question.')
        names = {name.casefold() for name in IDENTIFIER.findall(question)}
        target_words = set().union(*(self.symbols[name] for name in names if name in self.symbols))
        extra_context = terms - target_words if target_words else set()
        ranked = []
        for chunk, body, length in zip(self.chunks, self.terms, self.lengths):
            matched = terms.intersection(body)
            exact = chunk.path.lower().endswith('.py') and chunk.symbol.casefold() in names
            # A named symbol cannot on its own substantiate a named surrounding service.
            if extra_context and len(matched.intersection(extra_context)) / len(extra_context) < 0.50:
                continue
            # A symbol mention can ground a terse query; otherwise require breadth.
            if not exact and (len(matched) < min(2, len(terms)) or len(matched) / len(terms) < 0.50):
                continue
            norm = 1.2 * (0.25 + 0.75 * length / self.avg_length)
            score = sum(self.idf(t) * body[t] * 2.2 / (body[t] + norm) for t in sorted(matched))
            if symbol_boost:
                score += 1.35 * len(terms.intersection(tokens(chunk.symbol))) + (4.0 if exact else 0)
            ranked.append((score, chunk, matched))
        ranked.sort(key=lambda row: (-row[0], row[1].path, row[1].start))
        if not ranked:
            return Result('abstain', 'Not enough matching source evidence. Try an exact symbol or a narrower question.')
        picked = []
        seen = set()
        for score, chunk, matched in ranked:
            key = (chunk.path, chunk.symbol)
            if key in seen:
                continue
            seen.add(key)
            if chunk.symbol.casefold() in names and chunk.path.lower().endswith('.py'):
                best = next((i for i, line in enumerate(chunk.lines) if re.search(r'\b(?:def|class)\s+' + re.escape(chunk.symbol) + r'\b', line)), 0)
            else:
                best = max(range(len(chunk.lines)), key=lambda i: sum(self.idf(t) for t in sorted(matched.intersection(tokens(chunk.lines[i])))))
            left, right = max(0, best - 2), min(len(chunk.lines), best + 6)
            quote = '\n'.join(CLEAN_CONTROLS.sub('?', line) for line in chunk.lines[left:right])
            picked.append(Evidence(CLEAN_CONTROLS.sub('?', chunk.path), CLEAN_CONTROLS.sub('?', chunk.symbol), chunk.start + left, chunk.start + right - 1, quote, tuple(sorted(matched)), round(score, 4)))
            if len(picked) == top:
                break
        return Result('grounded', 'Read these ranked source excerpts. Claims are not generated beyond the displayed lines.', tuple(picked))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('ask', 'index'))
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--question')
    parser.add_argument('--top', type=int, default=2)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    if args.command == 'ask' and (not args.question or not args.question.strip()):
        parser.error('ask requires a non-empty --question')
    try:
        index = Index.build(args.root)
        if args.command == 'index':
            print(json.dumps({'chunks': len(index.chunks), 'stats': index.stats}, indent=2))
        else:
            result = index.ask(args.question, args.top)
            if args.json:
                print(json.dumps(asdict(result), indent=2))
            else:
                print(f'{result.status.upper()} | {result.message}')
                for item in result.evidence:
                    print(f'\n{item.path}:{item.start}-{item.end} [{item.symbol}]\n{item.quote}')
    except (OSError, ValueError) as error:
        print(f'Index/query error: {error}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
