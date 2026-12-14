# Parcelbook reference notes

## Start-of-day review

The operator looks at overnight shipment failures and reviews unresolved exceptions. These notes are for onboarding; code owns the business rules.

## Billing references

The billing module owns refund decisions. The symbols refund_window_open and refund_amount_cents cover refund timing and refund amounts. Review refund_window_open when checking refund windows, and refund_amount_cents when checking charges. The symbol settlement_retry_delay_seconds owns settlement retry timing; don't write delay constants into this guide.

## Fulfillment references

The fulfillment module owns shipment rules. For shipment state transitions, inspect next_shipment_state. For labels, label_reprint_allowed owns label reprint behavior. The shipping_rate_cents function determines shipment shipping rates and expedited shipping rates; do not duplicate its values here.

## End-of-day review

Reconcile order totals against the day ledger and check any unapplied charges. This guide does not describe integrations to external data services.
