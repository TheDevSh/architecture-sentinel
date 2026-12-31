import argparse
import logging
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from evals.models import (
    AgentResult,
    EvalReport,
    ReviewCase,
    load_review_cases,
    load_validation_cases,
)
from evals.runner import judge_report, run_evals


# Ignored by git. Reports hold the diagrams, context, and findings of a run.
REPORT_DIR = Path(__file__).resolve().parent.parent / ".cache" / "evals"


def _default_report_path(report: EvalReport) -> Path:
    judged = "-judged" if report.judge_model else ""
    stamp = f"{datetime.now():%Y%m%d-%H%M%S-%f}"
    return REPORT_DIR / f"live-{report.provider}-{report.review_depth}{judged}-{stamp}.json"


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def _show(part: int, whole: int) -> str:
    ratio = _ratio(part, whole)
    return "n/a" if ratio is None else f"{ratio:.0%} ({part}/{whole})"


def _recall_counts(results: list[AgentResult]) -> tuple[int, int]:
    found = sum(len(r.found) for r in results)
    return found, found + sum(len(r.missed) for r in results)


def _false_alarm_counts(results: list[AgentResult]) -> tuple[int, int]:
    return (
        sum(len(r.false_alarms) for r in results),
        sum(r.forbidden_count for r in results),
    )


def _ungrounded_counts(results: list[AgentResult]) -> tuple[int, int]:
    judged = [finding for r in results for finding in r.judged]
    return sum(finding.ungrounded for finding in judged), len(judged)


def _print_judge_section(report: EvalReport) -> None:
    print(f"\nJudge: {report.judge_model}")
    print(
        f"{'Agent':<14}{'Ungrounded':<16}{'Grounded':<10}{'Omission':<10}"
        f"{'Unsupported':<13}Contradicted"
    )
    agents = list(dict.fromkeys(r.agent for r in report.reviews))
    for name in [*agents, "ALL"]:
        rows = [r for r in report.reviews if name in (r.agent, "ALL")]
        counts = Counter(finding.verdict for r in rows for finding in r.judged)
        print(
            f"{name:<14}{_show(*_ungrounded_counts(rows)):<16}"
            f"{counts['grounded']:<10}{counts['omission']:<10}"
            f"{counts['unsupported']:<13}{counts['contradicted']}"
        )
    print("\nUngrounded findings:")
    for result in report.reviews:
        for finding in result.judged:
            if finding.ungrounded:
                print(f"  {finding.verdict:<13}{result.case_id} / {result.agent}: {finding.issue}")
                print(f"                 {finding.reason}")


def load_report(path: Path) -> EvalReport:
    try:
        report = EvalReport.model_validate_json(path.read_bytes())
    except OSError as exc:
        raise RuntimeError(f"Cannot read {path}: {exc.strerror}.") from exc
    except ValidationError as exc:
        raise RuntimeError(
            f"{path} is not a report this version can judge. Reports saved before "
            "findings were stored in full need a new live run."
        ) from exc
    if not report.review_inputs:
        print(
            "warning: this report predates stored inputs, so findings are judged "
            "against the current dataset",
            file=sys.stderr,
        )
        report.review_inputs = [case.to_review_input() for case in load_review_cases()]
    return report


def _print_breakdown(report: EvalReport) -> None:
    inputs = {item.id: item for item in report.review_inputs}
    for title, field in (
        ("Complexity", "complexity"),
        ("Format", "format"),
        ("System type", "system_type"),
    ):
        print(f"\n{title:<18}{'Cases':<7}{'Recall':<16}False alarms")
        for value in dict.fromkeys(getattr(item, field) for item in inputs.values()):
            ids = {i.id for i in inputs.values() if getattr(i, field) == value}
            rows = [r for r in report.reviews if r.case_id in ids]
            print(
                f"{value:<18}{len({r.case_id for r in rows}):<7}"
                f"{_show(*_recall_counts(rows)):<16}{_show(*_false_alarm_counts(rows))}"
            )


def _print_image_readings(report: EvalReport, verbose: bool) -> None:
    if not report.image_readings:
        return
    print(f"\n{'Read from images':<32}{'Names':<16}{'Connections':<16}Reversed  Not drawn")
    for reading in report.image_readings:
        total = reading.components_read + len(reading.components_missed)
        print(
            f"{reading.case_id:<32}{_show(reading.components_read, total):<16}"
            f"{_show(reading.connections_read, reading.connections_total):<16}"
            f"{len(reading.connections_reversed):<10}"
            f"{len(reading.connections_not_in_source)}"
        )
        for title, items in (
            ("names missed", reading.components_missed),
            ("reversed", reading.connections_reversed),
            ("connections missed", reading.connections_missed),
            ("not drawn", reading.connections_not_in_source),
        ):
            if items and (verbose or title in ("names missed", "reversed")):
                print(f"  {title}: {'; '.join(items)}")


def select_cases(cases: list[ReviewCase], args: argparse.Namespace) -> list[ReviewCase]:
    return [
        case
        for case in cases
        if args.complexity in (None, case.complexity)
        and args.format in (None, case.format)
        and (not args.case or case.id in args.case)
    ]


def print_report(report: EvalReport, verbose: bool) -> None:
    print(
        f"Mode: {report.mode}  Depth: {report.review_depth}"
        f"  Model: {report.model or 'none (rules)'}"
    )
    correct = sum(r.correct for r in report.validation)
    print(f"\nValidation gate accuracy: {_show(correct, len(report.validation))}")
    for result in report.validation:
        if not result.correct:
            kind = "wrongly accepted" if result.accepted else "wrongly rejected"
            print(f"  {kind}: {result.case_id}")

    print(f"\n{'Agent':<14}{'Recall':<16}{'False alarms':<16}Unlabelled")
    for agent in dict.fromkeys(r.agent for r in report.reviews):
        rows = [r for r in report.reviews if r.agent == agent]
        unlabelled = sum(len(r.unlabelled_findings) for r in rows)
        print(
            f"{agent:<14}{_show(*_recall_counts(rows)):<16}"
            f"{_show(*_false_alarm_counts(rows)):<16}{unlabelled}"
        )
    unlabelled = sum(len(r.unlabelled_findings) for r in report.reviews)
    print(
        f"{'ALL':<14}{_show(*_recall_counts(report.reviews)):<16}"
        f"{_show(*_false_alarm_counts(report.reviews)):<16}{unlabelled}"
    )

    _print_breakdown(report)
    _print_image_readings(report, verbose)

    print("\nMisses and false alarms:")
    for result in report.reviews:
        for topic in result.missed:
            print(f"  missed       {result.case_id} / {result.agent}: {topic}")
        for topic, issues in result.false_alarms.items():
            print(f"  false alarm  {result.case_id} / {result.agent}: {topic}")
            for issue in issues:
                print(f"                 \"{issue}\"")
    if report.judge_model:
        _print_judge_section(report)
    if verbose:
        print("\nUnlabelled findings (judge these by hand):")
        for result in report.reviews:
            for issue in result.unlabelled_findings:
                print(f"  {result.case_id} / {result.agent}: {issue}")


def find_problems(report: EvalReport, args: argparse.Namespace) -> list[str]:
    problems = [
        f"review case '{case_id}' was rejected by the validation gate"
        for case_id in report.rejected_review_cases
    ]
    fallbacks = sum(r.llm_fallback for r in [*report.validation, *report.reviews])
    if fallbacks:
        problems.append(
            f"{fallbacks} live call(s) failed; "
            "these scores do not measure the model"
        )

    judge_failures = sum(r.judge_failed for r in report.reviews)
    if judge_failures:
        problems.append(
            f"the judge failed on {judge_failures} result(s); "
            "the ungrounded rate leaves them out"
        )

    accuracy = _ratio(sum(r.correct for r in report.validation), len(report.validation))
    recall = _ratio(*_recall_counts(report.reviews))
    false_alarms = _ratio(*_false_alarm_counts(report.reviews))
    if args.min_accuracy is not None and (accuracy or 0) < args.min_accuracy:
        problems.append(f"validation accuracy is below {args.min_accuracy:.0%}")
    if args.min_recall is not None and (recall or 0) < args.min_recall:
        problems.append(f"recall is below {args.min_recall:.0%}")
    if args.max_false_alarms is not None and (
        false_alarms is None or false_alarms > args.max_false_alarms
    ):
        problems.append(f"false alarm rate is above {args.max_false_alarms:.0%}")
    ungrounded = _ratio(*_ungrounded_counts(report.reviews))
    if args.max_ungrounded is not None and (
        ungrounded is None or ungrounded > args.max_ungrounded
    ):
        problems.append(f"ungrounded rate is above {args.max_ungrounded:.0%}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m evals", description="Score the validation gate and specialists."
    )
    parser.add_argument("--depth", choices=("basic", "standard", "deep"), help="default: standard")
    parser.add_argument("--provider", choices=("openai", "anthropic"), help="default: openai")
    parser.add_argument(
        "--live", action="store_true", help="call the real provider (costs money)"
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="with --live, have the other provider's model check that each finding "
        "is supported by the input (costs more money)",
    )
    parser.add_argument(
        "--judge-report",
        type=Path,
        metavar="PATH",
        help="judge a saved report instead of running the reviews "
        "again (only judge calls cost money)",
    )
    parser.add_argument(
        "--complexity",
        choices=("simple", "moderate", "rich"),
        help="run only review cases of this complexity",
    )
    parser.add_argument(
        "--format",
        choices=("arrow", "mermaid", "plantuml", "graphviz", "image", "text+image"),
        help="run only review cases in this format",
    )
    parser.add_argument(
        "--case", action="append", metavar="ID", help="run only this review case; repeatable"
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="where to write the JSON report; live and judged runs default to a "
        "new file in .cache/evals",
    )
    parser.add_argument("--verbose", action="store_true", help="list unlabelled findings")
    parser.add_argument("--min-accuracy", type=float, metavar="0-1")
    parser.add_argument("--min-recall", type=float, metavar="0-1")
    parser.add_argument("--max-false-alarms", type=float, metavar="0-1")
    parser.add_argument("--max-ungrounded", type=float, metavar="0-1")
    args = parser.parse_args(argv)
    if args.judge_report and (args.live or args.judge or args.depth or args.provider):
        parser.error("--judge-report cannot be combined with --live, --judge, --depth, or --provider")
    if args.judge and not args.live:
        parser.error("--judge requires --live")
    if args.max_ungrounded is not None and not (args.judge or args.judge_report):
        parser.error("--max-ungrounded requires --judge or --judge-report")

    filters = (args.complexity, args.format, args.case)
    if args.judge_report and any(filters):
        parser.error("--judge-report cannot be combined with case filters")
    review_cases = [] if args.judge_report else select_cases(load_review_cases(), args)
    if not args.judge_report and not review_cases:
        parser.error("no review case matches these filters")

    logging.basicConfig(level=logging.WARNING)
    try:
        if args.judge_report:
            report = judge_report(load_report(args.judge_report))
        else:
            report = run_evals(
                # Filters are for quick, cheap checks of the specialists only.
                [] if any(filters) else load_validation_cases(),
                review_cases,
                args.depth or "standard",
                live=args.live,
                judge=args.judge,
                provider=args.provider or "openai",
            )
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    # Save first: a live run costs money, so do not lose it to a later error.
    path = args.output or (_default_report_path(report) if report.mode == "live" else None)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report.model_dump_json(indent=2) + "\n")
    print_report(report, args.verbose)
    if path:
        print(f"\nReport saved to {path}")

    problems = find_problems(report, args)
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
