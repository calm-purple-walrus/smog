# Architecture

- **Domain:** domain models that hold their own state and its rules. No external dependencies.
- **Ports:** interfaces for external dependencies, such as git or GitHub.
- **Adapters:** implementations of the ports.
- **Application:** the use cases that need an external dependency.
- **Infrastructure:** the command line and the construction of objects. It also exports what a policy script needs.

A plugin is a separate package with the same layers. Each of its layers depends only on the matching layers of the
core.

| Layer | Contents |
| --- | --- |
| Domain | Targets (file, line, group of files), selections, curves, policies, violations, scores, gates, the report |
| Ports | Repository (git history, blame), code host (GitHub PRs and reviews), file access, AI session, randomness for sampling |
| Adapters | git CLI, GitHub API, Claude Code, Codex |
| Application | Use cases that need ports, such as "evaluate the policies on base and head" or "load review history" |
| Infrastructure | CLI, building the objects, writing the report files, exports for policy scripts |

`smog-py` builds its read-only syntax views on Python's standard-library
`ast`. Within its domain, syntax views and function bodies refer to their
source `File` through type annotations. The layer test checks those imports
for layer direction and checks runtime imports for cycles. In `smog-lean`,
the cycle check also includes type-only imports.
