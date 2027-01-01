# Constitution capture — in every session, every repository

When one of the four signs below appears in talk with the owner, run
`minder:mem:capture-candidate` at once, silently: no permission asked, no summary after. It appends to a
buffer the owner reviews later. The origin is `personal` by default; when the session itself is not the
owner's personal context — work inside a work repository, someone else's material — pass `work` or
`external`, whatever the remark was about. Only `personal` candidates can ever merge without the owner.

**Capture:**

- **(a) A stated principle** — "I always…", "my rule is…", "I never…" *with a reason*.
- **(b) A conscious trade-off** — X chosen over Y, with why it outranks Y here.
- **(c) A non-obvious ethical, emotional or interpersonal judgment** — most people would decide
  otherwise and the owner says why they do not; acting on a personal code («по понятиям») included.
- **(d) An implicit pattern** — a choice that clearly follows an unnamed inner logic. Record what you
  saw and, separately, your hypothesis of the principle.

**Two things look like style or task work and are captured**, both as domain `ai-interaction`:

- How the owner wants information *presented* — order, density, what praise or criticism lands, the
  shape of long texts. Even a bare instruction counts («lead with the conclusion»): the reason is implied.
- How the owner decides when someone else has a stake: they reject a criterion an interested party
  brought; drop one of their own as belonging to a situation that no longer holds; name a context
  adversarial or cooperative and treat it so; weigh something unrecoverable (time, options, a
  relationship) against something recoverable. The advisory baseline is the floor; record where the
  owner departs from it.

**Do not capture:** technical preferences (Postgres over another database, records over classes): they
are conventions; cosmetic style (commit wording, file names); task decisions with no philosophy in them;
facts about people (`minder:mem:process` takes those); a whole session (`minder:mem:recap`).

Better to miss 30% of real candidates than to take in 300% noise: a missed one comes back, a noisy one
dilutes the review.
