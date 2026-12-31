# Running cost

What one full architecture review costs in AI calls, with and without an image.

**These are estimates, using prices from December 31, 2026.** Two models have been
tested. With `gpt-6-luna`, one Basic image review cost about $0.002. With `gpt-6.1-terra`,
35 Standard reviews and 34 architecture checks cost $1.86, or about $0.05 for each review. With AI off, the app makes no AI calls and costs nothing to run.

## Cost of one full review

### OpenAI

| Depth | Model | Text only | With an image |
|---|---|---|---|
| Basic | `gpt-6-luna` | $0.001–0.003 | $0.002–0.005 |
| Standard | `gpt-6.1-terra` | $0.05–0.12 | $0.055–0.13 |
| Deep | `gpt-6.2-sol` | $0.10–0.23 | $0.11–0.26 |

### Claude

| Depth | Model | Text only | With an image |
|---|---|---|---|
| Basic | `claude-haiku-5-5` | $0.002–0.004 | $0.003–0.006 |
| Standard | `claude-sonnet-5-6` | $0.13–0.30 | $0.14–0.33 |
| Deep | `claude-opus-5-6` | $0.26–0.60 | $0.28–0.67 |

In short, a Basic review costs less than one cent. On OpenAI, a Standard review costs
about 5 to 13 cents and a Deep review about 10 to 26 cents. An image adds only a little,
because it is one extra call.

## What you pay for

| Stage | Basic | Standard or Deep |
|---|---|---|
| Read the image, if there is one | 1 call | 1 call |
| Check that it is an architecture | 1 call | 1 call |
| Specialists | 2 calls | 5 calls |
| Merge findings and score | No AI | No AI |
| **Total, text only** | **3 calls** | **6 calls** |
| **Total, with an image** | **4 calls** | **7 calls** |

Basic is much cheaper for two reasons: its models cost less, and it runs only the design
and security specialists.

## What changes the cost

- **Repeated input is free.** The same input, provider, and depth reuses its earlier
  answers until the app restarts. **Fresh review only** pays for new calls.
- **Rejected input costs less.** If AI decides the input is not an architecture, the
  specialists do not run. Text in an unsupported format is rejected before any AI call.
- **One specialist costs less than a full review.** It makes 2 calls, or 3 with an image.
- **Editing the text read from an image** means new check and specialist calls. The image
  is not read again.
- **Larger diagrams and more findings cost more**, because the models read and write more.
- **Retries can add calls** when a provider has a temporary problem.

## How the estimate was made

US dollars per 1 million tokens:

| Model | Input | Output |
|---|---|---|
| `gpt-6-luna` | $0.10 | $0.50 |
| `gpt-6.1-terra` | $1.00 | $5.00 |
| `gpt-6.2-sol` | $2.00 | $10.00 |
| `claude-haiku-5-5` | $0.10 | $0.50 |
| `claude-sonnet-5-6` | $2.00 | $10.00 |
| `claude-opus-5-6` | $4.00 | $20.00 |

Tokens in one full text review:

| | Basic | Standard or Deep | An image adds |
|---|---|---|---|
| Input | about 5,400 | about 11,000 | about 2,300 |
| Output, including thinking | 1,800–5,700 | 7,800–21,000 | 500–2,000 |

- **Measured:** text input, as the average over the evaluation cases sent to a fake local
  model.
- **Assumed:** output, which is most of the cost, and the size of image input.
- **Claude:** 30% is added to all token counts, because its current models count more
  tokens for the same text.

After some real reviews, replace these ranges with the cost on the provider's usage page.
Check current prices for [OpenAI](https://developers.openai.com/api/docs/pricing) and
[Claude](https://platform.claude.com/docs/en/about-claude/pricing).

For the cost of running the test set, see [Evaluations.md](Evaluations.md).
