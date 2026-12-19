"""Rolling retention: an Issue carries its newest source records; the sealed Data issues artifact it cites keeps all.

Without a bound both lists grow with every Data epoch until the schema (100 records) or the wire limit (1 MiB)
refuses the next publication.
"""
from collections import Counter
from .contracts import digest

RETAINED = 30  # newest records per Issue, and newest evidence IDs per record


def _age(origin):
    return origin["last_seen_at"] or "", origin["id"]


def trim(origin):
    return dict(origin, evidence=origin["evidence"][-RETAINED:])  # the Data Organ appends, oldest first


def retain(origins):
    newest = {o["id"] for o in sorted(origins, key=_age)[-RETAINED:]}
    return [trim(o) for o in origins if o["id"] in newest]


def check_retained(issues, expected, total):
    """Every expected source record is in exactly one Issue, unless that Issue is full of newer ones.

    ``total`` gives the number of source records an Issue's own sealed observation counted.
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
    for o in left.values():
        if not any(len(rows) == RETAINED and (rows[0]["source"], rows[0]["kind"]) == (o["source"], o["kind"])
                   and _age(o) < min(map(_age, rows)) for rows in (issue["origin_records"] for issue in issues)):
            raise ValueError("Data origin evidence lost while newer records remain")
