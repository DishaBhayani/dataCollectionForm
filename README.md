# ChatBoy: Social Discernment Test

An early, story-based test for the Feminine Intelligence Agency (FIA). Users read a short fictional relationship story, predict what happens next, highlight the details that support their view, explain why they matter, review their answers, and submit. When the scoring service is available, they then see feedback on their reading.

Built by three student teams for ITC6980 (Northeastern University, Fall 2026), sponsored by Lauren Nignon at FIA.

**Live final version (V15):** https://dishabhayani.github.io/dataCollectionForm/versions/V15.html

For the full report, user manual and sponsor setup steps, see *Final Project Documentation and User Manual* (PDF). Section 9 covers setup and handover.

## How the parts connect

1. The user opens the page (`index.html` forwards to `versions/V15.html`).
2. On submit, the page sends the response to a **collection script** (Google Apps Script) that writes it to a Google Sheet and stores voice notes in Google Drive.
3. The page then sends the answer to a **scoring service** built by Team 2, which returns the ratings.
4. `versions/results.js` shows the ratings and the clue-by-clue view.

Saving and scoring are separate. If scoring fails, the response is still saved.

## What is in this repository

| Path | What it is |
|---|---|
| `index.html` | Entry point. Forwards visitors to the live version and keeps the `?s=` story link. Change `LIVE_VERSION` to switch versions. |
| `versions/V15.html` | The final page. A single file: HTML, CSS and JavaScript. |
| `versions/results.js`, `results.css` | The results screen. Must stay next to the version page. |
| `scenarios.json` | The stories and their clues. See "Adding a story". |
| `Code_two_question.gs` | The collection script. Writes one row per response and one row per highlight. |
| `chatboy_pipeline/` | Team 2's scoring pipeline. Has its own README. |
| `versions/V13.html` to `V14.2.1.html` | Earlier builds, kept for reference. Not for new data collection. |

## Adding a story (for the next cohort)

A new story has to go in **two places**: the page needs the text, and the scoring service needs the answer key. If the key is missing, the response is still saved, but the user sees no scores (the scorer replies "No scoring key for scenario ...").

**1. The page: `scenarios.json` (top of this repository)**

Each story has:

- `id`, for example `"S-003"`
- `paragraphs`, a list of the story's paragraphs
- `clues`, a list of objects with `id`, `quote` (text that appears in the story), `group` and `tip`

Open a story with a link parameter: `.../versions/V15.html?s=S-003`. With no parameter, the page uses `"default"` from the file. Check that each clue `quote` matches the story text exactly.

**2. The scoring key: `chatboy_pipeline/data/`**

1. Add the story to `scenarios.csv` and its reference clues to `scenario_snippets.csv`.
2. From the `chatboy_pipeline` folder, run `python build_apps_script_keys.py S-003=S-003` (page id = id in the CSV; they can differ). It stops with an error if the key does not match the page text.
3. Copy the regenerated `ScoringKeys.gs` into the scoring Apps Script project and redeploy as a new version (see below).

Add the key for every story that is live. Re-run the script with all pairs, for example `S-002=S-001 S-003=S-003`, because it rewrites the whole file.

## Where FIA puts its own resources

Nothing below is stored in this repository. The values that were in the page belonged to the student team's accounts and must be replaced.

| Resource | Where it goes |
|---|---|
| **Google Sheet** (responses) | Create a Sheet in an FIA Google account. Open Extensions > Apps Script, paste `Code_two_question.gs`, and deploy as a web app. The tabs "Two-question responses" and "Q2 highlights" are created automatically. |
| **Collection URL** | Copy the web app `/exec` URL into `SHEET_ENDPOINT` in `versions/V15.html` (around line 822). |
| **Drive folder for voice notes** | Created automatically in the Drive of the account that runs the collection script, named "Scenario study voice notes", and linked from each Sheet row. To use an existing folder, open the script's Project Settings > Script properties and set `VOICE_FOLDER_ID` to that folder's id (the last part of its Drive URL). |
| **Scoring script** | A second, separate Apps Script project at script.google.com. Paste `Code_scoring.gs` and `ScoringKeys.gs`, and deploy as a web app. |
| **Scoring URL** | Copy that `/exec` URL into `SCORE_ENDPOINT` in `versions/V15.html` (around line 823). |
| **Gemini API key** | In the scoring project: Project Settings > Script properties > add `GEMINI_API_KEY` (free key from aistudio.google.com/apikey). Optional: `GEMINI_MODEL`, `MAX_PER_DAY`. To run the Python pipeline offline, set the same name as an environment variable (see `chatboy_pipeline/README.md`). |

After any later code change in either Apps Script project, use Deploy > Manage deployments > pencil > Version: New version > Deploy. Saving alone does not update the live script. Test with a staging Sheet and dummy answers before collecting real data, and host the page over HTTPS (for example GitHub Pages) with `scenarios.json` kept next to `index.html`.

## Handover checklist (what FIA must replace)

These are the only places that tie the project to the student team's accounts. Each is marked with `FIA_..._GOES_HERE` in the code or listed here.

| # | What | Where | Replace with |
|---|---|---|---|
| 1 | **Collection URL** | `versions/V15.html`, `SHEET_ENDPOINT` (search for `FIA_SHEET_SCRIPT_URL_GOES_HERE`) | The `/exec` URL from the collection script deployed on FIA's own Google Sheet |
| 2 | **Scoring URL** | `versions/V15.html`, `SCORE_ENDPOINT` (search for `FIA_SCORING_SCRIPT_URL_GOES_HERE`) | The `/exec` URL from the scoring script deployed in FIA's own Apps Script project |
| 3 | **Gemini API key** | Not in the code. Scoring project > Project Settings > Script properties > `GEMINI_API_KEY` | A key created by FIA at aistudio.google.com/apikey. The student team's key must be deleted there once FIA's is working. |
| 4 | **Voice-note folder** | Created in FIA's Drive by the collection script (or set `VOICE_FOLDER_ID` in its Script properties) | FIA's own folder |
| 5 | **Page address** | The "Live final version" link at the top of this README | The new address once the repository is hosted under FIA's GitHub account |
| 6 | **Older builds** | `versions/V13.html` to `V14.2.1.html` | Their endpoints are already blank, so they do not save anything. Reference only, not for collection. |

The `.gs` files contain no account details. They save to whichever Sheet and Drive they are deployed from, so copying them into FIA's accounts is enough.

Order of work: FIA creates its Sheet, scripts and key, then updates the two URLs, then tests with dummy answers, and only then does the student team delete its own Sheet, Drive folder, scripts and key. Deleting first stops the live page from saving.

## Ownership after the course

FIA needs to name owners for: this repository and hosting, the Google Workspace account that holds the Sheet and Drive audio, the scoring service, and research-data retention and deletion.

## Privacy

Do not commit response exports, recordings, participant names, or API keys to this repository. Deleting a Sheet row does not delete its audio file in Drive.
