# smog-agents

Use `await ask(codebase, target, prompt, shape, agents)` to ask Claude Code or Codex about a target of a codebase from a
Smog policy. `shape` is a dataclass of the answer you expect. `agents` is an order of preference: Smog asks the
first agent whose tool can answer now. Awaiting `ask` returns an `Answer`: its `value` is an instance of the shape, its
`agent` is the agent that answered, and its `transcript` is what the agent did and said to answer. Your policy turns
the value into a measurement, a `Warn` or a `Block`.

This script measures the cohesion of a codebase, warns when it is below 5 or the agent read no file, and blocks a
change that lowers it.

```python
from dataclasses import dataclass, field
from typing import Literal

from smog import Block, Warn, gate, measurement, policy
from smog_agents import Agent, ask

AGENTS = (Agent.claude_code("opus", effort="high"), Agent.codex("gpt-6-astra", effort="high"))
PROMPT = "Rate the cohesion of this codebase."


@dataclass(frozen=True)
class Cohesion:
    rating: Literal[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10] = field(
        metadata={"description": "0 is no cohesion, 10 is the most"}
    )
    reason: str


@measurement
async def cohesion(codebase):
    return (await ask(codebase, codebase, PROMPT, Cohesion, AGENTS)).value.rating


@policy
async def codebases_are_cohesive(codebase):
    answer = await ask(codebase, codebase, PROMPT, Cohesion, AGENTS)
    if not answer.transcript.read:
        yield Warn(codebase, f"{answer.agent} rated the cohesion without reading a file:\n{answer.transcript}")
    elif answer.value.rating < 5:
        yield Warn(codebase, f"cohesion {answer.value.rating}, rated by {answer.agent}: {answer.value.reason}")


@gate
async def cohesion_does_not_drop(base, head):
    before, after = await cohesion(base), await cohesion(head)
    if after < before:
        yield Block(head, f"cohesion {before} -> {after}")
```

The target is the codebase itself, a `File` or `Folder` of it, or a target of a plugin, such as a crate of smog-rs.
The agent is told which target the question is about, and may read the whole codebase to answer. Of a target of a
plugin, the agent is told its kind and its path, such as "the Crate `game-host`". The path of a crate is its name, so
say in the prompt where the crate is when the agent should know.

## Concurrent questions

Declare agent measurements and policies with `async def`, then use `await ask(...)`.
The existing decorators stay the same. `asyncio.gather` schedules independent questions together:

```python
import asyncio


@policy
async def files_have_a_purpose(codebase):
    targets = list(files(codebase))
    answers = await asyncio.gather(
        *(ask(codebase, file, "Does this file state its purpose?", Purpose, AGENTS) for file in targets)
    )
    for file, answer in zip(targets, answers):
        if not answer.value.clear:
            yield Warn(file, answer.value.reason)
```

Here `Purpose` is the answer dataclass, with `clear: bool` and `reason: str` fields,
and `files` comes from `smog`. Concurrent identical questions share one request
within Smog's evaluation. Cancelling one waiter leaves other waiters running;
cancelling the last waiter stops and cleans up the request. Failed questions can
be retried. Successful answers remain cached on the codebase.

Outside a Smog run, wrap a batch in `async with Evaluation():` (imported from
`smog`) to share pending work. A standalone `await ask(...)` also works and owns
its own temporary evaluation. The caller owns the event loop; there is no
synchronous `ask` wrapper.

## Shapes

A shape is a dataclass whose JSON schema both Claude Code and Codex take. Make it frozen, as in the example, and use
`tuple[X, ...]` in place of `list[X]`: every call with the same question returns the same answer, so a change to it
would reach every later call. The rules:

- A field is a `str`, `int`, `float` or `bool`, a `Literal` of two or more values of one type, an `Enum`, another
  dataclass, a `tuple[X, ...]` or `list[X]` of any of these, or a union of them, such as `X | None`.
- Every field needs a value: give no field a default. A field that may have no value has the type `X | None`.
- For a number in a range, use a `Literal`, such as `Literal[1, 2, 3]`. In place of a type with a format, such as
  `datetime`, use `str`.
- A shape has no `Any`, `object`, `dict`, pydantic model, `TypedDict` or set, no tuple of fixed length, such as
  `tuple[int, int]`, no `list` or `tuple` without an item type, and no dataclass that contains itself.
- The docstring of a dataclass or an `Enum` tells the agent what it means, and so does
  `field(metadata={"description": ...})` for a field. A field whose type is a dataclass or an `Enum` takes no
  description: the docstring of the dataclass or the `Enum` describes it.

Smog refuses any other shape with a `PolicyError` that says where its JSON schema breaks which rule. Smog checks
each answer against the shape. An answer that does not fit ends the measurement with an error, as does an agent that
ends without an answer in the shape.

## Transcripts

`Answer.transcript` holds the steps that the tool reported while the agent answered, in order. Both tools give the
same kinds of steps; what each tool puts in them differs as listed below. It starts after the question. `str(answer.transcript)` gives a line for each step and the step's text
indented below it, for a log or a warning. A step is one of these, each of which `smog_agents` exports:

- `ToolUse(tool, input, actions, output)`: a tool that the agent used, what the agent gave it, and what it gave back.
  - For Claude Code, `tool` is the tool's name, such as `Read`, and `input` is the JSON of the tool's input, such as
    `{"file_path": "/code/notes.txt", "offset": 400, "limit": 2}`. The answer is the input of `StructuredOutput`, and
    so is each answer that Claude Code refused.
  - For a shell command that Codex ran, `tool` is `commandExecution` and `input` is the command, such as
    `/bin/zsh -lc 'cat notes.txt'`.
  - `actions` holds the reads, searches and listings of files that the tool says the agent asked for: `Read(path)`,
    `Search(pattern, path)` and `ListFiles(pattern, path)`. An action holds the path and the pattern only; the input
    holds the rest, such as the lines of a read or the glob of Claude Code's Grep.
- `Message(text)`: text that the agent wrote, such as the answer of a Codex agent.
- `Other(kind, text)`: anything else that the tool reported, such as Claude Code's `thinking` and its reminders to the
  agent, whose kind is `user`. A Codex item other than a message or a command, such as a call of an MCP tool, is an
  `Other` too: its kind is the item's type and its text is the item's JSON, which holds what the agent gave the tool.

`transcript.read` holds the paths of the files that the agent asked to read. A path in the codebase is relative to
its folder: a `CodebasePath` that equals the `path` of its `File`. This holds whether the agent names the folder as
Smog gave it or with its symbolic links resolved, such as `/private/var/...` for a folder under `/var` on macOS. A
path outside the codebase is absolute. Every action gives its path in this form. A policy that asks about a file can
check that the agent read it:

```python
answer = await ask(codebase, file, "Does the file say what it is for?", Purpose, AGENTS)
if file.path not in answer.transcript.read:
    yield Warn(file, f"{answer.agent} answered without reading the file:\n{answer.transcript}")
```

What a policy can rely on:

- Every tool use of Claude Code has the input that the agent gave, and every use of Read, Grep and Glob has its
  action, with the pattern and the path.
- Codex makes out the reads, searches and listings of a command as best it can. A command that Codex cannot make
  out has no actions, even when it reads a file. In one recorded run, `cat notes.txt && pwd` read the file, and its
  step has no `Read`: the file shows only in the command and its output.
- An action says what the agent asked for. Whether the tool did it shows in the output: a read of a file that does
  not exist is still a `Read`.
- A `Search` or `ListFiles` has no path when the agent named none, and a `ListFiles` of Codex has no pattern.

In every recorded run, Claude Code gave its `thinking` steps no text. That is an observation, not a promise.

## Agents

- `Agent.claude_code(model, effort=...)` asks Claude Code, which comes with the Claude Agent SDK. The model is a
  name such as `opus` or `haiku`. The effort is `low`, `medium`, `high`, `xhigh` or `max`. Claude Code accepts any
  other effort without complaint, so smog-agents rejects it before asking.
- `Agent.codex(model, effort=...)` asks Codex, which comes with the Codex SDK. The model is one that Codex lists,
  such as `gpt-6-astra`. The effort is one that the model takes; Codex checks it.
- Each tool uses the user's subscription. See Run for how to log in.
- The agent starts in the codebase's folder. Of Claude Code's built-in tools, it has only Read, Grep and Glob, which
  change nothing. Codex runs its commands in a read-only sandbox without network and never asks for approval. The
  tools of MCP servers in the settings may also be usable; see Isolation.

## Run

From the root of the smog checkout, run a script that asks agents with the core's `smog` command and this package:

```sh
uvx --from ./packages/smog --with ./packages/smog-agents smog policy --head=/path/to/repository policy.py
```

Log in once to Claude Code and to Codex. The SDKs bring their own copies of both programs, and these copies use the
login of the user's own Claude Code and Codex. Log in with your own programs:

```sh
claude auth login
codex login
```

Without Codex installed, this command logs in with the copy that the Codex SDK brings:

```sh
"$(uv run --no-project --with ./packages/smog-agents python -c 'import codex_cli_bin; print(codex_cli_bin.bundled_codex_path())')" login
```

The Claude Agent SDK has no public way to find its copy, so log in to Claude Code with an installed Claude Code.

## Choosing an agent

- An agent is passed over when its tool has used 90% or more of its tightest usage window, or when the tool is not
  installed, is logged out, has reached its usage limit or reports an unavailable Claude subscription.
  Other failures, such as an unknown model, end the measurement with an error.
- When no agent can answer, the error names each agent and why it was passed over.
- Independent questions can run concurrently. By default there is no concurrency cap. Each adapter starts its
  questions at least 6 seconds apart and checks usage before admission. Claude reports usage during a question;
  Codex refreshes it before each turn. Already-running questions may finish after the reserve is reached.
- Pass `config=ToolSettings(...)` to `ask` to configure each tool's concurrency cap, spacing and usage threshold:

  ```python
  from smog_agents import Agent, ToolSettings, ask

  CONFIG = ToolSettings(seconds_between_starts=0.2, max_concurrency=50, reserve=0.9)
  AGENTS = (Agent.codex("gpt-6-astra", effort="high"),)
  answer = await ask(codebase, target, prompt, Shape, AGENTS, config=CONFIG)
  ```

  Omit `config` or use `ToolSettings()` for the defaults: no concurrency cap (`None`), 6 seconds between starts,
  and a reserve of 0.9. Settings are immutable and validated at construction: the cap is a positive integer or
  `None`, spacing is finite and nonnegative, and reserve is above 0 and at most 1.
- Equal settings share pacing, capacity and known usage for the process, separately for each tool. Different
  settings have independent state and do not change defaults or pending requests. Define settings once for a
  policy; each distinct settings value retains a pair of sessions. `agents` still selects providers, models,
  efforts and fallback order.
- Configuration does not change answer caching. Calls with the same codebase, target, prompt, shape and agents
  share the answer even with different settings. The first caller chooses settings for a shared pending question.
- An adapter supports concurrent questions on one asyncio event loop and reuse in later loops after all prior
  calls finish. Simultaneous use from multiple threads or loops is unsupported.

## Limitations

### Answers

- Agents are not deterministic: the same prompt can get another answer. A run asks once for a codebase, target,
  prompt, shape and order of preference, and every later call returns that answer. A question that failed is asked
  again by the next call. Answers are not kept between runs.
- After a fallback, base and head can be answered by different agents. `Answer.agent` says which agent answered.
- A question has no time limit: it runs until the tool ends it.
- Every Codex question owns a separate app-server process and ephemeral thread. The process closes when the
  question finishes or is cancelled. A crash affects that question; later calls start their own processes.
- Codex answers with JSON in the message that its model marks as the final answer. A turn without one ends the
  measurement with an error.
- An agent may answer without reading the codebase; its transcript shows what it read. Asked for a shape in a
  prompt that said "Read the file.", Codex `gpt-6-luna` at low effort answered without reading the file in 2 of 11
  runs, and `gpt-6.2-sol` at medium effort read the file in each of 3 runs. In the one run whose prompt did not say
  so, `gpt-6-luna` answered without reading.
- Smog reads the input of each use of Claude Code's Read, Grep and Glob, which the SDK leaves untyped. An input
  without its file path or pattern, which no run has shown, ends the measurement with an error.
- Claude Code checks an answer against the shape and lets its model try again on a mismatch. In one run with a
  schema that no answer could fit, the model gave up after one try and ended with text. How often Claude Code lets
  it try is not documented.

### Isolation

- Both tools run with the user's own settings, such as `~/.claude` and `~/.codex`, and with the settings of the
  measured codebase. A run loads the codebase's instructions (`CLAUDE.md`, `AGENTS.md`), skills, hooks and MCP
  servers. Claude Code runs the codebase's hooks. Measure only codebases whose settings you trust, which may exclude
  the heads of pull requests.
- Claude Code may use the tools of MCP servers that the user's or the codebase's settings allow. Codex starts the MCP
  servers of the user's settings, and may use their tools.
- Codex reads files with shell commands inside its sandbox, through the user's login shell.

### Usage

- No run has reached a usage limit yet. How Smog recognizes one follows the SDKs' types and documentation.
- Claude Code says how much of its usage is used only along with an answer. Until its first answer of a run, Smog
  asks Claude Code even when it has used more than 90%.
- Smog passes over Claude Code at its usage limit when Claude Code rejects a question in a rate limit event. A
  rate limit error without such an event ends the measurement with an error.
- When Claude Code reports `billing_error` or `oauth_org_not_allowed`, Smog tries the next configured tool.
  If none can answer, the error includes the Claude Code error code.
- Smog reads the share used of Claude Code's usage windows from a field that the SDK leaves untyped
  (`unifiedWindows`). If Claude Code stops sending it, every question to Claude Code fails.
- Smog reads the usage of Codex before each question. It reads Codex's main usage limit only,
  and does not see a limit that Codex keeps for some models on their own.
- Codex must be logged in with a ChatGPT account. With an API key, Smog cannot read the usage of Codex, and every
  question to Codex fails.
- Smog passes over Codex as not logged in when Codex has no account or refuses its login with HTTP 401. A turn that
  fails with Codex's error `unauthorized`, which no run has shown, ends the measurement with an error.
- When a tool reaches its usage limit without saying when it resets, Smog passes over the tool for the rest of the
  run.
