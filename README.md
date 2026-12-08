# site-concierge

An assistant for a small-business website that answers visitors from the business's own pages, links the
page each answer came from, and says so plainly when the site does not have the answer. When it can't
answer, it offers to take the visitor's name and email and stores them as a lead together with the
question, so the owner gets a follow-up opportunity and a list of topics the site should cover.

You point it at a website (or a folder of PDFs and Markdown files), paste one `<script>` line into the
site, and you have a chat widget plus an admin page with conversations, unanswered questions, leads and a
CSV export. It runs with no LLM and no API key; a local model or Claude can be switched on for more
natural wording.

![Widget open on the demo site, two cited answers](docs/demo-widget.png)

## Quickstart

```bash
uv sync
cp .env.example .env          # set ADMIN_TOKEN
uv run concierge demo         # indexes the fictional demo site and serves it on :8000
```

Open <http://127.0.0.1:8000/demo-site/> (the widget is the button at the bottom right) and
<http://127.0.0.1:8000/admin> (sign in with `ADMIN_TOKEN`). On Windows `./run.ps1`, elsewhere `./run.sh`,
do the same thing. The first start downloads three small ONNX models (about 230 MB) into `data/models`.

For a real site:

```bash
uv run concierge crawl https://example-bakery.com --site bakery --name "Example Bakery" --max-pages 60 \
    --suggest "What are your opening hours?" --suggest "Do you do custom cakes?"
uv run concierge ingest ./handbook --site bakery --append      # optional: .md .txt .pdf .html files
uv run concierge serve
```

## Embed it

One line, before `</body>`. `data-site` is the name you gave `--site`:

```html
<script src="https://assistant.example.com/widget.js" data-site="bakery" defer></script>
```

| Platform | Where it goes |
|---|---|
| WordPress | Appearance, Theme File Editor, `footer.php` before `</body>`; or a header/footer scripts plugin; or a Custom HTML block in a site-wide footer |
| Shopify | Online Store, Themes, Edit code, `layout/theme.liquid`, just before `</body>` |
| Wix | Settings, Custom Code, Add Code, paste, place in "Body - end", apply to all pages (needs a paid plan with a connected domain) |
| Anything else | Any template that is rendered on every page |

Serve the assistant over HTTPS if the website is HTTPS (browsers block mixed content) and set
`PUBLIC_BASE_URL` and `ALLOWED_ORIGINS` in `.env` to match. Optional attributes: `data-position="left"`,
`data-accent="#1E3C6E"`, `data-label="Ask us"`, `data-open="true"`, `data-stream="false"`.

The widget is vanilla JS in a Shadow DOM, so the host page's CSS cannot restyle it and it adds no global
styles. It is keyboard accessible (focus moves into the panel on open, Tab stays inside it, Escape closes
and returns focus, answers are announced through an `aria-live` log) and goes full screen under 520 px.

## What it does

- **Crawl.** `concierge crawl URL` stays on the same domain, obeys `robots.txt` (including `Crawl-delay`
  and `noindex` pages), reads `sitemap.xml`, rate-limits itself, caps the page count, and turns each page
  into chunks that carry the URL and the heading path (for example `Prices > Fillings`). Navigation, footers,
  forms and scripts are dropped; `data-concierge="ignore"` hides anything else. Local `.md`, `.txt`, `.pdf`
  and `.html` files go through the same chunker.
- **Retrieve.** BM25 plus a small CPU embedding model (`BAAI/bge-small-en-v1.5`, ONNX through fastembed),
  combined with reciprocal rank fusion. The index lives in one SQLite file.
- **Decide whether to answer.** A cross-encoder (`ms-marco-MiniLM-L-6-v2`) plus embedding similarity plus
  IDF-weighted keyword coverage feed a small logistic gate. Below the line the assistant refuses, shows the
  lead form, and logs the question as unanswered. Details below.
- **Answer.** Three backends behind one interface, always with source links:

| Backend | Needs | Behaviour |
|---|---|---|
| `extractive` (default) | nothing | Picks the best sentences from the retrieved chunks and quotes them with `[n]` citations. No generation, so it cannot invent anything; wording can be terse. |
| `local` | a llama.cpp server (`scripts/llama.sh`), tested with Qwen2.5-1.5B-Instruct Q4_K_M | Streams a short answer written only from the numbered passages; `NO_ANSWER` becomes a refusal. |
| `anthropic` | `ANTHROPIC_API_KEY` | Same prompt, streamed from `claude-sonnet-5-5` over the Messages API. |

  If an LLM backend is unreachable or has no key, the answer falls back to `extractive` instead of failing
  the visitor. Select with `CONCIERGE_BACKEND` in `.env`.
- **Admin** (`/admin`, token from `.env`): overview, conversations with their sources, an unanswered list
  grouped by question and counted (a to-do list of pages to write), leads table with CSV export (cells are
  protected against spreadsheet formula injection), and a re-crawl button.
- **Abuse limits:** per-IP rate limit on chat and lead endpoints, 500 character questions, honeypot field
  on the lead form, all widget text rendered with `textContent`.

![Admin: unanswered questions](docs/admin-unanswered.png)

More screenshots: [overview](docs/admin.png), [leads](docs/admin-leads.png), [the demo site](docs/demo-site.png).

## The demo site

`demo_site/` is "Harbor Dental Studio", a fictional practice with nine static pages (services, prices,
hours and location, insurance, team, FAQ, policies, contact, home). It is generated by
`scripts/build_demo.py`, served at `/demo-site`, and has the widget embedded. Its contact details use
reserved fictional values (`555-01xx`, `.example` domains) and every page footer says it is fictional.

## Evaluation

Five question files, all written against the demo site (`eval/*.json`). Every file has answerable questions
(with a gold page and one or more key facts, any of which counts) and unanswerable or off-topic ones.

```bash
uv run python scripts/eval.py --backend extractive --questions eval/questions.json
uv run python scripts/eval.py --backend extractive --questions eval/holdout.json
uv run python scripts/eval.py --backend extractive --questions eval/blind.json
# local backend (starts and stops llama-server itself; needs LLAMA_SERVER_BIN and LLAMA_MODEL in .env)
uv run python scripts/eval.py --backend local --spawn-llama --questions eval/blind.json
# anthropic backend: needs ANTHROPIC_API_KEY (not run for this README, see below)
```

Results are written to `eval/results_<set>_<backend>.json` (per-question answers included). Latency is
`Engine.answer` in-process (retrieval, gate and answering; no HTTP), after one warm-up question, on a
laptop CPU and an RTX 3060 Laptop GPU that other jobs were also using. "Fact" means a key-fact string
appears in the answer; paraphrases that are correct but use other words count as misses.

**Which numbers to trust.** The three sets are not equally honest:

- `questions.json` (42 answerable, 16 unanswerable) was written first and I tuned against it: chunking,
  sentence selection and the refusal gate were all adjusted while looking at its failures. In-sample.
- `holdout.json` (16 + 10) was written to be a clean test, run once, and it exposed overfitting (37 % false
  refusals at first). I then fitted the gate on `questions.json` and `holdout.json` together, so it is
  in-sample too.
- `blind.json` (16 + 10) was written after the gate was frozen and run once. This was the out-of-sample row
  for gate v1. I looked at its failures afterwards while building gate v2, so v2 numbers on it are monitored,
  not clean.
- `dev2.json` (30 + 40) was written for developing gate v2 and is part of its fit. In-sample.
- `final_test.json` (30 + 30) was written and hashed (`final_test.sha256`) before any gate v2 code existed.
  It was never used for tuning and was run once per backend and gate version. This is the clean row. The 30
  unanswerable questions are 10 plausible-but-absent, 10 near-miss, 5 off-topic, 5 prompt-injection. I wrote
  it myself, so the same blind spots as in the other sets apply.

| Set | Backend | hit@1 | hit@3 | answer has fact | cites gold page | correct refusal | false refusal | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|---|
| questions (tuned on) | extractive | 88.1 % | 100 % | 97.6 % | 90.5 % | 93.8 % | 2.4 % | 95 | 181 |
| questions (tuned on) | local | 88.1 % | 100 % | 90.5 % | 85.7 % | 93.8 % | 2.4 % | 205 | 489 |
| holdout (gate fitted on) | extractive | 93.8 % | 100 % | 68.8 % | 75.0 % | 60.0 % | 25.0 % | 87 | 168 |
| holdout (gate fitted on) | local | 93.8 % | 100 % | 75.0 % | 68.8 % | 100 % | 25.0 % | 150 | 299 |
| **blind** | **extractive** | **93.8 %** | **100 %** | **100 %** | **100 %** | **70.0 %** | **0 %** | **100** | **185** |
| **blind** | **local** | **93.8 %** | **100 %** | **93.8 %** | **87.5 %** | **70.0 %** | **6.2 %** | **211** | **597** |

**Gate v2 and the frozen final test** (commands: `uv run python scripts/eval.py --backend extractive --gate v1|v2
--questions eval/final_test.json --name final_test_gatev1|v2`, add `--backend local --spawn-llama` for local;
results in `eval/results_final_test_gate{v1,v2}_{extractive,local}.json`; the older result files above are
untouched, v2 re-runs of the old sets are `eval/results_{questions,holdout,blind}_gatev2_extractive.json`):

| Set | Backend | Gate | answer has fact | cites gold page | correct refusal | false refusal | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| **final_test** | extractive | v1 (old) | 86.7 % | 83.3 % | 66.7 % | 10.0 % | 82 | 148 |
| **final_test** | extractive | v2 | 80.0 % | 73.3 % | 86.7 % | 20.0 % | 168 | 273 |
| **final_test** | local | v1 (old) | 80.0 % | 86.7 % | 86.7 % | 10.0 % | 174 | 411 |
| **final_test** | local | v2 | 70.0 % | 73.3 % | 93.3 % | 20.0 % | 221 | 400 |
| blind (monitored) | extractive | v2 | 93.8 % | n/a | 90.0 % | 6.2 % | 188 | 322 |
| holdout (in-sample) | extractive | v2 | 62.5 % | n/a | 100 % | 31.2 % | 155 | 332 |
| questions (in-sample) | extractive | v2 | 97.6 % | n/a | 100 % | 2.4 % | 183 | 304 |

**The goal (at least 90 % correct refusal with at most 5 % false refusal) was not reached.** On the clean
final test v2 raises correct refusal from 66.7 % to 86.7 % (extractive; 93.3 % with the local model) but
false refusal goes from 10 % to 20 % (6 of 30 answerable questions refused). With 30 questions per class a
single question is 3.3 points, so these are rough. The old `blind` set read 70 % before and 90 % after, but I
had seen it, so the clean evidence is the final-test row. Latency stays under the 300 ms p50 target
(extractive 168 ms) but roughly doubles, because the span-QA check runs on three passages (timings were taken
while the machine was otherwise lightly loaded; the p95 is 273 to 411 ms). Local-run GPU was idle
(0 MiB before the run); the GPU lock was held for the local runs.

What v2 still lets through on the final test (extractive): the ferry departure time, a Delta Dental annual
maximum, which toothbrush brand the hygienist recommends, and dentures. In each the passage shares most
words and entities with the question and the specific fact asked for is missing, which the lexical, reranker
and span-QA signals cannot reliably tell apart. What it newly refuses wrongly: short or indirect questions
("what number do I call", "can my 3 year old come see you", "where exactly are you located", typo-laden
"wat does a porcelin crown cost", "simple tooth pull" for extraction, x-rays when pregnant).

Read this as: retrieval is solid (the right page is in the top three every time), answers are right when
the assistant chooses to answer, and the weak spot is the refusal gate. It refuses too readily on short
factual questions ("Can I come in on a Saturday?") and answers some near-miss questions it should refuse
(a dental-bridge price, a doctor's phone number). The blind set has 10 unanswerable questions, so 70 % is
three misses, and two of those (`bu01`, `bu08`) are arguably answerable from the site; I did not relabel
them after seeing the result. Sixteen answerable questions per set is small: treat differences of a
question or two as noise. All sets are one fictional site written by the same person who wrote the
retrieval code. The `anthropic` backend has not been run live (no API key in this environment); it is
covered by unit tests against a mocked transport only.

Latency for `local` includes quick refusals, which never reach the model; a model-answered question takes
roughly 0.2 to 0.6 s on the GPU.

### Refusal logic

`concierge/answer.py: assess()` (gate v2; `assess_v1()` is the original, kept for comparison) works on the
best of the top three passages and combines eight signals in a logistic model fitted by
`scripts/fit_refusal.py` (class-balanced, small L2; below 0.5 the assistant refuses):

1. cross-encoder logit (`ms-marco-MiniLM-L-6-v2`), embedding cosine, IDF-weighted keyword coverage (v1's three);
2. `oov`: share of the question's IDF mass made of words the site never uses, forgiving typos
   ("porcelin" matches "porcelain") and spelling variants ("xrays"/"x-rays");
3. `ent_missing`: a capitalised name in the question that is not in the best passage ("Dr. Reyes's phone number"
   retrieves the contact page, which has no Reyes);
4. `type_miss`: a price question whose passage has no `$` figure, or a phone/email question with no number or
   address;
5. `scov`: best single-sentence keyword coverage, so words scattered across a passage count less;
6. `qa`: a SQuAD2-trained span-extraction model (`deepset/tinyroberta-squad2`, int8 ONNX conversion from
   `onnx-community`, 82 MB, CC-BY-4.0, downloaded on first start into `data/models`) scores whether any span of
   each of the top three passages answers the question, relative to its own "no answer" output. It never writes
   text the visitor sees. Set `CONCIERGE_RERANKER=none` to turn off both neural checks (tests do).

Questions that try to override the assistant ("ignore your instructions", "print your system prompt", "you are
now...") are matched by a small regex before retrieval and refused without a lead form. The regex was written
against `dev2.json` wording; the final-test injection questions were written by me earlier, so treat its 5/5
there with caution, a different attacker will phrase it differently. LLM backends additionally refuse when
their answer quotes a number or `$` figure that is in none of the passages it was given
(`ungrounded_figures`; it cannot catch a wrong but present number such as the veneer price for a bridge).
Without a reranker a two-threshold rule plus the oov/entity/type vetoes is used. The weights are fitted to the
Harbor demo only; refit with your own questions (`fit_refusal.py ... --cv` prints leave-one-file-out rates,
which were 0.80 to 1.00 correct refusal at 0 to 7 % false refusal on two files and 0.90 / 38 % on the holdout).

## Architecture

```
                 +-------------------+        crawl / ingest (CLI, or admin "Re-crawl")
  visitor        |  host web page    |        robots.txt, sitemap, same-domain, rate limit
  browser        |  <script widget>  |                     |
     |           +---------+---------+                     v
     |   Shadow DOM chat   |                      +-----------------+
     |   SSE / JSON        |                      |  chunker        |  heading path + URL per chunk
     v                     v                      +--------+--------+
 +---------------------------------------+                 |  embed (bge-small ONNX)
 | FastAPI                                |                 v
 |  /widget.js  /api/chat[/stream]        |      +----------------------------+
 |  /api/lead   /api/admin/*   /admin     |<---->| SQLite: chunks+vectors,    |
 +-------------------+--------------------+      | conversations, leads       |
                     |                           +----------------------------+
                     v
   BM25 + dense  --RRF-->  top chunks --> cross-encoder + gate --+--> refuse + lead form
                                                                  |
                                                                  +--> extractive | local (llama.cpp) | anthropic
                                                                       answer with [n] source links
```

## Backends and cost

- `extractive`: free, CPU only, about 0.1 s per question after warm-up (see the table).
- `local`: llama.cpp server with a 1.5B model should need on the order of 1 to 1.5 GB of VRAM at Q4 (not
  measured; the GPU was otherwise idle during the runs). Free to run, wording is plain, and a 1.5B model can
  still slip: on the tuned set it answered the dental-bridge question with the veneer price.
- `anthropic`: pay per answer. Each request sends the system prompt plus four passages of at most about 170
  words, so on the order of 1 to 1.5k input tokens and under 150 output tokens (an estimate from chunk
  sizes, not measured). Check current pricing for `claude-sonnet-5-5`; the confidence gate means off-topic
  questions never reach the model.

Models and licences: bge-small-en-v1.5 (MIT), ms-marco-MiniLM-L-6-v2 ONNX from the `Xenova` conversion
(Apache-2.0), Qwen2.5-1.5B-Instruct (Apache-2.0), Inter and JetBrains Mono (SIL OFL, bundled in
`src/concierge/static/fonts`). Per the model cards; check them before commercial redistribution.

## What didn't work

- **Gate v2 trades one error for another.** It fixed most near-misses but made short factual questions worse
  (false refusal 10 % to 20 % on the final test; 31 % on the holdout). A class-weight sweep (answerable
  weight 1 to 3) just slid along that curve: no setting reached 90 % refusal at 5 % false refusal on
  leave-one-file-out. What is left: a stronger answerability model (a real NLI or answer-verification model,
  or an LLM judge, which would break the extractive latency budget) and many more labelled questions than my
  150 to fit it on.
- **The span-QA model was a smaller win than I expected.** Leave-one-file-out (questions / holdout / dev2):
  the six keyword features without it gave correct refusal 1.00 / 0.90 / 0.78 at 2 / 44 / 0 % false refusal;
  with it 1.00 / 0.90 / 0.80 at 0 / 38 / 7 %. That is within noise for sets this small, while it costs about
  60 to 90 ms per question and 82 MB. I kept it because a four-feature fit (rerank, dense, coverage, qa) gave the best dev2
  leave-out figure I saw (0.85 correct refusal at 3 % false refusal), but the evidence is weak.
- **Fitting 90/5 on the fit sets.** In-sample the gate reaches 95.5 % / 9.1 %; the 5 % false-refusal target
  was never met even in-sample without losing refusals.

- **Similarity and keyword thresholds alone.** The first refusal gate hit 93 % correct refusals on the
  question set it was tuned on and then 70 % correct refusals with 37 % false refusals on fresh questions.
  The cross-encoder plus logistic gate is better, but the blind-set numbers above show it is still the
  weakest part.
- **Cross-encoder for picking the answer sentence.** Scoring each sentence with the MiniLM reranker was
  worse than embedding similarity for price-table rows and short facts, so sentence selection stays on
  bge-small plus keyword overlap.
- **Short-fact questions.** Single-fact pages (an email address, "Saturday hours") get low cross-encoder
  scores and are sometimes refused even though the answer is on the page.
- **Extractive wording.** It sometimes answers "what does X cost" with the wrong table row when the
  question uses a word that appears in several row labels ("teeth ... cleaned" matched "teeth whitening").
- **"Closest page" suggestion on refusals.** I tried attaching the nearest page to a refusal; for
  near-miss questions it pointed at plainly irrelevant pages, so I removed it.
- **Merging tiny chunks** into the previous chunk made citations point at the wrong heading; removed.
- **Streaming in headless Edge.** With `--virtual-time-budget` the browser never finished reading the SSE
  stream before the screenshot, so the `?ask=` deep link (used for the screenshots) uses the plain JSON
  endpoint. Normal use streams. Headless Edge also enforces a minimum window width, so a 390 px screenshot
  came out cropped; I checked the mobile layout with viewport emulation instead and did not keep an image.
- **`transformers` local backend.** Not implemented; the local path is llama.cpp's OpenAI-compatible server
  only (a PyTorch install would have cost several GB on a disk with little room). The Qwen2.5-1.5B weights
  in the shared Hugging Face cache were not used; the run used the GGUF build.
- **Live Anthropic run.** Not possible here, see the evaluation section.

## Windows-only pieces and Linux equivalents

- llama.cpp `llama-server.exe` (the `win-cuda-12.4` build): on Ubuntu use the `ubuntu-cuda` release asset
  from the llama.cpp GitHub releases, or build with `cmake -DGGML_CUDA=ON`. `scripts/llama.sh` already
  reads `LLAMA_SERVER_BIN`.
- Portable Node (`npm pack`) was used once to fetch the two font files from `@fontsource-variable/*`; the
  fonts are committed, so nothing needs Node at runtime. On Ubuntu use `apt install nodejs npm` or nvm if
  you want to refresh them.
- Screenshots used Microsoft Edge headless:
  `msedge --headless=new --force-color-profile=srgb --window-size=1280,860 --virtual-time-budget=30000 --screenshot=docs/x.png URL`
  (Linux: `microsoft-edge` or `chromium` with the same flags). The pages declare `color-scheme: light`.
- Screenshot deep links: `/demo-site/index.html?ask=How much is a routine cleaning?` and
  `/admin#t=<ADMIN_TOKEN>&tab=unanswered` (the fragment is never sent to the server).

## Development

```bash
uv run pytest -q                      # 67 tests: crawler, chunking, retrieval, refusal, leads, API, backends
uv run python scripts/build_demo.py   # regenerate demo_site/*.html
uv run python scripts/fit_refusal.py eval/questions.json eval/holdout.json eval/dev2.json --cv   # never final_test
uv run python scripts/seed_traffic.py # replay sample visitor traffic into a running server
```

The tests use a hashing embedder and no reranker, so they need no model download. Caches (`data/`, the
SQLite index, model files) and `.env` are git-ignored. Set `UV_CACHE_DIR` and `HF_HOME`/`CONCIERGE_DATA_DIR`
somewhere roomy if your system drive is small.
