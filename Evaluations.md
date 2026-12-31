# Evaluations

Arch Sentinel has **69 evaluations**: labelled inputs with known right answers. They
show whether a change to a prompt, model, or rule made reviews better or worse.

For all command options and how scoring works, see [Evaluations in the README](README.md#evaluations).

## What we test

| Set | Cases | What it tests |
|---|---|---|
| Architecture check | 34 | Accepts real architectures (20) and rejects everything else (14) |
| Full reviews | 35 | Finds the known problems without false alarms |

The 35 full reviews:

| By | Cases |
|---|---|
| Complexity | 9 simple, 18 moderate, 8 rich |
| Format | 12 image, 8 Mermaid, 7 arrow, 5 PlantUML, 2 Graphviz, 1 text with image |
| System type | 22 backend, 3 hybrid, 2 data engineering, 2 machine learning, and 1 each of AI engineering, agentic AI, data science, IoT, mobile, and on-premise |

## AI calls in one full run

| Stage | Basic | Standard or Deep |
|---|---|---|
| Read images | 17 | 17 |
| Check that it is an architecture | 63 | 63 |
| Specialists | 70 | 175 |
| **Total** | **150** | **255** |

- Basic uses two specialists. Standard and Deep use all five.
- Some inputs are rejected for their format before any AI call, so there are 63 checks
  for 69 cases.
- An input that AI rejects gets no specialist calls, so a real run can make fewer.

## Estimated cost

Cost of running all 69 once, using prices from December 31, 2026. **These are
estimates, except for the two models that have been run:** `gpt-6-luna` cost about $0.06 for
each Basic run, and `gpt-6.1-terra` cost $1.86 at Standard.

| Depth | OpenAI model | Cost | Claude model | Cost |
|---|---|---|---|---|
| Basic | `gpt-6-luna` | $0.06–0.13 | `claude-haiku-5-5` | $0.08–0.18 |
| Standard | `gpt-6.1-terra` | $2–4 | `claude-sonnet-5-6` | $5–11 |
| Deep | `gpt-6.2-sol` | $4–8 | `claude-opus-5-6` | $9–21 |
| **All three** | | **$5–12** | | **$14–32** |

Running everything on all six models would cost about **$19–44**.

`--judge` has the other provider check each finding against the input. It adds about
$1–3 to a Standard or Deep run and needs keys for both providers.

### Prices used

US dollars per 1 million tokens:

| Model | Input | Output |
|---|---|---|
| `gpt-6-luna` | $0.10 | $0.50 |
| `gpt-6.1-terra` | $1.00 | $5.00 |
| `gpt-6.2-sol` | $2.00 | $10.00 |
| `claude-haiku-5-5` | $0.10 | $0.50 |
| `claude-sonnet-5-6` | $2.00 | $10.00 |
| `claude-opus-5-6` | $4.00 | $20.00 |

Check the current prices before a large run:
[OpenAI](https://developers.openai.com/api/docs/pricing),
[Claude](https://platform.claude.com/docs/en/about-claude/pricing).

### How the estimate was made

- **Measured:** the number of calls and the text input, by running the first 66
  cases against a fake local model. The three C4 cases added later raise the calls by about
  9% and stay within the ranges. Text input is about 200,000 tokens for Basic and 375,000 for
  Standard or Deep.
- **Assumed:** how much each model writes and thinks, which is most of the cost, and the
  size of image input. We assumed about 70,000–220,000 output tokens for Basic and
  265,000–730,000 for Standard or Deep.
- **Claude:** we added 30% to its token counts, because its current models count more
  tokens for the same text.

Replace these ranges with the real cost from the provider's usage page after a run.

## Running them

```bash
uv run python -m evals                                      # free: keyword rules only
uv run python -m evals --live --depth basic                 # gpt-6-luna
uv run python -m evals --live --depth standard              # gpt-6.1-terra
uv run python -m evals --live --provider anthropic --depth standard   # claude-sonnet-5-6
```

Model names set in `.env` replace the ones shown here.

`--live`, `--judge`, and `--judge-report` cost money:

1. **Set a spending limit with the provider first.** The eval tool has no cap of its own.
2. **Start with Basic.** It costs a few cents and shows whether the models work.
3. **Then run Standard**, the app's main option. Run Deep only if you need to compare.

Live runs send the eval diagrams and images to the provider. Reports are saved in
`.cache/evals/`, which git ignores.

## Results so far

| Date | Run | Architecture check | Known problems found | False alarms |
|---|---|---|---|---|
| 2026-12-31 | Keyword rules (AI off) | 100% (34/34) | 43% (34/79) | 0% (0/180) |
| 2026-12-31 | `gpt-6-luna`, Basic, first run | 100% (34/34) | 80% (28/35) | 8% (6/76) |
| 2026-12-31 | `gpt-6-luna`, Basic, new security rules | 100% (34/34) | 92% (34/37) | 2% (2/86) |
| 2026-12-31 | `gpt-6-luna`, Basic, service authentication as Medium | 100% (34/34) | 84% (31/37) | 0% (0/86) |
| 2026-12-31 | `gpt-6-luna`, Basic, service authentication as Low | 100% (34/34) | 92% (34/37) | 0% (0/86) |
| 2026-12-31 | `gpt-6-luna`, Standard, fixed severity levels | 100% (34/34) | 95% (75/79) | 3% (5/180) |
| 2026-12-31 | `gpt-6-luna`, Standard, shared severity levels | 100% (34/34) | 96% (76/79) | 2% (4/180) |
| 2026-12-31 | **`gpt-6.1-terra`, Standard, final prompts** | 100% (34/34) | **97% (77/79)** | **4% (7/180)** |

The first AI run used the first 66 cases. The later ones add the three C4 images.

**All rows use the current labels and scorer.** Both were corrected after reading the
`gpt-6-luna` results, so those figures are a little flattering: the first Standard run
originally scored 92% (73/79) and 10% (18/180). Nothing was changed after the Terra run. Each
row is a single run, so small differences can be chance.

### Luna and Terra at Standard depth

| | `gpt-6-luna` | `gpt-6.1-terra` |
|---|---|---|
| Known problems found | 96% (76/79) | 97% (77/79) |
| False alarms | 2% (4/180) | 4% (7/180) |
| Connections read from images | 69% (134/194) | 73% (141/194) |
| Cost of the full run | about $0.26 | about $1.86 |

- **Accuracy was about the same**, for about seven times the cost. These cases may be too
  easy to show what the stronger model adds.
- **The prompts differed slightly.** Before the Terra run, each specialist was limited to the
  severity levels for its own area. Luna has not been run with that change.
- **Neither model reads dense images well.** On the largest one, Luna read at most 11 of 34
  connections in any run, and Terra read 3. Check the text read from an image before reviewing.
- **Many findings have no label:** 274 in the Terra run. Nobody has judged whether they are right.

**Scores can move between runs.** Between two early Basic runs, 14 of 35 designs moved by 20
points or more, mostly because a similar problem was rated Critical once and High the next
time. Common problems now have fixed levels, but the final prompts have been run only once, so
how steady they are has not been measured.

**Many designs score the same.** In both of the runs compared above, 21 of 35 designs scored
exactly 50, often because sign-in was not shown, which is always Critical.

### Not tested, and what to do next

Basic and Standard on OpenAI have been run in full. **Deep (`gpt-6.2-sol`) and all Claude models are
supported but have not been evaluated.** If the project grows, run the evals on those models
before relying on them. Check the model names and prices first, because both may have changed.

The new security rules report plain HTTP unless a mesh or mutual TLS covers it, and stop
reporting controls that the diagram does not mention. On the same cases, security
findings fell from 65 to 30.

Basic has fewer labels because it runs only the design and security specialists, so do not
compare the two rows directly.

In the first `gpt-6-luna` run, the model read 105 of 173 connections (61%) from the 10 review
images. It read simple diagrams well and dense ones poorly. The run used 138 calls, 214,000 input
tokens, and 103,000 output tokens.

The keyword rules were adjusted while looking at these same cases, so expect them to do
worse on new diagrams. Add a row here after each full live run.
