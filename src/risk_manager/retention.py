"""Rolling retention: an Issue carries its newest source records; the sealed Data issues artifact it cites keeps all.

Without a bound both lists grow with every Data epoch until the schema (100 records) or the wire limit (1 MiB)
refuses the next publication.
"""
from collections import Counter
from .contracts import digest

RETAINED = 30  # newest records per Issue, and newest evidence IDs per record


def _age(origin):
    at = origin["last_seen_at"]
    return at is None, at or "", origin["id"]  # a record without a time is not known to be old, so it is kept


def trim(origin):
    return dict(origin, evidence=origin["evidence"][-RETAINED:])  # the Data Organ appends, oldest first


def retain(origins):
    newest = {o["id"] for o in sorted(origins, key=_age)[-RETAINED:]}
    return [trim(o) for o in origins if o["id"] in newest]


def check_retained(issues, expected, total):
    """Every expected source record is in exactly one Issue, unless it is one that Issue had to let go.

    ``total`` gives the number of source records an Issue's own sealed observation counted. The missing
    records do not say which Issue held them, so each full Issue must account for its own shortage: with
    that many missing records of its source and kind, older than all it kept, shared with no other Issue.
    """
    kept = [o for issue in issues for o in issue["origin_records"]]
    left = {digest(trim(o)): o for o in expected}
    if Counter(digest(o) for o in kept) - Counter(left.keys()):
        raise ValueError("Data origin evidence duplicated or rewritten")
    for o in kept:
        del left[digest(o)]
    if sum(total(issue) for issue in issues) != len(expected):
        raise ValueError("Data origin evidence lost")
    if any(len(issue["origin_records"]) != min(total(issue), RETAINED) for issue in issues):
        raise ValueError("Data origin evidence lost")
    missing, short = {}, {}
    for o in left.values():
        missing.setdefault((o["source"], o["kind"]), []).append(_age(o))
    for issue in issues:
        if total(issue) > RETAINED:
            rows = issue["origin_records"]
            short.setdefault((rows[0]["source"], rows[0]["kind"]), []).append((min(map(_age, rows)), total(issue) - RETAINED))
    for group in missing.keys() | short.keys():
        ages, owed = sorted(missing.get(group, [])), 0
        for oldest_kept, gone in sorted(short.get(group, [])):
            owed += gone
            if len(ages) < owed or ages[owed - 1] >= oldest_kept:
                raise ValueError("Data origin evidence lost while newer records remain")
