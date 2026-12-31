"""MODULE: knowledge.ask.questions
GOAL: Turn one named question about one record into registered retrieval requests.
BUSINESS CONTEXT: The request shapes are easy to get wrong by hand; an unscoped tree request, for
    example, returns an empty partial answer.
ARCHITECTURE: Uses KnowledgeService's registered operations only (ADR-062); adds no query.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import time
from typing import TYPE_CHECKING

from knowledge.contracts import (
    Entity,
    KnowledgeRetrievalRequest,
    KnowledgeRetrievalResult,
    RetrievalBudget,
)
from knowledge.errors import KnowledgeError

if TYPE_CHECKING:
    from knowledge.ports import ManagedKnowledgeRetriever

REQUIREMENT, COMPONENT = "AcceptanceCriterion", "Component"
_BUDGET = RetrievalBudget(
    max_results=100,
    max_candidates=200,
    max_neighbors_per_seed=50,
    max_content_bytes=131072,
    max_estimated_tokens=16000,
    deadline_ms=30000,
)
_LEVELS = ("L0", "L1", "L2", "L3")
# Upper bound for one tree, which may need a request per branch.
_TREE_SECONDS = 90


@dataclass(frozen=True)
class Question:
    """One askable relationship: the record kind it starts from and the operation answering it."""

    kind: str
    operation: str
    argument: str
    help: str


QUESTIONS = {
    "tests": Question(REQUIREMENT, "get_related_tests", "entity_ids", "tests declared for a requirement (AC)"),
    "adrs": Question(COMPONENT, "get_relevant_adrs", "component_id", "decisions (ADRs) governing a component"),
    "dependents": Question(
        REQUIREMENT, "get_declared_dependents", "entity_ids", "requirements that directly depend on a requirement (AC)"
    ),
    "tree": Question(REQUIREMENT, "get_ac_descendants", "root_id", "every requirement below a requirement (AC)"),
}


@dataclass
class Answer:
    """Records found for one question, with every reason the list may be cut."""

    question: str
    subject: Entity
    source_sha: str
    records: list[Entity] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    unlinked: list[str] = field(default_factory=list)  # declared tests that are no record in the graph
    twin: str | None = None  # another component whose identity differs only in - and _


class RecordNotUsable(Exception):
    """The named record is unknown, or its kind does not fit the question."""

    def __init__(self, record: str, question: str, source_sha: str, found_kind: str | None) -> None:
        """Describe the mismatch.

        Args:
            record: Identity as typed.
            question: Name of the question asked.
            source_sha: Project version that was searched.
            found_kind: Kind of the record found, or None when there is no such record.
        """
        self.source_sha = source_sha
        self.unknown = found_kind is None
        super().__init__(
            f"{record} is not in the graph."
            if found_kind is None
            else f"{record} is a {found_kind}; '{question}' needs a record of kind {QUESTIONS[question].kind}."
        )


class NoAnswer(KnowledgeError):
    """The graph gave no usable answer; ``code`` is the retrieval status."""

    def __init__(self, result: KnowledgeRetrievalResult) -> None:
        """Take the most specific cause the retrieval reported.

        Args:
            result: Retrieval result without a usable answer.
        """
        causes = [error["message"] for error in result.errors if error.get("message")]
        super().__init__(result.status, (causes + result.warnings[::-1] + [result.status])[0])


class Asker:
    """Ask the published graph, keeping every request of one answer on one project version."""

    def __init__(self, retriever: ManagedKnowledgeRetriever, repository_id: str) -> None:
        """Bind the retriever.

        Args:
            retriever: Configured retrieval service.
            repository_id: Repository identity the graph was published under.
        """
        self._retriever = retriever
        self._repository_id = repository_id
        self._revision = "latest"

    async def ask(self, question: str, record: str) -> Answer:
        """Answer one question about one record.

        Args:
            question: Name from ``QUESTIONS``.
            record: Canonical identity of the record asked about.

        Returns:
            Answer: The records found and any gaps.
        """
        subject, twin = await self._subject(question, record)
        answer = Answer(question, subject, self._revision, twin=twin)
        if question == "tree":
            await self._walk(answer)
            return answer
        asked = QUESTIONS[question]
        value = [subject.canonical_id] if asked.argument == "entity_ids" else subject.canonical_id
        result = await self._request(asked.operation, {asked.argument: value})
        answer.records = [item.entity for item in result.evidence]
        whole = result.status == "ok" and not result.truncated
        if question == "dependents" and not whole:
            whole = await self._dependents_by_level(answer, result)
        if not whole:
            answer.gaps.append("more records exist than one answer can hold")
        if question == "tests" and whole:
            answer.unlinked = _unlinked_tests(answer)
        return answer

    async def _dependents_by_level(self, answer: Answer, first: KnowledgeRetrievalResult) -> bool:
        """Ask again per requirement level when one response was too small for all dependents.

        Args:
            answer: Answer that receives the records of every level.
            first: The cut result, which still counts all dependents it read.

        Returns:
            bool: True when the parts add up to every dependent.
        """
        found = {entity.canonical_id: entity for entity in answer.records}
        for level in _LEVELS:
            scope = {"population": "declared_dependents", "levels": [level]}
            result = await self._request(
                "get_declared_dependents",
                {"entity_ids": [answer.subject.canonical_id]},
                answer_requirements={"original_question": f"dependents at {level}", "scope": scope},
            )
            found.update({item.entity.canonical_id: item.entity for item in result.evidence})
        answer.records = list(found.values())
        all_read = first.stats.get("population", {}).get("complete")
        return bool(all_read) and len(found) == first.stats.get("candidates")

    async def _subject(self, question: str, record: str) -> tuple[Entity, str | None]:
        """Look the record up first, because an unknown identity otherwise just finds nothing.

        Args:
            question: Name from ``QUESTIONS``.
            record: Identity as typed; component names may use hyphens.

        Returns:
            tuple[Entity, str | None]: The record, of the kind the question needs, preferring the
            spelling as typed, and the identity of a component with the other spelling, if any.
        """
        needed = QUESTIONS[question].kind
        spellings = [record]
        if needed == COMPONENT:
            spellings += sorted({record.replace("-", "_"), record.replace("_", "-")} - {record})
        result = await self._request("get_entities", {"entity_ids": spellings}, mode="exact")
        found = sorted((item.entity for item in result.evidence), key=lambda e: e.canonical_id != record)
        usable = [entity for entity in found if entity.kind == needed]
        if usable:
            return usable[0], usable[1].canonical_id if len(usable) > 1 else None
        raise RecordNotUsable(record, question, self._revision, found[0].kind if found else None)

    async def _walk(self, answer: Answer) -> None:
        """Collect every descendant, asking again per branch where one request cannot reach.

        One request covers two levels and a limited response size. A branch that comes back cut is
        asked again one level at a time.

        Args:
            answer: Answer holding the root; receives records and gaps.
        """
        root = answer.subject
        found: dict[str, Entity] = {root.canonical_id: root}
        pending = deque([(root, 1 if root.properties.get("level") == "L0" else 2)])
        stop = time.monotonic() + _TREE_SECONDS
        while pending:
            if time.monotonic() > stop:
                answer.gaps.append(f"stopped after {_TREE_SECONDS} seconds")
                break
            node, levels = pending.popleft()
            if node.properties.get("has_children") is False:
                continue
            result = await self._descendants(node.canonical_id, levels)
            whole = result.status == "ok" and result.stats.get("population", {}).get("complete")
            if levels == 2 and not whole:
                pending.appendleft((node, 1))
                continue
            children = [item.entity for item in result.evidence]
            if levels == 1:
                if not _all_children(node, result):
                    answer.gaps.append(f"not every child of {node.canonical_id} could be read")
                pending.extend((child, 2) for child in children if child.canonical_id not in found)
            for child in children:
                found.setdefault(child.canonical_id, child)
        del found[root.canonical_id]
        answer.records = list(found.values())

    async def _descendants(self, root_id: str, levels: int) -> KnowledgeRetrievalResult:
        """Request the descendants of one requirement.

        Args:
            root_id: Requirement to start below.
            levels: Levels to go down, at most two.

        Returns:
            KnowledgeRetrievalResult: The retrieval result, possibly partial.
        """
        scope = {
            "population": "ac_descendants",
            "root_id": root_id,
            "levels": [],  # no level filter, so a record without a level is not dropped silently
            "inclusion": "root_excluded",
        }
        return await self._request(
            "get_ac_descendants",
            {"root_id": root_id},
            budget=_BUDGET.model_copy(update={"max_hops": levels}),
            answer_requirements={"original_question": f"tree {root_id}", "scope": scope},
        )

    async def _request(
        self, operation: str, arguments: dict, *, mode: str = "graph", **extra: object
    ) -> KnowledgeRetrievalResult:
        """Send one request and pin the following ones to the version it was answered from.

        Args:
            operation: Registered operation name.
            arguments: Operation arguments.
            mode: Retrieval mode the operation is registered for.
            extra: Further request fields.

        Returns:
            KnowledgeRetrievalResult: An answered result, complete or partial.
        """
        payload = {"budget": _BUDGET, **extra}
        request = KnowledgeRetrievalRequest.model_validate(
            {
                "request_id": f"ask-{operation}",
                "repository_id": self._repository_id,
                "operation": operation,
                "mode": mode,
                "arguments": arguments,
                "revision": self._revision,
                **payload,
            }
        )
        result = await self._retriever.retrieve(request)
        if result.status not in {"ok", "partial"} or not result.source_sha:
            raise NoAnswer(result)
        self._revision = result.source_sha
        return result


def _unlinked_tests(answer: Answer) -> list[str]:
    """Find declared test files the graph holds no record of; it only knows Python tests.

    Args:
        answer: Answer with the tests the graph returned.

    Returns:
        list[str]: Declared paths not among them. Entries without a folder are child requirements.
    """
    known = {entity.canonical_id for entity in answer.records}
    declared = [str(entry).split("::")[0] for entry in answer.subject.properties.get("covered_by") or []]
    return sorted({path for path in declared if "/" in path} - known)


def _all_children(node: Entity, result: KnowledgeRetrievalResult) -> bool:
    """Tell whether a one-level request returned every direct child.

    Such a request is always partial when the children have children of their own, so its status
    does not answer this.

    Args:
        node: Parent asked about.
        result: Result of the one-level request.

    Returns:
        bool: True when nothing was cut by the response size or the per-parent limit.
    """
    read = result.stats.get("candidates")
    if read != len(result.evidence) or read >= _BUDGET.max_neighbors_per_seed:
        return False
    return read > 0 or not node.properties.get("has_children")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-23 12:00 [main-session]: Look the record up first and walk trees branch by branch on one pinned version. (#KM-400g-1)
