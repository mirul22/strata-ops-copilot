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

## Run 2: title folded into each chunk

Run on 14 Dec 2026 with the same questions and settings. One change in
`rag/chunk.py`: the title and date are no longer a chunk of their own.
Every chunk starts with them instead, for example
`Residensi Meranti Facility Rules Date: 2024-03-01 1. Swimming pool ...`.
The AGM minutes keep their opening chunk, because it has real text about
the meeting. The index went from 90 chunks to 82.

### Before and after

| Metric | Baseline | Title in chunks | Target |
|---|---|---|---|
| Retrieval hit rate | 21/22 (0.95) | 22/22 (1.00) | 0.85 |
| Citation correctness | 4/22 (0.18) | 17/22 (0.77) | 0.90 |
| Refusal accuracy | 0/3 | 0/3 | 0.90 |
| Answerable questions not refused | 22/22 | 22/22 | |
| Conflicts flagged | 3/4 | 4/4 | All |
| Fact recall | 6/35 (0.17) | 25/35 (0.71) | |

Citation correctness went from 0.18 to 0.77 and fact recall from 0.17 to
0.71. Retrieval now finds the expected document for every answerable
question, including Q05, which the title chunks had pushed out. Q19, the
visitor parking conflict, now leads with the parking section and passes.

### What still fails

**Retrieval is no longer the problem.** In every remaining failure the
right passage is in the top 5. The problem is which passage leads the
answer, and whether to answer at all.

1. **The newer document leads even when it does not hold the fact asked
   for (Q02, Q09, Q12).** When two chunks on the same topic score close
   together, the answer puts the newer one first. That is right for a rule
   the AGM changed, and wrong when the two documents cover different facts
   on the same topic. Q02 asks for the renovation deposit, which is only in
   the house rules, but the answer led with the newer AGM item on
   renovation hours. Q09 and Q12 mix up the house rules section on
   maintenance charges with the AGM budget item.
2. **Refusals still never fire (Q20, Q21, Q22).** With the title chunks
   gone, the top chunk for an unanswerable question is now on the right
   topic but does not contain the answer. Q20 asks who the committee
   chairperson is, and the top chunk is the AGM item "6. Committee", which
   says only that a committee was elected. A similarity threshold cannot
   tell "on topic" from "answers the question".
3. **The scanned by-laws still lose to clean documents (Q23, Q25).** The
   bad text layer in `ser-by-laws.pdf` (for example `parce1`, `app1y`)
   lowers its scores, so the clean house rules lead. Q24 now passes.

Failures 1 and 2 need something that reads the passages, not a better
ranking. That is what the LLM answer step does: it answers only from the
retrieved passages and says when they do not contain the answer.

## Run 3: LLM answers (gpt-4o-mini)

Run on 14 Dec 2026, same retrieval as run 2 (k = 5, threshold 0.60).
`python -m eval.run --label llm-gpt-4o-mini --answer llm`. The passages
that pass the threshold go to the model, newest first, with IC numbers and
phone numbers redacted. The model must answer only from them, cite each
claim, and reply "I could not find this in the documents." when they do not
hold the answer. An answer that cites a passage it was not given is
rejected.

### Before and after

| Metric | Run 2: extract | Run 3: LLM | Target |
|---|---|---|---|
| Retrieval hit rate | 22/22 (1.00) | 22/22 (1.00) | 0.85 |
| Citation correctness | 17/22 (0.77) | 20/22 (0.91) | 0.90 |
| Refusal accuracy | 0/3 | 3/3 | 0.90 |
| Answerable questions not refused | 22/22 | 21/22 | |
| Conflicts flagged | 4/4 | 3/4 | All |
| Answers rejected by the citation check | | 0/25 | |
| Fact recall | 25/35 (0.71) | 27/35 (0.77) | |

Cost and speed for the 25 questions: 15,117 input tokens and 647 output
tokens, about USD 0.003 in total at gpt-4o-mini list prices. Median latency
per answer was 1.2 seconds, the slowest 2.5 seconds.

The model fixed the two answer problems from run 2. All three
unanswerable questions are now refused, and Q02, Q09 and Q12 now cite the
document that holds the fact, not just the newest one on the topic. Two of
the three scanned-document questions (Q23, Q25) also pass now: the model
reads through the garbled text that ranked them low.

### Retrieval failures and answer failures

Every failure in this run is an answer failure. The expected document was
retrieved for all 22 answerable questions.

| Question | What happened |
|---|---|
| Q16, conflict | "Can I renovate on Sunday?" The answer is right: no, from the 2025 AGM. But it cites only the AGM and does not mention that the house rules still allow Sunday work, so the conflict is not shown to staff. The prompt asks for both; the model gave one. |
| Q24, scanned by-laws | "Can I have a barbecue in the Seroja rooftop garden?" The model refused. The passage says open flames are not allowed, but in the scanned text the words are garbled, and the model would not answer from it. |
| Q05, direct | The answer is right (RM 280) and cites both AGMs, but cites the 2024 minutes first. The scorer counts source [1] only, so this fails on order, not on content. |

Fact recall is lower than citation correctness because the model answers
what was asked, not every fact in the expected list. For example, Q01 asks
for pool hours and the answer leaves out the monthly cleaning day. This is
the scorer being strict, not a wrong answer.

## Next change

- Conflicts: make the "give both and say which is newer" rule harder to
  skip, for example by asking for a separate line when passages disagree,
  then re-run the four conflict questions.
- Scorer: count a citation as correct when the expected document is cited
  anywhere, and keep the source [1] rule as a stricter second number.
- Scanned documents: record extraction quality per document in the
  data-quality report, so a garbled file is flagged before it reaches the
  model.
- Grow the eval set to 40 with prompt-injection and role questions.
