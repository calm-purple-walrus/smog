# Smog

## What is Smog?

Smog lets you define coding standards in Python, measure code health, and
decide which changes may merge. Policies report warnings or blockers for a
codebase; gates compare two versions of it. You choose the measurements,
scores, and thresholds.

Smog is modular: a language-independent core runs your policies, and optional
plugins add support for languages and other ways to assess code.

- [smog](packages/smog/README.md): the core, with files, Git history, pull
  requests, measurements, scores, policies, and gates. Start here to learn
  how they work together.
- [smog-rs](packages/smog-rs/README.md): inspect Rust code and write policies
  about functions, types, crates, and tests.
- [smog-py](packages/smog-py/README.md) lets you inspect Python code and write
  policies about functions, classes, imports, and tests.
- [smog-lean](packages/smog-lean/README.md) reads Lake projects for policies
  about declarations, tactics, and proof dependencies.
- [smog-agents](packages/smog-agents/README.md): ask Claude Code or Codex
  questions about code and use their structured answers in policies.

See [installation](docs/installation.md) for Git-pinned dependencies and
[releases](docs/releases.md) for versioning and GitHub setup.

## Thesis: Metric-Driven Agentic Coding

### TL;DR

- Structure your codebase around verifyable standards.
- Define deterministic policies using Smog's unified language in a separate
  repository.
- Agents automatically receive feedback from Smog about any deterministic
  coding standard violations, but doesn't keep them from merging code unless
  violations are severe.
- Code health is now a budget: How much code health are you willing to pay per
  merged PR?
- Continuously update your policies to eliminate more and more failure modes.

### Thesis

Coding agents are good at tactical work, but not at strategic thinking. Handing
them increasingly long specs will not fix this problem: By the time your spec
is bulletproof, you might as well have written the code yourself.

When coding agents receive feedback, they seem to perform close to flawless.
For example, with the feedback from the compiler, agents virtually always
create code that compiles.

Plain language feedback is often less efficient. Agents often disregard rules
and sometimes even fail to follow direct instructions. The same failure mode
often turns reviews into mindless rubberstamping. Therefore, all coding
standards that we used to define in plain language pre-2025 need to be enforced
by direct human review.

However, many violations of these standards can be detected with deterministic
methods, at least approximately. But enforcing these standard in binary (pass
or block) during autonomous coding leads to one of two outcomes:

- The release pipeline gets clogged by blocked issues that the agents can't
  resolve.
- Particularly headstrong agents find a workaround and merge bad code.

Our thesis is that every codebase can define a deterministic metric of _code
health_ which can be used to measure the state of the codebase. This measure
can be used by agents to assess if their changes violate any coding standards,
without blocking them.

This provides agents with soft feedback. If they can resolve the issue, they
might. If they can't (or won't), then we restrict their ability to merge the
code depending on how much it reduces the code health. We call this
_metric-driven agentic coding_.

Think of code health as a budget: How much code health are you willing to pay
per merged PR?

Lack of developer hours has often kept teams from implementing these policies
pre-2025, and their payoff was limited then, since human devs will generally
follow coding standards. And if they don't, it's not because they are not aware
that these standards exist, but rather due to resource limitations. Thus, code
health metrics ended up being noise.

But code is cheap now (bad code, at least), and agents cut right through this
noise. They don't care. It should not take you make than a couple of agent
minutes to implement some scaffold policies. What's missing is the
infrastructure that defines and enforces these policies. That's where Smog
comes in.

## License

Smog's code, documentation, and examples are available under either the
[MIT license](LICENSE-MIT) or the [Apache License 2.0](LICENSE-APACHE), at your
option. Third-party projects referenced in the documentation retain their
own licenses.
