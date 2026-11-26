# NeoSmog

## Thesis: Metric-Driven Agentic Coding

### TL;DR

- Structure your codebase around verifyable standards. DDD/Hexagonal structure
  is particularly suited here.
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

## What is Smog?

- Define policies using Python and apply them to files, folders or lines of
  your codebase or changes in a PR.
- Score your codebase's health based on those policies.
- Enforce codebase minimum health with merge gates.

## Structure

Consists of multiple modules:

- smog
- smog-ai: Runs LLM to get non-deterministic scores
- smog-rs: Tooling for defining policies for Rust
- smog-ts: Tooling for defining policies for TypeScript
- etc.

## Policy Examples

- Use git history to measure the LOC reviewed by humans vs. LOC never reviewed
  by humans.
