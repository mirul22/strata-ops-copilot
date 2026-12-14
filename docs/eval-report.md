# Eval report

> Portfolio simulation. Contoh Hartanah Sdn Bhd, its buildings, people and
> data are fictional. Nothing here is legal advice.

This report records what the eval harness measured, what failed and why,
and what changed between runs. Targets are in
[02-scope.md](02-scope.md#2-success-metrics). Raw results for each run are
in `eval/results/<label>.json`, one row per question.

## How it is measured

```
python -m eval.run --label <name>
```

The runner sends each question in `eval/questions.jsonl` through the same
retrieval and answer code as `python -m rag.ask`, filtered to the
question's building, and scores the answer:

| Metric | Passes when |
|---|---|
| Retrieval hit rate | The expected document is in the top 5 retrieved chunks |
| Citation correctness | Source [1] in the answer is the expected document, and the expected section when the question names one |
| Refusal accuracy | A question the documents cannot answer gets "I could not find this in the documents." |
| Answerable questions not refused | An answerable question gets an answer, not the refusal |
| Conflicts flagged | For a conflict question, source [1] is the newer document and an older one is marked as possibly superseded |
| Fact recall | An expected fact appears word for word in the answer text |

At this stage answers are extracts: the first 80 words of the top chunk
plus its sources. There is no LLM yet, so fact recall only checks whether
the right passage leads.

## Run 1: baseline

Run on 14 Dec 2026. 25 questions, k = 5, relevance threshold 0.60,
embeddings `BAAI/bge-small-en-v1.5`.

| Metric | Result | Target |
|---|---|---|
| Retrieval hit rate | 21/22 (0.95) | 0.85 |
| Citation correctness | 4/22 (0.18) | 0.90 |
| Refusal accuracy | 0/3 | 0.90 |
| Answerable questions not refused | 22/22 | |
| Conflicts flagged | 3/4 | All |
| Fact recall | 6/35 (0.17) | |

Retrieval finds the right document, but the answer leads with the wrong
passage, and nothing is ever refused.

### Failure 1: title-only chunks lead almost every answer

The chunker puts everything before the first numbered heading into an
"opening" chunk. In these documents that is only the title and date, for
example `Residensi Meranti Facility Rules Date: 2024-03-01`. Every question
names its building, so this short chunk is close to every question in
embedding space and outscores the passage with the rule in it.

In 16 of the 22 answerable questions, source [1] was an opening chunk. In
2 more it was the "1. Purpose" section, which is also generic.

Example, Q01: "What are the swimming pool opening hours at Residensi
Meranti?" The right passage, `mer-facility-rules.pdf, 1. Swimming pool`, was
retrieved but came fourth. The answer led with the title of the same file:

```
Residensi Meranti Facility Rules Date: 2024-03-01 [1]

Sources:
[1] mer-facility-rules.pdf, opening, page 1, dated 2024-03-01
...
[4] mer-facility-rules.pdf, 1. Swimming pool, page 1, dated 2024-03-01
```

The same chunks pushed the one missed document out of the top 5: for Q05,
the monthly maintenance charge, `mer-agm-2025.pdf, 5. Budget` was not
retrieved because four generic chunks ranked above it: three titles and
the "1. Purpose" section of the house rules.

### Failure 2: no question is ever refused

The refusal rule is "no chunk scores above 0.60". The title chunks score
above 0.60 for any question that names a building, so the rule never fires.
Q20, "Who is the current chairperson of the Meranti committee?", should be
refused. Instead the answer led with the title of the 2025 AGM minutes.
The threshold was chosen from a few questions tried by hand (see
`rag/answer.py`), and this eval shows it does not hold.

### What worked

- Three of four conflict questions were flagged. When the newer AGM minutes
  and the older rules score close together, the recency ordering puts the
  minutes first and marks the older rules as possibly superseded.
- Q19 failed because source [1] was "1. Purpose" of the house rules, not
  the parking section, not because the conflict logic was wrong.

## Next change

One change, then re-run: stop indexing the title as its own chunk, and put
the document title at the start of every section chunk instead. Each chunk
then carries its building and document, and no chunk is title only.
Expected effect: citation correctness and refusal accuracy go up, and the
retrieval hit rate stays the same or improves.
