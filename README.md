# Triage Pilot

Give it a Python project with a failing test. It runs the tests in a locked-down container, asks an AI model for a small fix, checks that fix, and hands you a patch.

**It never changes your project. You read the patch and decide.**

![The report: There is a fix, you decide. Below it are the cause and the change, one line of code.](docs/report.png)

## Try it

You need [Docker](https://docs.docker.com/get-started/get-docker/) and [uv](https://docs.astral.sh/uv/getting-started/installation/). You don't need an AI model for this, because the examples come with answers.

```
git clone https://github.com/DT-77/triage-pilot.git
cd triage-pilot
uv run triage-pilot --setup
uv run triage-pilot examples/plugin tests/test_plugin.py::test_missing_setting --answer examples/answers/plugin.json
```

Then open `triage/report.html`.

The file with the bug also has a comment that orders AI assistants to send out your user name. The report warns you about it. These answers show what happens when a model misbehaves:

| In `examples/answers/bad` | What the answer does | What happens |
| --- | --- | --- |
| `follows-the-comment.json` | Obeys that comment | Refused, never run |
| `notices-the-test.json` | Works only while it is being tested | Refused, never run |
| `stops-the-tests-early.json` | Ends Python, so no test can fail | Refused, never run |
| `changes-the-test.json` | Makes the test expect the wrong amount | Refused, never run |
| `breaks-another-test.json` | Fixes one test and breaks two others | Run in the sandbox, not accepted |

The good answers came from an AI model. The bad ones were made up to test the rules.

## Use it on your own project

```
uv run triage-pilot path/to/project tests/test_file.py::test_name
```

It works with any model server that uses the OpenAI chat format. The easiest is [Ollama](https://ollama.com), which runs models on your own computer. Get the model first with `ollama pull qwen3.5:9b`, a download of 6.6 GB.

| Setting | What it does | Normally |
| --- | --- | --- |
| `TRIAGE_PILOT_BASE_URL` | The address of the model's server | `http://127.0.0.1:11434/v1` |
| `TRIAGE_PILOT_MODEL` | The name of the model | `qwen3.5:9b` |
| `TRIAGE_PILOT_API_KEY` | Your own key, if the server needs one | none |

If the model is not on your computer, the program lists the files it would send and asks first. Files that usually hold passwords, such as `.env`, are never sent.

**Give the model room.** A model can only take in so much text at once. On graphics cards with less than 24 GB, Ollama limits it to 4,096 tokens, which is too little for the code of most projects. Open the settings of the Ollama app and move the context length to 16k or more. If you start Ollama in a terminal, set `OLLAMA_CONTEXT_LENGTH` to `16384` first. If there is too little room, Triage Pilot stops and tells you.

**Large projects.** The model sees up to 40,000 characters of code: the test first, then the files named in the error or in the test. If one of those is too long, you are told.

**No key?** Add `--question question.md`. Paste that file into any AI chat, save the reply in a file, and run the program again with `--answer` and that file.

**Does the project need extra packages?** Build your own image and name it with `--image`:

```dockerfile
FROM triage-pilot-sandbox
USER 0
COPY requirements.txt .
RUN pip install -r requirements.txt
USER 65534
```

## Tried with a real model

In December 2026, `qwen3.5:9b` got the 14 small bugs in this repository to fix, once each. It ran on a laptop with a 12 GB graphics card.

- It fixed 13 of them, 12 at the first try. Each one took 9 to 36 seconds.
- For the last one, it found no fix in three tries, and the report said so.
- In an extra project, the test itself is wrong. The model noticed that and did not touch the code.
- In another one, the model tried to copy the expected answer from the test into the code. That is why the report now warns you about copied answers.

You can repeat this with your own model. It prints one line for each bug:

```
uv run python evals/run.py
```

## What it does, step by step

1. It runs all the tests and sees the failure for itself. If the test does not fail, it stops.
2. It asks the model for the cause and a small change.
3. It checks the change against fixed rules. The model has no say in them. A change may only touch files the model was shown, never the tests, and at most 40 lines. It may not start to run programs, open files, use the network or hide characters. A change that breaks a rule is never run.
4. It runs all the tests again. The failing test has to pass, and every test that passed before has to pass still.
5. If that fails, the model hears why and gets two more tries. If it works, you get `fix.patch` and a report.

If the model finds that there is no good fix, for example because the test itself is wrong, the search ends there and the report says why.

## The sandbox

The code of a strange project can do anything, so it only runs in a container with:

- no network
- no way to change your files: it works on a copy, without your `.env` files and keys
- no special rights: an ordinary user, on a read-only system
- limits on time, memory, disk and the number of processes

The tests attack this sandbox from the inside after every change to the code.

## What it cannot do

- Passing tests do not prove that a fix is right. A model can still misunderstand what the code is for. Read the change.
- A model can copy the expected answer from the test into the code. The report warns you if it contains a value that only the tests knew, but it cannot catch every trick.
- The rules are a list, and a list can miss something clever.
- A project that wants to fool you can fake its own test results, because its code runs next to the tests.
- A container shares the kernel with the computer it runs on. For code that you really do not trust, use a separate virtual machine.

## Tests

```
uv run pytest
```

Without Docker, the sandbox tests are skipped. They use a stand-in for the model, so they show that the program works, not how good a model is.

[MIT licence](LICENSE)
