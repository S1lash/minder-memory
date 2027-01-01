"""One run of the lint checks: what it was asked to do, and what each check said.

A check reports through three calls — `finding`, `ask`, `repaired` — and ends
with `finish`, which turns them into the one result the ledger keeps. The rule
that matters lives in `finish`: a check with an unanswered question is `failed`,
so a night on which nobody judged can never read as a night on which there was
nothing to judge.
"""

from __future__ import annotations

from datetime import timedelta

from lint_scans_base import Base, day_of

STRONG, WEAK = "strong", "weak"

DONE, NOTHING, DEGRADED = "done", "nothing", "degraded"
FAILED, NOT_APPLICABLE = "failed", "not-applicable"
LOOKED = (DONE, NOTHING, DEGRADED)

CORE_SCANS = (
    "A.1", "A.2", "A.3", "A.4", "A.5", "A.6", "A.6.2", "A.12", "A.14",
    "B.1", "B.2", "B.3", "D.1", "D.2", "D.3", "D.4", "E.1",
    "F.1", "F.2", "F.3", "F.4", "F.5", "F.6", "F.7", "G.1", "G.2", "G.3", "G.4", "G.5",
)
HELPER_SCANS = ("A.6.1", "A.6.3", "A.7", "A.8", "A.9", "A.10", "A.10a", "A.11", "A.13", "A.15",
                "A.16", "C.1", "C.2", "F.8", "H.1")
PEOPLE_SCANS = ("A.16", "C.1", "C.2")

# How many questions of a check one night brings; the rest is counted and waits.
PORTIONS = {"B.1": 25, "B.2": 25, "D.1": 25, "D.4": 10, "F.5": 25}
# The answers after which there is nothing to raise. They hold while what they were
# given on reads the same, and a month at most: the world around it moves too. Two
# notes that are different stay so.
SETTLING = ("active", "clear", "different")
HOLDS_DAYS = 30
HOLDS_ALWAYS = ("D.1",)


def scan_order(scan: str) -> tuple:
    letter, _, rest = scan.partition(".")
    return (letter, *((int("".join(c for c in part if c.isdigit())), part) for part in rest.split(".")))


SCANS = tuple(sorted(CORE_SCANS + HELPER_SCANS, key=scan_order))


def settled(result: dict, waiting: int) -> dict:
    """The result of a check with this many of its questions still open."""
    then, said = result.get("then"), []
    if waiting:
        said.append(f"{waiting} question(s) wait for a judgement")
    elif then:
        said.append(f"still to do: {then}")
    return {**result, "status": FAILED if said else DONE, "detail": "; ".join([*said, *filter(None, [result["note"]])])}


# Checks whose raised subjects are members of one shared question.
LISTING = ("B.1", "B.2", "D.4")


def waiting_note(remaining: int, what: str) -> str:
    return f"{remaining} more {what} wait for the next nights" if remaining else ""


class Run:
    """What the checks share: the base, the switches, and the run so far."""

    def __init__(self, base: Base, *, fix: bool, modes, prior: dict | None = None):
        self.prior = prior = prior or {}
        self.base = base
        self.modes = frozenset(modes)
        self.fix = fix and "dry-run" not in self.modes
        # What this same run already found: a check completed by the skill is asked
        # twice, and the second answer depends on what the first one was.
        self.before: dict = prior.get("results", {})
        self.before_findings: list = prior.get("findings", [])
        self.answers: dict = prior.get("answers", {})
        self.marks: dict = dict(prior.get("marks", {}))
        self.started: str = prior.get("started", "")
        self.results: dict = {}
        self.findings: list = []
        self.questions: list = []
        self.repairs: list = []
        self.carried: dict = {}         # verdicts of earlier runs that still have to reach the queue, or stay in it
        self.over: list = []            # open questions whose reason this run found gone

    def branch(self) -> "Run":
        """The same run for one check in a thread of its own."""
        return Run(self.base, fix=self.fix, modes=self.modes, prior=self.prior)

    def take(self, other: "Run") -> None:
        for name in ("findings", "questions", "repairs", "over"):
            getattr(self, name).extend(getattr(other, name))
        self.carried.update(other.carried)
        self.results.update(other.results)
        self.marks.update(other.marks)

    # --- what a check says --------------------------------------------------------

    def finding(self, scan: str, cls: str, subject: str, detail: str, *, key: str | None = None,
                floor: str = WEAK, repair: str = "", date="", **more) -> None:
        self.findings.append({"key": key or f"{cls}:{subject}", "scan": scan, "class": cls,
                              "subject": subject, "floor": floor, "detail": detail,
                              "repair": repair if floor == STRONG else "", "date": str(date or ""), **more})

    def ask(self, scan: str, name: str, ask: str, refs: list, *, cls: str = "", subject: str = "",
            date="", **about) -> None:
        """A question for the model. One this run has already answered on the same
        facts is not asked twice."""
        question = {"id": f"{scan}:{name}", "scan": scan, "ask": ask, "refs": [r for r in refs if r],
                    "about": {"class": cls, "subject": subject or name, "date": str(date or ""), **about}}
        known = self.answers.get(question["id"])
        if known and known["question"].get("ask") == ask:
            return
        self.questions.append(question)

    def weigh(self, scan: str, offered: list) -> int:
        """Ask about what is offered as far as nobody has answered yet, a portion a
        night; returns how many are left for the next nights.

        One offered thing is the arguments of `ask` with `state`, the digest of what
        is judged. Never answered comes before answered long ago. An answer that
        raised something stands until its subject reads differently: of a class whose
        members share one question it keeps its place there, one by one it is
        brought to the queue once, however late."""
        shared, due = scan in LISTING, []
        here = {name for name, a in self.answers.items() if a["question"]["scan"] == scan and not a.get("carried")}
        for place, one in enumerate(offered):
            name, cls = one["name"], one["cls"]
            row = self.base.judgements.get((scan, name))
            if f"{scan}:{name}" in here:
                continue
            if row is None:
                due.append((0, "", place, one, None))
                continue
            told = day_of(row.get("at"))
            answered = self.base.answered(cls, one["subject"], *([f"lint-{scan.lower()}"] if shared else []))
            by_owner = bool(answered and told and answered >= told)
            same, settling = row.get("hash") == one["state"], row.get("verdict") in SETTLING
            if same and settling and (scan in HOLDS_ALWAYS or told
                                      and told >= self.base.today - timedelta(days=HOLDS_DAYS)):
                continue
            if same and not settling and not (shared and by_owner):
                if shared or not (by_owner or self._stands(cls, one["subject"])):
                    self.carry(scan, one, row)
                continue
            due.append((1, str(row.get("at")), place, one, None if settling or by_owner or not shared else row))
        due.sort(key=lambda d: d[:3])
        room = max(PORTIONS[scan] - len(here), 0)
        for *_, one, _ in due[:room]:
            self.ask(scan, **one)
        for *_, one, row in due[room:]:
            if row is not None:         # changed, and not looked at tonight: nobody has cleared it
                self.carry(scan, one, row)
        return max(len(due) - room, 0)

    def _stands(self, cls: str, subject: str) -> bool:
        return any(item.subject == subject for item in self.base.standing(cls))

    def carry(self, scan: str, one: dict, row: dict) -> None:
        about = {k: v for k, v in one.items() if k not in ("name", "ask", "refs")}
        self.carried[f"{scan}:{one['name']}"] = {
            "question": {"id": f"{scan}:{one['name']}", "scan": scan, "ask": one.get("ask", ""),
                         "refs": one["refs"], "about": {**about, "class": one["cls"], "date": str(one.get("date") or "")}},
            "verdict": row["verdict"], "evidence": str(row.get("evidence") or ""), "carried": True}

    def close(self, scan: str, cls: str, subject: str, why: str) -> None:
        """An open question the program wrote has lost its reason."""
        self.over.append({"scan": scan, "class": cls, "subject": subject, "why": why})

    def repaired(self, scan: str, name: str, path: str, detail: str) -> None:
        self.repairs.append({"id": f"{scan}:{name}", "scan": scan, "path": path, "detail": detail})

    def finish(self, scan: str, status: str | None = None, detail: str = "", then: str = "", **extra) -> None:
        """`then` is what the skill has yet to do once every question is answered:
        while it is there the check is not done, answered or not."""
        waiting = sum(q["scan"] == scan for q in self.questions)
        kept = sum(a["question"]["scan"] == scan for a in self.carried.values())
        detail = "; ".join(filter(None, [detail, f"{kept} verdict(s) of earlier runs stand" if kept else ""]))
        said = any(x["scan"] == scan for x in (*self.findings, *self.repairs)) \
            or any(a["question"]["scan"] == scan for a in (*self.answers.values(), *self.carried.values()))
        result = {"status": status or (DONE if said or self.unfinished(scan) else NOTHING),
                  "items": {}, "detail": detail, "note": detail, **extra}
        if then:
            result["then"] = then
        self.results[scan] = settled(result, waiting) if waiting or then else result

    def fail(self, scan: str, detail: str) -> None:
        self.findings = [f for f in self.findings if f["scan"] != scan]
        self.questions = [q for q in self.questions if q["scan"] != scan]
        self.results[scan] = {"status": FAILED, "items": {}, "detail": detail or "no reason given"}

    def close_gate(self, scan: str, why: str) -> None:
        self.results[scan] = {"status": NOT_APPLICABLE, "items": {}, "detail": why}

    # --- gates ------------------------------------------------------------------------

    def unfinished(self, scan: str) -> bool:
        """Whether this run has already recorded the check as not finished."""
        return self.before.get(scan, {}).get("status") == FAILED

    def looked(self, scan: str) -> bool:
        """Whether this run has already had its say on the check: a weekly gate
        closed by what this very run left behind is not closed for it."""
        return self.before.get(scan, {}).get("status") in (*LOOKED, FAILED)
