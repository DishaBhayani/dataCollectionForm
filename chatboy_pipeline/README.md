# ChatBoy scoring pipeline (Team 2)

Reads the answer key (scenario + Golden Snippets) and real survey responses, asks a scorer which
snippets each answer refers to, checks that reply against the key, and produces the numbers the
project needs: **Caught**, **Invented**, a **weighted detection score**, and a **Layer B reasoning
score**.

This is the complete, current state of the project: the original pipeline plus the snippet
weighting system and the V13 prototype data loader, both built and tested from inside it.

## What is in here

| Path | What it is |
|---|---|
| `data/scenarios.csv` | Team 3's full scenario corpus (142 scenarios). Confirmed identical to the file Lauren sent directly. |
| `data/scenario_snippets.csv` | Team 3's full Golden Snippets corpus (3,090 snippets). Same confirmation as above. |
| `data/Responses_Reshaped_for_Notion.csv` | The 88 responses from the retired 4-group, 11-question Google Form round. Legacy -- not the active data source. |
| `data/v13_batch_2026-11-04.json` | The active data source. 8 real responses from the live V13 two-question prototype (Nov 4-8 batch). |
| `data/notion_responses.csv`, `data/notion_test_versions.csv` | Hand-exported snapshots of the Notion workspace, for the `export` source mode. |
| `src/data.py` | Loads the answer key, computes snippet weights, and loads responses from any of the four source formats. |
| `src/validate.py` | Turns a scorer's raw reply into Caught / Invented / reasoning score, plus the weighted detection score. |
| `src/notion_export.py` | Reads Notion tables you exported by hand (no Notion permissions needed). |
| `src/notion_source.py` | Reads Notion live through its API (needs a read-only integration token). |
| `src/llm.py` | Anthropic and OpenAI adapters, plus two offline mocks for testing the pipeline without an API key. |
| `src/versions.py` | Scorer versions: hashing, locking, refusing to run on an edited locked version. |
| `src/run.py` | The command line: `prepare`, `template`, `score`, `evaluate`. |
| `prompts/` | The V1 scorer's four prompt files (detection and reasoning, system and user). |
| `scorer_versions/` | `V1.json` (the real Claude Sonnet 5.5 scorer), `MOCK.json` / `MOCK-NOISY.json` (offline, for testing the pipeline itself). |
| `questions.json` | Wording for every question code, old and new, including `V13Q1` and `V13Q2`. |
| `tests/` | 43 tests, all offline, no API key needed. |

## Set up (from scratch, in your own folder)

```bash
# 1. Put all the files below into a folder, keeping this exact structure.
# 2. From inside that folder:
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...        # only needed to run the real "V1" scorer
python -m unittest discover -s tests -t .      # should print: Ran 43 tests ... OK
```

## Run it

```bash
# Check the key and the data before scoring anything
python -m src.run prepare  --scenario S-001 --source v13json

# Blank benchmark sheet for a human to annotate, BEFORE seeing any scorer output
python -m src.run template --scenario S-001 --source v13json --n 8

# Offline dry run (free, no API key, proves the pipeline runs end to end)
python -m src.run score    --version MOCK --scenario S-001 --source v13json --repeats 3

# The real scorer (needs ANTHROPIC_API_KEY set)
python -m src.run score    --version V1   --scenario S-001 --source v13json --repeats 3

# Compare the real scorer against your hand annotation
python -m src.run evaluate --run runs/<folder> --benchmark benchmark_annotated.csv
```

Each `score` run creates `runs/<version>_<time>/` with:
- `results.csv` -- one row per response: Caught, Invented, weighted score, band, reasoning score
- `raw.jsonl` -- every raw model reply, for audit
- `run_meta.json` -- the exact prompts, model, and settings used for that run
- `notion_scores.csv` -- ready to import into the Notion Scores table

## The two layers

- **Layer A, detection** (`Q1, Q2, Q3, Q4, Q7, Q10` from the old 11-question set, plus `V13Q2`
  from the live prototype): which Golden Snippets did the answer refer to? Output: Caught,
  Invented, and the weighted score (below).
- **Layer B, judgement** (`Q5, Q6, Q8, Q9, Q13` from the old set, plus `V13Q1`): a 0-to-4
  reasoning score (states a conclusion, cites evidence, considers an alternative, says what
  would change its mind). A criterion only counts if the scorer quotes exact words from the
  answer that prove it.

`V13Q1` is the live prototype's relationship-prediction question, scored as judgement.
`V13Q2` is the live prototype's highlight-and-explain task, scored as detection -- every
highlight and its explanation is joined into one block of text before scoring, exactly like
every other detection question.

## The weighted detection score (Measurement Decision, approved)

Not every Golden Snippet is equally diagnostic of discernment. A snippet's **weight** is the
number of its signal tags that are not purely contextual:

| Real signal tags (excluding "Cultural/Demographic Information") | Weight |
|---|---|
| 0 (only tagged Cultural/Demographic Information) | **0** -- excluded from scoring entirely |
| Exactly 1 | **1** |
| 2 or more | **2** -- a compound, more clearly diagnostic signal |

For S-001 this gives 3 snippets at weight 0, 10 at weight 1, 10 at weight 2, for a
**max weighted score of 30** (not 23). The weighted score is reported as a percentage and a
band:

| Band | Weighted score |
|---|---|
| Missed | 0-20% |
| Partial | 21-50% |
| Solid | 51-80% |
| Strong | 81-100% |

A per-category breakdown (Caught vs. total, by signal type) is also available from
`validate.weighted_detection_score()`, for testing whether someone is strong in one sub-skill
(e.g. noticing power imbalance) but weak in another (e.g. empathy for the narrator).

This rule is derived automatically from Team 3's existing `kind_of_signal` tagging -- it needed
no new manual annotation pass. It has not yet been checked against real human judgment; that
happens in the sorting session (see "Suggested order of work" below).

## How it follows the workspace rules

- **Invented first.** The summary prints it before anything else. Invented = IDs the scorer
  claimed that are not in the key (including IDs from another scenario). The scorer may only
  return IDs that exist.
- **Evidence check.** The scorer must copy exact words from the answer for every snippet or
  reasoning criterion it claims. Claims whose words are not in the answer are counted
  separately (`unsupported_evidence`), and a reasoning criterion without a findable quote is
  not counted at all.
- **Versions are immutable.** A version is its config plus its prompt files, hashed. After a
  run it is locked; editing anything and running again raises an error. Make `V2.json` and new
  prompt files instead of editing `V1`. Verified directly: tampering with a locked prompt file
  and re-running correctly raises `RuntimeError`.
- **Repeat runs.** `--repeats 3` or more sets "Repeat run matched". If it is below 100%, fix
  that before trusting any other number.
- **Development and Validation.** Responses marked Validation are skipped unless you pass
  `--allow-validation`. Use that flag only for the final run.
- **Read before you look.** `template` writes a blank benchmark sheet with no scorer output in
  it. Annotate it first, then run `evaluate`.

## The four response sources

| `--source` | Where responses come from |
|---|---|
| `csv` (default) | `data/Responses_Reshaped_for_Notion.csv` -- the legacy 88-response batch |
| `v13json` | `data/v13_batch_2026-11-04.json` -- the active data source |
| `export` | CSVs you export from Notion by hand -- needs no Notion permissions |
| `notion` | Live Notion API -- needs a read-only integration token |

### Using the V13 prototype data (the active path)

```bash
python -m src.run prepare --scenario S-001 --source v13json
python -m src.run score --version MOCK --scenario S-001 --source v13json --repeats 3
```

To add a new batch Lauren sends later: build a new JSON file in the same shape as
`data/v13_batch_2026-11-04.json` (a list of `{code, name, timestamp, q1, highlights: [{quote,
explanation}, ...]}` records) and pass `--v13-json path/to/new_batch.json`.

### Using your Notion data without any Notion permissions

Export the two tables by hand: open the table -> `...` menu -> **Export** -> format
**Markdown & CSV**, "Include subpages" OFF -> unzip -> copy the `.csv` to `data/`. Then:

```bash
python -m src.run prepare --scenario S-001 --source export
```

It keeps rows whose **Response** title starts with `--id-prefix` (default `S-002`, to match the
legacy Notion rows). Each row's question is worked out from the linked Test Version's question
text, so that table must hold the final wording. Rows with no text, no Test version, two Test
versions, or an unrecognised question are skipped and listed. Use
`--only-source "Real user"` to leave out rows written by the team.

### Reading responses straight from Notion's API (read only, needs a token)

1. notion.so/my-integrations -> New integration -> copy the secret.
2. Open the Responses database in Notion -> `...` -> Connections -> add your integration. Same
   for Test Versions.
3. Copy each database ID from its URL (the 32 characters before the `?`).
4. Set `NOTION_TOKEN`, `NOTION_RESPONSES_DB`, `NOTION_TEST_VERSIONS_DB` in your shell.
5. Run with `--source notion`.

It never writes to Notion. Scores still go out as `notion_scores.csv` for you to import.

## Before you trust any number

1. **Scenario ID.** The Ryan scenario is `S-001` in `scenarios.csv` -- confirmed directly against
   the file Lauren sent, cell for cell identical to Team 3's original. The legacy 88-response
   CSV labels those same responses `S-002` (a different scenario, an Alex story set in Atlanta)
   because of historical mislabeling in Notion, not a data error -- the runner warns about this
   automatically whenever `csv` or `export` source mode is used. The V13 data does not have this
   problem; it is tagged directly with the real scenario ID.
2. **Context-only snippets are now handled by weighting, not by a judgment call per run.** The
   3 purely-contextual S-001 snippets (Mumbai, kurtis, community meet-up) get weight 0
   automatically and never contribute to the score.
3. **Layer B is still largely untested.** The reasoning key is a draft. The offline MOCK
   scorer's reasoning heuristic is crude (it looks for words like "however" and literal
   quotation marks) and visibly fails on casual prediction text like the V13Q1 answers -- a low
   MOCK reasoning score is not evidence of anything. Only the real V1 scorer's reasoning output
   should be trusted, and only after being checked against human annotation.
4. **The mock scorers are not evidence of score quality.** They only prove the code runs.
   `MOCK` is a word-overlap matcher -- a floor to beat, not a baseline to trust.
5. **Q1-style detection scores and reasoning scores are not the same scale.** Never compare a
   Caught or weighted-score number with a reasoning score.
6. **A scorer that sees insight which is not there does more damage than one that misses
   things.** Read `invented_ids` and `unsupported_evidence` for every real run before anything
   else.

## Suggested order of work

1. Run `template --scenario S-001 --source v13json --n 8` for the real V13 batch.
2. Annotate it by hand (blind to scorer output), spread across however the responses actually
   range from thin to rich.
3. `score --version V1 --source v13json --repeats 3` once `ANTHROPIC_API_KEY` is set.
4. `evaluate` against the annotated benchmark. Record the run in Scorer Versions and Scores in
   Notion.
5. Bring the comparison into the scheduled sorting session with the sponsor. Resolve
   disagreements, log them as Measurement Decisions.
6. Change something about the scorer? Make a new version file. Never edit `V1`.
