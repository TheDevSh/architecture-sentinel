import argparse
import logging
import sys
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from evals.models import (
    AgentResult,
    EvalReport,
    ReviewInput,
    load_review_cases,
    load_validation_cases,
)
from evals.runner import judge_report, run_evals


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
        report.review_inputs = [
            ReviewInput(id=c.id, diagram_text=c.diagram_text, context=c.context)
            for c in load_review_cases()
        ]
    return report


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
            f"{fallbacks} live call(s) fell back to rules; "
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
        help="judge a report saved with --output instead of running the reviews "
        "again (only judge calls cost money)",
    )
    parser.add_argument("--output", type=Path, help="write the full report as JSON")
    parser.add_argument("--verbose", action="store_true", help="list unlabelled findings")
    parser.add_argument("--min-accuracy", type=float, metavar="0-1")
    parser.add_argument("--min-recall", type=float, metavar="0-1")
    parser.add_argument("--max-false-alarms", type=float, metavar="0-1")
    parser.add_argument("--max-ungrounded", type=float, metavar="0-1")
    args = parser.parse_args(argv)
    if args.judge_report and (args.live or args.judge or args.depth):
        parser.error("--judge-report cannot be combined with --live, --judge, or --depth")
    if args.judge and not args.live:
        parser.error("--judge requires --live")
    if args.max_ungrounded is not None and not (args.judge or args.judge_report):
        parser.error("--max-ungrounded requires --judge or --judge-report")

    logging.basicConfig(level=logging.WARNING)
    try:
        if args.judge_report:
            report = judge_report(load_report(args.judge_report))
        else:
            report = run_evals(
                load_validation_cases(),
                load_review_cases(),
                args.depth or "standard",
                live=args.live,
                judge=args.judge,
            )
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print_report(report, args.verbose)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report.model_dump_json(indent=2) + "\n")

    problems = find_problems(report, args)
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
