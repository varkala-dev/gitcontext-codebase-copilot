"""Small, deterministic retrieval and abstention benchmark for Parcelbook."""
from __future__ import annotations

import json
from pathlib import Path

from gitcontext import Index

ROOT = Path(__file__).resolve().parent
CASES = [
    ('Where is refund_window_open?', 'billing.py', 'refund_window_open'),
    ('What does refund_amount_cents do?', 'billing.py', 'refund_amount_cents'),
    ('Explain settlement_retry_delay_seconds', 'billing.py', 'settlement_retry_delay_seconds'),
    ('What is shipping_rate_cents?', 'fulfillment.py', 'shipping_rate_cents'),
    ('Explain next_shipment_state', 'fulfillment.py', 'next_shipment_state'),
    ('Where is label_reprint_allowed?', 'fulfillment.py', 'label_reprint_allowed'),
    ('What is the expedited shipping rate?', 'fulfillment.py', 'shipping_rate_cents'),
    ('Explain the delivery_scan event', 'fulfillment.py', 'next_shipment_state'),
    ('What is the kubernetes pod autoscaling threshold?', None, None),
    ('How are Redis snapshots uploaded?', None, None),
    ('Where can I tune GPU tensor parallelism?', None, None),
    ('Which OAuth token issuer validates SAML?', None, None),
]
CHALLENGES = [
    'Which Kafka consumer calls shipping_rate_cents?',
    'How does Redis persist label_reprint_allowed?',
    'Does expedited shipping rate reimburse carriers?',
    'How many days after pickup is the refund window?',
]


def run():
    index = Index.build(ROOT / 'demo_repo')
    models = {}
    details = []
    for name, boost in [('bm25', False), ('bm25_plus_symbol', True)]:
        found = abstained = 0
        for q, path, symbol in CASES:
            result = index.ask(q, top=1, symbol_boost=boost)
            top = (result.evidence[0].path, result.evidence[0].symbol) if result.evidence else (None, None)
            passed = result.status == 'abstain' if path is None else top == (path, symbol)
            if path is None:
                abstained += int(passed)
            else:
                found += int(passed)
            details.append({'mode': name, 'question': q, 'expected_path': path, 'expected_symbol': symbol,
                            'top_path': top[0], 'top_symbol': top[1], 'status': result.status, 'passed': passed})
        models[name] = {'target_symbol_at_1': found, 'answerable_cases': sum(path is not None for _, path, _ in CASES),
                        'correct_abstentions': abstained, 'unanswerable_cases': sum(path is None for _, path, _ in CASES)}
    mixed = [{'question': q, 'status': index.ask(q, top=1).status} for q in CHALLENGES]
    return {'results': models, 'details': details,
            'unanswerable_overlap_challenge': {'abstained': sum(x['status'] == 'abstain' for x in mixed),
                                               'cases': len(mixed), 'details': mixed}}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
