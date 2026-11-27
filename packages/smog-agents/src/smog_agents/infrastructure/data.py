"""The adapters smog-agents uses, and how a smog script asks agents about a codebase with them."""

from collections.abc import Sequence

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


def ask[Value](
    codebase: Codebase, target: Target, prompt: str, shape: type[Value], agents: Sequence[Agent]
) -> Answer[Value]:
    """The `Answer` of the first agent in `agents`, an order of preference, that can answer the prompt about the
    target. The target is a file, a folder, the codebase itself or a target of a plugin; the agent may read the whole
    codebase and changes nothing. The answer is an instance of `shape`, a dataclass whose JSON schema both Claude
    Code and Codex take; a policy error says why another shape is refused. An agent is passed over when its
    tool has used its reserve in `SETTINGS`, 90%, or more of its tightest usage window, or when the tool is not
    installed, not logged in or at its usage limit. A run asks once for a codebase, target, prompt, shape and agents,
    and every later call returns that answer."""
    reserves = {tool: settings.reserve for tool, settings in SETTINGS.items()}
    return Ask(SESSIONS, reserves)(codebase, Question(target, prompt), PydanticShape(shape), tuple(agents))
