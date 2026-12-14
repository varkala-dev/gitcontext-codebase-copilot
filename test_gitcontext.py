import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from benchmark import run
from gitcontext import Index, IndexUnavailable, Limits, file_chunks

ROOT = Path(__file__).resolve().parent


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.index = Index.build(ROOT / 'demo_repo')

    def test_exact_symbol_outranks_docs(self):
        result = self.index.ask('How does settlement_retry_delay_seconds work?', top=1)
        self.assertEqual(result.status, 'grounded')
        self.assertEqual(result.evidence[0].symbol, 'settlement_retry_delay_seconds')
        self.assertEqual(result.evidence[0].path, 'billing.py')

    def test_quotes_and_inclusive_line_numbers(self):
        result = self.index.ask('What does refund_amount_cents do?', top=1)
        item = result.evidence[0]
        lines = (ROOT / 'demo_repo' / item.path).read_text().splitlines()
        self.assertEqual(item.quote, '\n'.join(lines[item.start - 1:item.end]))
        self.assertGreaterEqual(item.start, 1)
        self.assertGreater(item.end, item.start)

    def test_abstains_for_unsupported_question(self):
        result = self.index.ask('Are Kafka brokers rebalanced at midnight?')
        self.assertEqual(result.status, 'abstain')
        self.assertEqual(result.evidence, ())

    def test_exact_symbol_does_not_ground_unknown_integration(self):
        result = self.index.ask('Which Kafka consumer calls shipping_rate_cents?')
        self.assertEqual(result.status, 'abstain')

    def test_abstains_for_stop_words(self):
        self.assertEqual(self.index.ask('What do I do?').status, 'abstain')

    def test_repeat_query_is_deterministic(self):
        question = 'Explain the delivery_scan event'
        reply = self.index.ask(question)
        self.assertEqual(reply, Index.build(ROOT / 'demo_repo').ask(question))
        self.assertEqual(reply.evidence[0].symbol, 'next_shipment_state')

    def test_benchmark_reproduces_reference(self):
        scores = run()['results']
        self.assertEqual(scores['bm25_plus_symbol']['target_symbol_at_1'], 8)
        self.assertEqual(scores['bm25_plus_symbol']['correct_abstentions'], 4)

    def test_invalid_query_limits(self):
        for question, top in [('x' * 601, 1), ('find refunds', 0), ('find refunds', 6)]:
            with self.subTest(question=question[:20], top=top), self.assertRaises(ValueError):
                self.index.ask(question, top)


class ScannerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_decorators_and_one_based_offsets(self):
        data = '# head\n\n@trace\ndef go():\n    return 1\n'
        pieces = list(file_chunks('runtime.py', data))
        self.assertEqual(pieces[-1].start, 3)
        self.assertEqual(pieces[-1].lines[:2], ('@trace', 'def go():'))

    def test_invalid_python_is_still_source_evidence(self):
        (self.root / 'part.py').write_text('def flaky(\n')
        index = Index.build(self.root)
        self.assertEqual(index.stats['files_indexed'], 1)
        self.assertEqual(index.chunks[0].symbol, '<module>')

    def test_source_is_never_executed(self):
        (self.root / 'not_run.py').write_text('raise RuntimeError("fixture must not execute")\n')
        self.assertEqual(Index.build(self.root).stats['files_indexed'], 1)

    def test_skips_hidden_sensitive_symlink_binary_and_big_files(self):
        (self.root / '.git').mkdir()
        (self.root / '.git' / 'history.md').write_text('never read revision metadata')
        (self.root / '.env.txt').write_text('never read environment files')
        (self.root / 'credentials.md').write_text('never read credential files')
        (self.root / 'binary.py').write_bytes(b'\x00\xff\x00')
        (self.root / 'clip.md').write_text('x' * 100)
        (self.root / 'normal.py').write_text('def safe_function():\n    return 42\n')
        (self.root / 'absolute-link.py').symlink_to(self.root / 'normal.py')
        (self.root / 'hidden-value.py').write_text('API_KEY = "example-only-not-a-real-key"\n')
        index = Index.build(self.root, Limits(bytes_per_file=48))
        self.assertEqual([chunk.path for chunk in index.chunks], ['normal.py'])
        self.assertEqual(index.stats, {'binary_or_non_utf8': 1, 'excluded_name': 3,
                                       'files_indexed': 1, 'oversize': 1,
                                       'potential_secret': 1, 'symlink': 1})

    def test_declines_symlink_root(self):
        (self.root / 'repo').mkdir()
        link = self.root / 'shortcut'
        link.symlink_to(self.root / 'repo', target_is_directory=True)
        with self.assertRaises(IndexUnavailable):
            Index.build(link)

    def test_budgets_fail_without_partial_results(self):
        for filename in ('a.txt', 'b.md'):
            (self.root / filename).write_text('plain source line')
        for limits in (Limits(entries=1), Limits(candidates=1), Limits(chunks=1)):
            with self.subTest(limits=limits), self.assertRaises(IndexUnavailable):
                Index.build(self.root, limits)

    def test_removes_terminal_control_characters(self):
        (self.root / 'notes.txt').write_text('shipment barcode format \x1b[33m demonstration')
        item = Index.build(self.root).ask('shipment barcode format', top=1).evidence[0]
        self.assertNotIn('\x1b', item.quote)


class CliTests(unittest.TestCase):
    def test_json_command(self):
        result = subprocess.run([sys.executable, 'gitcontext.py', 'ask', '--root', 'demo_repo',
                                 '--question', 'label_reprint_allowed', '--json'],
                                cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)['evidence'][0]['path'], 'fulfillment.py')

    def test_invalid_root_error_code(self):
        result = subprocess.run([sys.executable, 'gitcontext.py', 'index', '--root', 'not-a-directory'],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('existing, non-symlink directory', result.stderr)


if __name__ == '__main__':
    unittest.main()
