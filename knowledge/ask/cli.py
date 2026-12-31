"""MODULE: knowledge.ask.cli
GOAL: Provide the one-command surface for relationship questions.
BUSINESS CONTEXT: No request file and no prepared shell; a failure names its cause and a next step.
ARCHITECTURE: Used by ``python -m knowledge ask`` and by the deployed launcher graph_ask.py.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
from pathlib import Path
import sys

from knowledge.ask.freshness import describe
from knowledge.ask.questions import QUESTIONS, Answer, Asker, RecordNotUsable
from knowledge.ask.render import render
from knowledge.config import KnowledgeConfig, build_retriever
from knowledge.errors import KnowledgeError

ANSWERED, NOT_USABLE, NO_ANSWER = 0, 1, 2
_LONGEST_IDENTITY = 300
_PACKAGE = Path(__file__).resolve().parents[2]
_EPILOG = "questions:\n" + "\n".join(f"  {name:<11} {q.help}" for name, q in QUESTIONS.items())
# Without a configured handler these would print beside the answer: the service repeats a failure that
# is printed anyway, and the driver remarks on the wording of the registered queries.
_REPEATING_LOGGERS = ("knowledge.service", "neo4j.notifications")
_NEXT_STEPS = {
    "unavailable": "Check the network connection and try again.",
    "stale": "The knowledge-sync workflow fills the graph after pushes to main; check its last run. "
    "A project published under another name needs --repository-id.",
}


def configure(parser: argparse.ArgumentParser) -> None:
    """Declare the arguments of one question.

    Args:
        parser: Parser to extend.
    """
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.description = "Ask the published project graph how records are connected."
    parser.epilog = _EPILOG
    parser.add_argument("question", choices=list(QUESTIONS))
    parser.add_argument("record", type=_identity, help="record identity, such as KM-400g-1 or knowledge_management")
    parser.add_argument("--root", default=str(_PACKAGE), help="checkout the graph describes (default: this package)")
    parser.add_argument(
        "--repository-id", default="leafcutter", help="name the graph was published under (default: leafcutter)"
    )


def _identity(text: str) -> str:
    """Accept a record identity of a length the graph can hold.

    Args:
        text: Argument as typed.

    Returns:
        str: The identity without surrounding blanks.
    """
    identity = text.strip()
    if not 0 < len(identity) <= _LONGEST_IDENTITY:
        reason = f"expected 1 to {_LONGEST_IDENTITY} characters"
        raise argparse.ArgumentTypeError(reason)
    return identity


def command(arguments: list[str], prog: str) -> int:
    """Parse and run one question, for callers outside ``python -m knowledge``.

    Args:
        arguments: Command-line arguments without the program name.
        prog: Program name shown in the usage text.

    Returns:
        int: Exit code of ``execute``.
    """
    parser = argparse.ArgumentParser(prog=prog)
    configure(parser)
    return execute(parser.parse_args(arguments))


def execute(args: argparse.Namespace, *, observer: object | None = None) -> int:
    """Answer one question on stdout, or explain on stderr why there is no answer.

    Args:
        args: Parsed arguments from ``configure``.
        observer: Optional caller-owned observation boundary.

    Returns:
        int: 0 answered, 1 record unknown or of the wrong kind, 2 no answer possible.
    """
    for name in _REPEATING_LOGGERS:
        logging.getLogger(name).addHandler(logging.NullHandler())
    root = Path(args.root)
    try:
        answer = asyncio.run(_ask(args, observer))
        text = render(answer, f"{args.repository_id} at {describe(root, answer.source_sha)}")
    except RecordNotUsable as problem:
        hint = f" Check the spelling. Graph: {args.repository_id} at {describe(root, problem.source_sha)}; unmerged work is not included."
        return _fail(f"{problem}{hint if problem.unknown else ''}", NOT_USABLE)
    except KnowledgeError as problem:
        step = _NEXT_STEPS.get(problem.code, "See docs/how-to/run-knowledge-retrieval.md.")
        return _fail(f"No answer from '{args.repository_id}': {problem}\n{step}", NO_ANSWER)
    except ImportError as problem:
        return _fail(missing_module(problem, _PACKAGE), NO_ANSWER)
    except (OSError, ValueError) as problem:
        return _fail(
            f"No answer: {problem}\nThe NEO4J_URI, NEO4J_USERNAME and NEO4J_PASSWORD entries are read from "
            f"the nearest .env file in or above {root.resolve()}.",
            NO_ANSWER,
        )
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # titles hold characters a Windows pipe cannot encode
    print(text)
    return ANSWERED


def missing_module(problem: ImportError, package: Path) -> str:
    """Explain a missing Python package.

    Args:
        problem: The import failure.
        package: Folder of the installed package.

    Returns:
        str: What is missing and the command that installs it.
    """
    requirements = package / "knowledge" / "requirements-neo4j.txt"
    return (
        f"No answer: the Python package '{problem.name}' is not installed for {sys.executable}.\n"
        f'Install with: "{sys.executable}" -m pip install -r "{requirements}" "pydantic>=2,<3"'
    )


async def _ask(args: argparse.Namespace, observer: object | None) -> Answer:
    """Own the connection for the duration of one question.

    Args:
        args: Parsed arguments.
        observer: Optional caller-owned observation boundary.

    Returns:
        Answer: Records found.
    """
    config = KnowledgeConfig(backend="neo4j", repository_id=args.repository_id, repository_root=args.root)
    retriever = build_retriever(config, observer=observer)
    try:
        return await Asker(retriever, args.repository_id).ask(args.question, args.record)
    finally:
        await retriever.close()


def _fail(message: str, code: int) -> int:
    """Print a message for the reader and hand the exit code on.

    Args:
        message: Cause and next step.
        code: Exit code.

    Returns:
        int: The same exit code.
    """
    print(message, file=sys.stderr)
    return code


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-23 12:00 [main-session]: Text answers with three exit codes; the JSON commands stay as they are. (#KM-400g-1, #KM-400g-2)
