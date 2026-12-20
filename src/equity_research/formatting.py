"""Formatting that carries its own unit check.

A valuation table can be correct while the sentence beside it is not. Writing
`Rs 1,388,394,000` as "1,388cr" instead of "139cr" is a single power-of-ten
slip, and it survives review because a crore figure of either size looks
unremarkable next to a share price.

`crore()` removes the chance to slip: the division, the rounding and the label
are the same object, so a number rendered by it cannot disagree with its own
units. Callers that hand-format should apply `crore_note` to whatever they
produce.
"""
from __future__ import annotations

CRORE = 10_000_000

#: A rendered crore figure is checked by re-deriving the rupee value and
#: comparing. Rounding to whole crores is exact to within half a crore, so a
#: larger gap means the wrong divisor was used.
_ROUNDING_TOLERANCE = 0.5


def crore(value: float | None, *, places: int = 0) -> str:
    """Render a rupee amount in crores with the unit attached.

    ``crore(1_388_394_000)`` is ``"139cr"``. ``None`` renders as ``"n/a"`` rather
    than ``0``: a missing figure and a zero figure are different facts and should
    not print the same way.

    This is the one place a rupee amount becomes a crore figure, so a number
    rendered by it cannot disagree with its own units. Anything written into a
    report should come from here or from a ``*_cr`` field built with it.
    """
    if value is None:
        return "n/a"
    amount = value / CRORE
    return f"{amount:,.{places}f}cr"


def rupees_to_crore(value: float | None) -> float | None:
    """The numeric crore value, for comparing against a rounded string."""
    return None if value is None else value / CRORE


def rupee_crore_agrees(pairs: dict[str, tuple[float | None, str]]) -> list[str]:
    """Check that every ``(rupees, rendered_crore)`` pair tells the same story.

    A payload carries both forms because a reader may need either, and the two
    drifting apart is exactly the recurring failure: ``1388394000`` next to
    ``"139cr"`` is consistent, but a figure read off the rupees field as
    ``1,388`` disagrees with its own crore field by a factor of ten and nothing
    in the payload notices.

    The comparison is against the whole-crore rendering, so it tolerates the
    rounding ``crore()`` applies (half a crore) and flags anything structurally
    wrong. An unreadable rendered value is itself a finding rather than a
    silent skip.
    """
    findings: list[str] = []
    for name, (value, rendered) in pairs.items():
        if value is None or rendered == "n/a":
            continue
        try:
            note = crore_note(value, rendered)
        except UncheckableText as exc:
            findings.append(f"{name}: {exc}")
            continue
        if note is not None:
            findings.append(f"{name}: {note}")
    return findings


class UncheckableText(ValueError):
    """The string is not exactly one crore figure, so it cannot be verified."""


def crore_note(value: float | None, rendered: str) -> str | None:
    """Check that a rendered crore figure agrees with the rupee value.

    Returns ``None`` when the text is exactly one figure in crores and matches,
    and a description of the disagreement when it does not.

    **This is not prose verification, and it refuses to pretend otherwise.** It
    raises :class:`UncheckableText` rather than returning ``None`` for anything it
    cannot read as a single number, because returning ``None`` there would report
    a paragraph containing a wrong figure as checked and correct. The cases it
    cannot handle are real - a bare ``"139"`` with no unit, ``"139-140cr"``,
    ``"about 139 crore"``, a table cell with no unit, a number spelled out - and
    silently passing them is worse than not having the function.

    The consequence is that a caller assembling sentences should not reach for
    this. Render the figure with :func:`crore` and keep the ``*_cr`` payload
    fields as the only source consulted when writing a report.
    """
    if value is None:
        return None

    text = rendered.strip()
    if not text:
        raise UncheckableText("empty string: nothing to check")

    stripped = text.replace(",", "")
    if stripped.endswith("cr"):
        stripped = stripped[:-2].strip()
    elif "crore" in text.lower():
        raise UncheckableText(
            f"{rendered!r} spells the unit out; render with crore() instead"
        )
    else:
        # A bare number carries no unit, so it cannot be told apart from rupees,
        # lakhs or millions. Accepting it would pass an unchecked figure.
        raise UncheckableText(f"{rendered!r} has no unit; append cr or use crore()")

    body = stripped.lstrip("~+-")
    if "-" in body or "–" in body:
        raise UncheckableText(f"{rendered!r} looks like a range, not one figure")

    try:
        written = float(stripped)
    except ValueError as exc:
        raise UncheckableText(
            f"{rendered!r} is not a single number in crores"
        ) from exc

    expected = value / CRORE
    if abs(written - expected) <= _ROUNDING_TOLERANCE:
        return None
    return (
        f"{rendered} does not match {value:,.0f} rupees, which is {expected:,.0f}cr: "
        f"the written figure is {written / expected:.1f}x the computed one"
    )
