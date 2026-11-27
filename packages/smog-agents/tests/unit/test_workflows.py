from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePath
from typing import Literal

import pytest

from smog.domain.codebase import Codebase
from smog.domain.errors import PolicyError
from smog.domain.targets import Folder
from smog.ports import DependencyError
from smog_agents.adapters.pydantic_shape import PydanticShape
from smog_agents.application.workflows import Ask, NoAgentAnswered
from smog_agents.domain.agents import Agent, Answer, Question, Tool
from smog_agents.domain.shapes import Json, UnfitShape
from smog_agents.domain.transcripts import Message, Transcript
from smog_agents.domain.usage import Usage
from smog_agents.ports.agent_session import NotInstalled, NotLoggedIn
from smog_agents.ports.shape import UnfitAnswer
from tests.test_support.sessions import Session


@dataclass(frozen=True)
class Rating:
    rating: Literal[1, 2, 3, 4, 5]


@dataclass(frozen=True)
class Verdict:
    cohesive: bool


@dataclass(frozen=True)
class Dated:
    at: datetime


OPUS = Agent.claude_code("opus", effort="high")
SONNET = Agent.claude_code("sonnet", effort="medium")
ASTRA = Agent.codex("gpt-6-astra", effort="high")
RESERVES = {Tool.CLAUDE_CODE: 0.9, Tool.CODEX: 0.8}
RESET = datetime(2026, 11, 28, 15, 30, tzinfo=UTC)
FOLDER = PurePath("/code")
RATE_IT = Question(Folder("src"), "Rate it")
RATING = PydanticShape(Rating)
FOUR: Json = {"rating": 4}
SAID_FOUR = Transcript((Message('{"rating": 4}'),))


def ask(claude_code: Session, codex: Session) -> Ask:
    return Ask({Tool.CLAUDE_CODE: claude_code, Tool.CODEX: codex}, RESERVES)


def codebase() -> Codebase:
    return Codebase(FOLDER)


def test_the_first_agent_of_the_order_of_preference_answers_in_the_shape_in_the_folder_of_the_codebase() -> None:
    claude_code, codex = Session(Usage(0.5, RESET), FOUR, SAID_FOUR), Session()
    assert ask(claude_code, codex)(codebase(), RATE_IT, RATING, (OPUS, ASTRA)) == Answer(Rating(4), OPUS, SAID_FOUR)
    assert (claude_code.asked, codex.asked) == ([(FOLDER, RATE_IT, RATING.schema(), OPUS)], [])


def test_an_answer_that_does_not_fit_the_shape_ends_the_call() -> None:
    claude_code, codex = Session(answer={"rating": 7}), Session(answer=FOUR)
    with pytest.raises(UnfitAnswer):
        ask(claude_code, codex)(codebase(), RATE_IT, RATING, (OPUS, ASTRA))
    assert codex.asked == []


def test_a_shape_that_claude_code_or_codex_would_not_take_is_refused_before_any_agent_is_asked() -> None:
    claude_code = Session(answer=FOUR)
    with pytest.raises(UnfitShape):
        ask(claude_code, Session())(codebase(), RATE_IT, PydanticShape(Dated), (OPUS, ASTRA))
    assert claude_code.asked == []


def test_an_agent_is_passed_over_when_its_tool_has_used_its_reserve() -> None:
    below, at = Session(Usage(0.89, RESET), FOUR), Session(Usage(0.9, RESET))
    assert ask(below, Session())(codebase(), RATE_IT, RATING, (OPUS, ASTRA)).agent == OPUS
    assert ask(at, Session(answer=FOUR))(codebase(), RATE_IT, RATING, (OPUS, ASTRA)).agent == ASTRA
    assert at.asked == []


def test_an_unavailable_tool_is_asked_once_and_its_other_agents_are_passed_over() -> None:
    claude_code, codex = Session(fails=NotInstalled(Tool.CLAUDE_CODE)), Session(answer=FOUR)
    assert ask(claude_code, codex)(codebase(), RATE_IT, RATING, (OPUS, SONNET, ASTRA)).agent == ASTRA
    assert [agent for _, _, _, agent in claude_code.asked] == [OPUS]


def test_any_other_failure_ends_the_call() -> None:
    claude_code, codex = Session(fails=DependencyError("Claude Code has no model `opus`")), Session(answer=FOUR)
    with pytest.raises(DependencyError, match="no model `opus`"):
        ask(claude_code, codex)(codebase(), RATE_IT, RATING, (OPUS, ASTRA))
    assert codex.asked == []


def test_when_no_agent_can_answer_the_error_says_why_for_each() -> None:
    claude_code = Session(Usage(0.95, RESET))
    codex = Session(usage_fails=NotLoggedIn(Tool.CODEX))
    with pytest.raises(NoAgentAnswered) as raised:
        ask(claude_code, codex)(codebase(), RATE_IT, RATING, (OPUS, ASTRA, SONNET))
    assert str(raised.value) == (
        "no agent could answer. "
        "Claude Code opus (high effort): Claude Code has used 95% of a usage window, "
        "which resets at 2026-11-28 15:30 UTC, "
        "its reserve is 90%; "
        "Codex gpt-6-astra (high effort): Codex is not logged in; "
        "Claude Code sonnet (medium effort): Claude Code has used 95% of a usage window, "
        "which resets at 2026-11-28 15:30 UTC, "
        "its reserve is 90%"
    )
    assert claude_code.asked == []


def test_an_answer_is_kept_on_the_codebase_for_each_question_shape_and_order_of_preference() -> None:
    claude_code, codex = Session(answer={"rating": 4, "cohesive": True}), Session()
    head, base = codebase(), codebase()
    first = ask(claude_code, codex)(head, RATE_IT, RATING, (OPUS, ASTRA))
    # Another workflow object with other sessions returns what the first call kept.
    other = Session()
    assert ask(other, other)(head, Question(Folder("src"), "Rate it"), PydanticShape(Rating), (OPUS, ASTRA)) is first
    assert other.asked == []
    rate_it_again = Question(Folder("src"), "Rate it again")
    rate_tests = Question(Folder("tests"), "Rate it")
    ask(claude_code, codex)(head, rate_it_again, RATING, (OPUS, ASTRA))
    ask(claude_code, codex)(head, rate_tests, RATING, (OPUS, ASTRA))
    ask(claude_code, codex)(head, RATE_IT, RATING, (SONNET, ASTRA))
    ask(claude_code, codex)(base, RATE_IT, RATING, (OPUS, ASTRA))
    assert ask(claude_code, codex)(head, RATE_IT, PydanticShape(Verdict), (OPUS, ASTRA)).value == Verdict(True)
    assert [(question, agent) for _, question, _, agent in claude_code.asked] == [
        (RATE_IT, OPUS),
        (rate_it_again, OPUS),
        (rate_tests, OPUS),
        (RATE_IT, SONNET),
        (RATE_IT, OPUS),
        (RATE_IT, OPUS),
    ]


def test_a_call_needs_an_agent() -> None:
    with pytest.raises(PolicyError, match="at least one agent"):
        ask(Session(), Session())(codebase(), RATE_IT, RATING, ())
