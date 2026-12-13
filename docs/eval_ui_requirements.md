# Evaluation UI requirements

## Purpose

The UI exists to review retrieval labels and failures, compare variants, and
approve equivalent gold passages. It is not a production retrieval interface
and must not decide labels automatically.

## Question view

For every pilot question, show:

- question ID, text and language;
- question type;
- ticker filter;
- `as_of_date` and its Europe/Paris end-of-day meaning;
- gold status (`reviewed: false` until a reviewer approves it);
- every gold passage with:
  - document ID and filing/record ID;
  - language;
  - page or section/part locator;
  - first 200 characters;
  - full source URL;
  - link to the full source document;
  - PDF page anchor where the source is a PDF and the page is known;
- exact and equivalent duplicate indicators.

## Variant comparison

Show separate columns or selectable tabs for:

- BM25;
- dense small;
- dense large;
- hybrid small;
- hybrid large.

Each result row must show:

- document ID;
- page or section;
- language;
- full source URL;
- score;
- BM25 rank;
- dense rank;
- RRF rank and RRF score;
- first 200 characters;
- whether the corpus used for that variant was the same corpus;
- corpus description and chunking version.

The UI must clearly state that the existing small/full-corpus and large/541-text
comparison is provisional and invalid for model selection.

## Equivalent answers

Allow a reviewer to mark a returned chunk as:

- exact gold;
- equivalent valid answer;
- same passage in an FR/EN twin document;
- duplicate attachment;
- same filing, same page;
- same content hash;
- not equivalent.

Preserve the original gold and never edit `pilot_questions.jsonl` in the UI.
Write equivalent-gold proposals separately and set `reviewed: false`.

The UI must handle:

- FR/EN twin documents as equivalent only when their passages contain the same
  answer and the reviewer confirms the equivalence;
- duplicate attachment filings as aliases, not as independent gold labels;
- multi-chunk answers that require separate gold passages;
- pages or sections whose text is split across passages.

## Verdict and audit trail

Store verdicts append-only. A verdict record must include:

- question ID;
- reviewer name or stable ID;
- UTC timestamp;
- verdict:
  - `label wrong`;
  - `other passage also valid`;
  - `system failure`;
  - `unclear`;
- optional justification;
- variant that motivated the review;
- proposed equivalent gold IDs;
- evidence links/opened source IDs.

Never overwrite prior verdicts. Show the latest verdict while retaining history.

## Abstention review

For the four empty-gold questions, show:

- top score for every variant;
- BM25 and dense ranks;
- candidate source/link/snippet;
- whether the question can be answered by the corpus;
- suggested abstention threshold metrics;
- an explicit requirement that threshold proposals are not implemented until
  label review is complete.

## Filters

Provide filters for:

- failing versus passing in the default hybrid variant;
- unreviewed/reviewed questions;
- language;
- question type;
- ticker;
- date-bound cases;
- absent gold;
- equivalent-answer candidates;
- verdict type.

## Search

Provide a chunk search box that supports:

- free-text query;
- ticker;
- document type;
- as-of date;
- mode: BM25, dense or hybrid;
- include-untagged-news option;
- result limit;
- per-path rank and source link.

Search filters must be applied before ranking and must use the inclusive
Europe/Paris end-of-day rule.

## Corpus comparison

Display:

- corpus name and chunk count;
- source types;
- chunker version;
- model ID and dimensions;
- embedding run timestamp;
- embedding cache key;
- API-reported token count and cost;
- whether each variant ran on the same corpus.
