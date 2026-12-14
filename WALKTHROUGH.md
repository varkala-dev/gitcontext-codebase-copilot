# Build walkthrough: from a question to a source line

## 1. Create a codebase we can safely share

The bundled Parcelbook checkout is fictional. `billing.py` has deterministic refund and retry rules. `fulfillment.py` has shipping helpers. The workflow notes intentionally mention the same symbol names as the code. That gives us a concrete ranking question: should an explanation in the notes beat the function that actually implements the rule?

## 2. Build an index without running source

`Index.build` takes a local directory. It scans only eligible text files, skips symlinks and risky file names, and enforces scan and byte limits. For Python it uses `ast.parse` to read function and class boundaries. Parsing builds a tree; it does not import or execute the file. Markdown is split on headings. Each chunk keeps its path and starting line.

## 3. Rank the evidence

`Index.ask` tokenizes both the question and the chunks. BM25 favors terms that are uncommon in the collection and adjusts for the length of a chunk. A separate boost pushes an exact Python symbol match above a note that merely mentions it. The benchmark holds the scanner and evidence gate constant, then switches the boost off to show the difference.

## 4. Quote or abstain

The evidence gate asks whether a chunk supports enough of the question. An exact symbol is useful, but it cannot alone support an extra service named by the user. If the gate finds nothing, the CLI says so. Otherwise, it chooses a few relevant lines around each hit; it does not generate an explanation the code cannot substantiate.

Try the JSON response:

```sh
python3 gitcontext.py ask --root demo_repo --question "label_reprint_allowed" --json
```

`start` and `end` are inclusive. Open that file and compare the quote. The source says a label can be reprinted only while a shipment is packed.

## 5. Verify the tradeoffs, not just the happy path

The unit tests cover quote alignment, exact symbols, unsupported questions, and bounded file handling. The benchmark also reports four unsupported questions that reuse real project vocabulary. Two of those still retrieve related code. Improving that would require a stronger check for whether the evidence supports the requested relationship, not just which words overlap.

```sh
python3 -m unittest -v
python3 benchmark.py
```

**Interview takeaway:** when someone names a function, put the implementation first and let the reader check the exact source. If the project vocabulary overlaps with an unsupported claim, even a well-ranked excerpt can be misleading; call that out instead of presenting a retrieval score as certainty.
