"""The agents a policy asks, what it asks them, and what they answer."""

from dataclasses import dataclass
from enum import Enum

from smog.domain.codebase import Codebase
from smog.domain.errors import PolicyError
from smog.domain.targets import File, Folder, Target
from smog_agents.domain.transcripts import Transcript


class Tool(Enum):
    """A program that runs agents."""

    CLAUDE_CODE = "Claude Code"
    CODEX = "Codex"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Model:
    """The name of a model, such as `opus` or `gpt-6-astra`. The tool decides which names it knows."""

    name: str

    def __post_init__(self) -> None:
        _require_name(self.name, "a model")

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class Effort:
    """How much a model reasons before it answers, such as `low` or `high`. The levels differ by tool and by
    model."""

    name: str

    def __post_init__(self) -> None:
        _require_name(self.name, "an effort")

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class Agent:
    """A model of a tool and the effort it answers with: one entry of the order of preference a policy gives."""

    tool: Tool
    model: Model
    effort: Effort

    @staticmethod
    def claude_code(model: str, *, effort: str) -> "Agent":
        return Agent(Tool.CLAUDE_CODE, Model(model), Effort(effort))

    @staticmethod
    def codex(model: str, *, effort: str) -> "Agent":
        return Agent(Tool.CODEX, Model(model), Effort(effort))

    def __str__(self) -> str:
        return f"{self.tool} {self.model} ({self.effort} effort)"


@dataclass(frozen=True)
class Question:
    """A prompt about a target of a codebase, such as a file, a folder or the whole codebase. The agent may read
    the whole codebase to answer it."""

    target: Target
    prompt: str

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise PolicyError("a question needs a prompt")

    @property
    def text(self) -> str:
        """What the agent receives: which part of the codebase in its working directory the question is about,
        and the prompt."""
        about = f"Your working directory holds a codebase. This question is about {_subject(self.target)}."
        return f"{about}\n\n{self.prompt}"


@dataclass(frozen=True)
class Answer[Value]:
    """What an agent answered, and what it did and said to answer."""

    value: Value
    agent: Agent
    transcript: Transcript


def _require_name(name: str, what: str) -> None:
    # A name that begins with "-" would be read as an option of the tool's command.
    if not name.strip() or name.startswith("-"):
        raise PolicyError(f"{name!r} is not the name of {what}")


def _subject(target: Target) -> str:
    match target:
        case Codebase():
            return "the whole codebase"
        case File():
            return f"the file `{target.path}`"
        case Folder():
            return f"the folder `{target.path}`"
        case _:
            # A target of a plugin says only its path, which may be a name, such as the name of a crate.
            return f"the {type(target).__name__} `{target}`"
