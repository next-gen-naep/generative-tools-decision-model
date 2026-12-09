# Generative NAEP

A learning environment for the Nation's Report Card (NAEP). You ask a question in your own words, such as "Did Texas
8th grade math really drop since 2019?", and the page answers it with real NAEP data. It also builds the tools that
help you see what the data is doing: whether a change is real or noise, which differences are ties, how gaps and
the spread of scores moved, what the achievement levels mean, and who was tested.

Small open decision models, running on your own computer, read each question and choose the tools from a fixed,
human-written catalog. They never write numbers or text. Every figure comes from the
[NAEP Data Service](https://www.nationsreportcard.gov/api_documentation.aspx), and every "significant" comes from
NAEP's own tests.

## Run it

You need Node.js 18 or later and Python 3.12. Then:

```bash
git clone https://github.com/next-gen-naep/generative-tools-decision-model.git
cd generative-tools-decision-model
npm start
```

The first run sets everything up, which takes a few minutes, and then opens http://localhost:8765. To put it on a
server or another machine, follow [DEPLOY.md](DEPLOY.md).

## What's in this repository

| Folder | What it holds |
|---|---|
| `bin/` | The startup script |
| `server/` | The app: question reading, tool choice, NAEP data, and the model servers |
| `web/` | The web page |
| `docs/` | How it works, the architecture, the design table, the tool gallery, a demo guide, and the full reference |
| `eval/` | The labeled questions the two small classifiers are built from on the first run |

## Learn more

- [Explainer](EXPLAINER.md): what you see, how it decides what to show, and what it won't do
- [How it works](docs/how-it-works.html), a plain introduction
- [Architecture](docs/architecture.html)
- [Tool gallery](docs/tool-gallery.html): every tool in each of its versions
- [Demo guide](docs/demo-guide.html): questions that reliably show each support level, misreading card and tool
- [Reference](docs/reference.md): the full write-up of how the app works and what we learned

## Models and licenses

The decision models are [d1-omni-600M](https://huggingface.co/LiquidAI/d1-omni-600M) and
[d1-2B](https://huggingface.co/LiquidAI/d1-2B) from Liquid AI (LFM Open License v1.0), with
[Von](https://github.com/wfzyx/von) (Apache-2.0) available for comparison. They download on first use.
