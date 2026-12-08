"""The adapters smog-agents uses, and how a smog script asks agents about a codebase with them."""

from collections.abc import Sequence
from functools import cache

from smog.domain.codebase import Codebase
from smog.domain.targets import Target
from smog_agents.adapters.claude_code import ClaudeCode
from smog_agents.adapters.codex import Codex
from smog_agents.adapters.pydantic_shape import PydanticShape
from smog_agents.application.workflows import Ask
from smog_agents.domain.agents import Agent, Answer, Question, Tool
from smog_agents.domain.usage import ToolSettings
from smog_agents.ports.agent_session import AgentSession

SETTINGS = {Tool.CLAUDE_CODE: ToolSettings(), Tool.CODEX: ToolSettings()}
SESSIONS: dict[Tool, AgentSession] = {
    Tool.CLAUDE_CODE: ClaudeCode(SETTINGS[Tool.CLAUDE_CODE]),
    Tool.CODEX: Codex(SETTINGS[Tool.CODEX]),
}
"""One for each tool for the whole run: from one question to the next, each keeps when its last session started and
what its tool said of its usage."""


@cache
def _configured_sessions(config: ToolSettings) -> dict[Tool, AgentSession]:
    return {Tool.CLAUDE_CODE: ClaudeCode(config), Tool.CODEX: Codex(config)}


async def ask[Value](
    codebase: Codebase,
    target: Target,
    prompt: str,
    shape: type[Value],
    agents: Sequence[Agent],
    *,
    config: ToolSettings | None = None,
) -> Answer[Value]:
    """The `Answer` of the first agent in `agents`, an order of preference, that can answer the prompt about the
    target. The target is a file, a folder, the codebase itself or a target of a plugin; the agent may read the whole
    codebase and changes nothing. The answer is an instance of `shape`, a dataclass whose JSON schema both Claude
    Code and Codex take; a policy error says why another shape is refused. An agent is passed over when its
    tool has used its reserve, by default 90%, or more of its tightest usage window, or when the tool is not
    installed, not logged in or at its usage limit. A run asks once for a codebase, target, prompt, shape and agents,
    and every later call returns that answer. `config` applies to each tool independently. Equal settings share
    pacing, concurrency and known usage for the process; different settings have separate state. Configuration
    does not change the answer's cache key: the first caller chooses settings for a shared pending question."""
    sessions = SESSIONS if config is None or config == ToolSettings() else _configured_sessions(config)
    return await Ask(sessions)(codebase, Question(target, prompt), PydanticShape(shape), tuple(agents))
