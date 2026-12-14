# GitContext

**A local codebase copilot that points to the lines behind an answer.** Ask where a developer workflow is implemented. GitContext ranks the source, returns exact excerpts with file and line numbers, or abstains if it cannot find enough evidence. It never runs the indexed code.

## How it works

```mermaid
flowchart LR
    A["Local Python + Markdown checkout"] --> B{"Within scan limits and allowed file rules?"}
    B -->|No| X["Exclude file or fail the oversized index"]
    B -->|Yes| C["Extract symbols and keep original line numbers"]
    C --> D["Rank chunks by BM25 + symbol match"]
    Q["Developer question"] --> D
    D --> E{"Enough evidence for the question?"}
    E -->|No| F["Abstain and suggest a narrower query"]
    E -->|Yes| G["Return verbatim excerpts with file:lines"]
```

Python 3.11+ standard library only. No API key, external model, network call, embedding service, or local vector database required.

## Try it

Run from the repository root:

```sh
python3 gitcontext.py ask --root demo_repo --question "How does settlement_retry_delay_seconds work?" --top 1
python3 gitcontext.py ask --root demo_repo --question "What is the kubernetes pod autoscaling threshold?" --json
python3 gitcontext.py index --root demo_repo
```

The first command points to `billing.py:19-23`, where the retry helper returns 5, 10 and 20 seconds before stopping. The second returns `"status": "abstain"` and an empty evidence list. The demo is a made-up parcel system containing three files, not an indexed public or employer repository.

## What improved, and what did not

| Retrieval configuration | Correct symbol at rank 1 | Abstained on unrelated questions |
| --- | ---: | ---: |
| BM25 with the same evidence gate | 3/8 | 4/4 |
| BM25 plus symbol boost | 8/8 | 4/4 |

On four tougher unsupported questions that reused familiar terms, the boosted index abstained only **2/4** times. It returned related source about expedited shipping and refund timing when the question asked about a carrier reimbursement or time since pickup. Treat a returned excerpt as evidence to inspect, not confirmation of the question's premise. This evaluation is small and curated, and six of the eight answerable questions mention the target identifier. It does not estimate performance on an unfamiliar codebase.

```sh
python3 benchmark.py
python3 -m unittest -v
```

[Benchmark questions, expected symbols and results](benchmark-results.json) · [Step-by-step build walkthrough](WALKTHROUGH.md)

## Decisions worth discussing

- **Separate indexing from answering.** Static Python syntax identifies top-level functions and classes. Markdown headings and fixed, overlapping line windows cover prose and long symbols. Exact spelling gets a boost because developer questions often include an identifier.
- **Keep the evidence trustworthy.** Quotes come directly from indexed source, with one-based inclusive line numbers. Matching is lexical; it cannot resolve all synonyms, follow imports, or prove code paths execute. This is an extractive retrieval copilot, not a live LLM integration or a tool that generates patches.
- **Bound the snapshot.** The index stays in memory and rejects overly broad scans. It skips symlinks, hidden entries, likely credential names and assignment patterns, binary or oversized files. The filters are best-effort, not a secret scanner or sandbox. Use an authorized, non-sensitive checkout that is not changing mid-read.
