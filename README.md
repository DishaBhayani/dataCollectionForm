# ChatBoy: Social Discernment Test

An early, story-based test for the Feminine Intelligence Agency (FIA). Users read a short fictional relationship story, predict what happens next, highlight the details that support their view, explain why they matter, review their answers, and submit. When the scoring service is available, they then see feedback on their reading.

Built by three student teams for ITC6980 (Northeastern University, Fall 2026), sponsored by Lauren Nignon at FIA.

| Team | Part |
|---|---|
| **Team 1** | The study page and results screen, response collection, user testing (this repository) |
| **Team 2** | Scoring and analysis (`chatboy_pipeline/`) |
| **Team 3** | The stories and reference clues (`scenarios.json`, and the full corpus in `chatboy_pipeline/data/`) |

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

### Version history

| Build | What changed |
|---|---|
| V13 | Two-question prototype (prediction, then highlight and explain). |
| V14 | Next step after selecting text made explicit; step indicator; add more highlights. |
| V14.1 / V14.2 | Choice shown beside the selection; V14.2 adapts to phones with a bottom panel. |
| V14.1.1 / V14.2.1 | Consent wording edits and a thank-you card. |
| V14.1.1-test / -final | Live scoring, results screen, review decision. |
| **V15** | Review step inside one card, tappable answer cards, reworded "Before you submit". |

## Adding a story

Stories live in `scenarios.json`. Each story has:

- `id`, for example `"S-002"`
- `paragraphs`, a list of the story's paragraphs
- `clues`, a list of objects with `id`, `quote` (text that appears in the story), `group` and `tip`

Open a story with a link parameter: `.../versions/V15.html?s=S-002`. With no parameter, the page uses `"default"` from the file. Keep story ids the same as the ids used in the scoring service, and check each clue `quote` matches the story text exactly.

## Setting up your own copy

1. **Host the page** over HTTPS (for example GitHub Pages). Keep the folder structure, so `scenarios.json` sits next to `index.html`.
2. **Collection script.** In a Google Sheet, open Extensions > Apps Script, paste `Code_two_question.gs`, and deploy it as a web app (see the comments at the top of the file). Redeploy as a *new version* after any change; saving alone does not update the live script.
3. **Scoring service.** Follow `chatboy_pipeline/README.md`. The live scoring script is a separate Apps Script project that needs an API key stored in its script properties. Never put keys in the page or in this repository.
4. **Point the page at your services.** In `versions/V15.html`, set `SHEET_ENDPOINT` and `SCORE_ENDPOINT`. The current values belong to the student team's accounts and will not be yours.
5. **Test with a staging Sheet** and dummy answers before collecting anything real.

## Known issues

- At least one highlight is required, so a user who finds nothing to mark cannot continue.
- The name field (first name and last initial) is required. Names and voice notes can identify a person.
- The introduction still raises "what is this for?" questions. Wording needs review with FIA.
- No save-and-resume. A refresh loses unfinished answers.
- "About ten minutes" is advertised but untested.
- Scoring accuracy and long-term learning have not been evaluated.

## Ownership after the course

FIA needs to name owners for: this repository and hosting, the Google Workspace account that holds the Sheet and Drive audio, the scoring service, and research-data retention and deletion. Until then, the endpoints above remain with the student team.

## Privacy

Do not commit response exports, recordings, participant names, or API keys to this repository. Deleting a Sheet row does not delete its audio file in Drive.
