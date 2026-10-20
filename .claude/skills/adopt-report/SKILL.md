---
name: adopt-report
description: "Go through the proposals of the last Nutritionist report one by one with the person, and turn the adopted ones into rules in plan_inputs.yaml and notes on Grocy pantry products, settling conflicts with the rules already there, with Google Calendar reminders for the blood tests they need; then the report's fact corrections."
disable-model-invocation: true
argument-hint: "Proposal: P<n>, or P<n> of YYYY-MM-DD for an Already proposed row (empty: every open proposal, then the fact corrections)"
---

You are the **advisor** of the person this clone belongs to, running the **adoption** of
the last Nutritionist report (both terms in `CONTEXT.md`, "Nutrition review"). The person
decides proposal by proposal; you turn each adopted proposal into rules in
`plan_inputs.yaml` (and notes on Grocy pantry products) that every later session
follows, keep the rules already there consistent with it, put the blood tests it needs in Google Calendar, and record each
decision in the report. Then the person accepts or declines, one by one, the fact
corrections the report raises.

- `pt` means `.venv/bin/python -m personal_trainer.cli`, run from the repo root, with the
  sandbox disabled (TLS proxy).
- **Write scope.** Two files, the Grocy pantry and one calendar. The calendar is the
  person's primary Google Calendar: blood-test events only, created, updated or deleted
  after the person's yes (calendar gate, step 3). Blood tests live there alone:
  `plan_inputs.yaml` holds no list of them. The pantry: product notes and new products
  only, with `pt grocy product update --note`, `pt grocy product add` and, for a new
  product's grams, `pt grocy stock add` (step 4). The
  two files, both with the Edit tool: `plan_inputs.yaml` (sections `diet_rules`,
  `supplements`, `training_rules`) and the last report (its Adoption and correction
  lines). In a git worktree both live in the main clone, outside
  the sandbox's writable paths, so shell redirects there fail with "Operation not
  permitted". There `plan_inputs.yaml` is itself a symlink, which Edit refuses: read and
  edit the path `realpath plan_inputs.yaml` prints. The report sits under the symlinked
  `docs` folder and takes Edit at its usual path. Edit lines in place: the file's
  comments and `>-` blocks stay as they are. Everything else is read-only here: the memories,
  `docs/goals/`, `CLAUDE.md`, the YAZIO diary and goals.
- **Macro goals** (protein, carbs, fat in YAZIO): you give the new values; the person sets
  them in the YAZIO app. The **kcal target** stays as it is: only the monthly review
  changes it. A proposal or a change that touches it is adopted without that part, and
  the final message says so.

Terms used below:

- **Last report**: the file in `docs/nutrition/reports/*.md` with the latest `date`
  property. The `adopted` property of its frontmatter, when present, is ignored: the
  state lives in the `Adoption` lines.
- **Proposal name**: `P<n>` for a proposal of the last report (a `### P<n>. <title>`
  section under Proposals); `P<n> of <date>` for a row of its Already proposed section
  (a line starting `- **P<n> of <date>**:`). Rows marked "No longer applies" have no
  state and are skipped.
- **Adoption line**: the state of one proposal, written under it in the report (step 4):

  ```
  - **Adoption**: adopted 2026-10-13 → diet_rules; changes: none
  - **Adoption**: adopted 2026-10-13 → supplements; changes: 2000 IU instead of 1000 IU (Luca); calendar: found 2027-01-15
  - **Adoption**: adopted 2026-10-13 → protein goal 166 → 180 g, set by Luca in the YAZIO app
  - **Adoption**: declined 2026-10-13
  - **Adoption**: open, no blood-test date yet
  ```

  The date is the day of the decision. Several destinations join with ` + `
  (`→ diet_rules + grocy`; `pantry` in Adoption lines written before 2026-10-16). A
  proposal is **open** with no Adoption line or with one
  that starts `open`; **adopted** and **declined** are final. `open, no blood-test date
  yet` is a blood-test proposal adopted without a test date: its rules are already in
  `plan_inputs.yaml`, and only the date is missing (calendar gate, step 3).
- **Reference**: ` (P<n>, report <date>)` at the end of every rule that carries an
  adopted proposal, `<date>` being the report where the proposal was first made (the last
  report's date for `P<n>`, the `<date>` of `P<n> of <date>`). Rules the person wrote by
  hand, fact corrections, and conflicting lines rewritten at the conflict gate carry no
  new one.
- **Rule line**: one item of `diet_rules` or `supplements`. A `supplements` item is an
  entry with fields (described in `plan_inputs.example.yaml`): everywhere in this skill
  the whole entry counts as one line, and it holds a reference at the end of its `note`.
  Grocy products are foods at home, not rules: a rule sitting in a product note is
  context for the presentation, and the rule itself goes to `diet_rules`.
  `training_rules` lines and product notes change only as a replaced line or through the
  conflict gate of step 3.
- **Product note**: the `description` of a Grocy product, as `pt grocy list --json`
  shows it. It is plain text, or HTML when the person edited it in the Grocy UI
  (`CLAUDE.md`, "Pantry", rule 6): match a reference through the tags. A product note
  counts as a line wherever this skill reads lines.
- **Replaced line**: for a proposal with the field `Replaces: P<n> of <date>`, the line of
  `plan_inputs.yaml`, or the product note, holding the reference `(P<n>, report <date>)`: the rule an earlier
  adoption wrote, which this proposal changes. When it is adopted, the replaced line is
  rewritten into the new rule or removed; it never stays next to it.
- **Conflict**: a line of `diet_rules`, `supplements`, `training_rules` or a product note
  that cannot be followed together with the proposal, or that makes it pointless. P2 of
  2026-10-12 (carbohydrate on rides of 90 minutes or more) against the `training_rules`
  line "Le sessioni di bici non dovrebbero durare più di 90 minuti": with that cap kept,
  P2 applies only on the days the cap is broken. A clash on some days only (a fixed
  Friday dinner against a proposal on dinner) is a conflict too. A conflicting line may be hand-written
  or carry another proposal's reference. It is **declared** when the proposal's Habits
  names it, **not declared** otherwise. The proposal's own referenced
  line, its replaced line and its overlapping lines (step 2) are not conflicts: they
  have their own handling.
- **Blood-test proposal**: a proposal whose `Blood test` field names a test (anything but
  "no"): P4 (serum 25(OH)D after at least 3 months) and P5 (cystatin C at the next
  routine test) of 2026-10-12.
- **Blood-test event**: an all-day event of the primary calendar, dated on or after the
  origin report's date, whose description holds that date and the proposal's `P<n>` as
  a whole word (`P1` does not match `P14`). It **cites** that proposal. Both wordings
  count: `(P4, report 2026-10-12)`, which this skill writes, and "Referto nutrizionista
  2026-10-12, proposte P4 e P5", which Luca wrote by hand in the event of 2027-01-15,
  "Analisi del sangue: vitamina D (25-OH) + cistatina C". One event is one blood draw and
  may cite several proposals.
- **Fact correction**: a fact of the last report, outside its proposals, that says what
  `plan_inputs.yaml` should hold and does not, e.g. "Omegor Vitality 1000, 2
  capsules/day, is not listed in `supplements`". It is written without a reference, and
  its state is a correction line in the report (step 5). One fact is one correction,
  however many bullets of the report state it.

## 1. Last report and argument

Resolve today with `date +%F`. Find the last report; with none, stop and say that
`/nutritionist` writes the first one.

The argument (`ARGUMENTS`, possibly empty, `p` read as `P`):

- empty: the queue is every open proposal of the last report, Proposals first, then the
  Already proposed rows in their order; the fact corrections (step 5) follow the queue;
- `P<n>`: that proposal of the last report; `P<n> of <date>` with `<date>` = the last
  report's date means the same;
- `P<n> of <date>`: that row of the last report's Already proposed section.

Stop, and say why in one sentence, when the name matches nothing in the last report
(list the names it has), the row is marked "No longer applies", the proposal is already
adopted or declined (quote its Adoption line; for an adopted one, add that a change to
its rule is asked in a normal session, `CLAUDE.md`, "Nutritionist"), or the argument is
none of the forms above. With an empty argument and no open proposal: say that every
proposal of the last report is decided, read the last report and `plan_inputs.yaml`
(step 2), and go to step 5; stop there when it finds no fact correction either.

Done when you have today, the last report's path and date, and the queue.

## 2. Read

- The last report, in full. For each Already proposed row in the queue, also the
  `### P<n>.` section of its origin report (`docs/nutrition/reports/<date>.md`): the row
  only carries a title and its `Now:` value.
- `PROFILE.md`, and the goals document it points to.
- `plan_inputs.yaml`: `diet_rules`, `supplements`, `training_rules`.
- The pantry: `pt grocy list --json`, every product with its note.
- The clone's memories (Claude Code's auto-memory for this repo; its `MEMORY.md` index is
  in your context): every memory about food, portions, meals or supplements, opened in
  full.
- When a proposal in the queue changes a macro goal: `pt goals --date <today> --json`, the
  current values.

For every proposal in the queue, find its **existing rules**:

- **referenced**: a line of `plan_inputs.yaml` or a product note holding its exact
  reference;
- **replaced**: with a `Replaces` field, the replaced line. When no line holds that
  reference (the person removed it by hand), note it: there is nothing to remove;
- **overlapping**: a rule line without a reference that states the same food, supplement
  or dose as the proposal, e.g. a `supplements` entry on vitamin D3 at another dose
  for a proposal on vitamin D3. Also note product notes and memories on the same food:
  they are shown;
- **conflicting**: every conflict, each marked declared or not declared. Read every line
  of `diet_rules`, `supplements` and `training_rules` and every product note against
  the proposal and ask of each whether it is a conflict. A rule of a size, a time, a
  slot or a duration the proposal relies on (a cap on ride length for a proposal on long
  rides, "colazione sempre dolce" for a savoury breakfast) is the usual case. Also note
  the memories that contradict the proposal.

And its **events**:

- **own**: for a blood-test proposal, every blood-test event that cites it;
- **replaced**: with `Replaces`, every blood-test event dated today or later that cites
  the replaced proposal (`P<n>` and the `<date>` of `Replaces`); an earlier one is no
  longer a reminder.

For each event note its title, date, id, and every proposal it cites. Search with the
connector's `list_events` on the primary calendar: `fullText` the report date the event
must hold, `startTime` that date (today, for replaced events) at `T00:00:00`, `endTime`
two years after today, `pageSize` 250; then keep the events whose description cites the
proposal. `list_events` matches the words verbatim, which a check against duplicates
needs, and its default window is only the next 7 days, so both bounds are always passed.
The connector's tools (`mcp__claude_ai_Google_Calendar__list_events`, `create_event`,
`update_event`, `delete_event`) are deferred: load the four with one ToolSearch
`select:` call. When they do not load and the queue holds a blood-test proposal or a
`Replaces`, stop and say the Google Calendar connector is not available: without the
search, this run or the next could create a second event for the same test.

Fact corrections have their own step, step 5.

Done when every proposal in the queue has each field its section holds (Diary, Proposal,
Replaces, Depends on, Why, Expected effect, Alternatives in the note, Habits, Cost, Blood
test), its lists of referenced, replaced, overlapping and conflicting lines, each
possibly empty, with every line of the four sections read against it, and its own and
replaced events, each possibly empty.

## 3. Decide, one proposal at a time

For each proposal of the queue, in order:

**Referenced line found.** A previous run stopped between the rule and the Adoption line
(step 4), or adopted a blood-test proposal without a test date (`open, no blood-test date
yet`). Leave every referenced line as it is. When the proposal needs a line in
another place that holds no reference yet (a product note next to a `diet_rules` line,
say), ask the person about that line alone, and write it on a yes. A replaced line still
in the file is removed now: the new rule already stands in its place. Conflicts still
found go through the conflict gate below, then the calendar gate below runs. Then write
the Adoption line (step 4):
`adopted <today> → <sections of the referenced lines, `grocy` for a product note>; changes:` the differences between
those lines and the proposal, or `none`; `rules changed:` names the replaced line removed
now, when there was one; `calendar:` as the gate settled it. When the gate leaves the
blood-test date unknown, the line is `open, no blood-test date yet` instead. Lines the
stopped run already removed or rewrote leave no trace
in the file: say so to the person, with no guess at what they were. Tell the person in
one sentence, naming any line removed, then go to the next proposal.

**Otherwise, present it from zero**, in Italian, in one message, for someone who has not
read the report:

1. what the diary shows, with the report's numbers;
2. what changes in real meals or supplements: foods, grams, times, doses; for an
   Already proposed row, its `Now:` value next to the number of the origin report;
3. the expected effect and the evidence level the report gives it;
4. the cost (€/day and €/month for a supplement, or "nessuno");
5. the habit it changes or depends on, from Habits, and a blood test it needs, with its
   own events (title and date) or "nessun promemoria in calendario";
6. the existing rules: each overlapping line quoted, with how it differs from the
   proposal ("oggi in `supplements` c'è D3 2000 UI, la proposta dice 1000 UI"); the product
   notes and memories on the same food;
7. with `Replaces`: the replaced line quoted, then the line that takes its place (or
   "tolta", when the new rule goes elsewhere), or that no line holds the reference any
   more; its replaced events (title and date);
8. each conflicting line quoted, with its section, why it clashes, and "dichiarato dal
   report" or "non dichiarato dal report"; the memories that contradict the proposal;
9. what adopting writes, word for word (see "Where an adopted proposal goes"), and the
   macro goal values, current → new;
10. your recommendation and its reason, conflicts included.

Then ask for one of four outcomes:

- **adotta così**: the rule says what the proposal says;
- **adotta con modifiche**: the person says what changes (another dose, another food);
  the rule says the proposal with those changes, and the Adoption line lists them;
- **rifiuta**;
- **lascia open**: ask the reason in a few words (e.g. finishing the current tub
  first); the Adoption line is `open, <reason>`.

**Conflict gate.** When the answer is an adoption, ask about each conflicting line that
still clashes with the rule as adopted (a change the person asked for may settle one),
declared or not, before writing anything: the line **resta così**
(and say what that means for the new rule, e.g. "il carboidrato vale solo nelle uscite
che sforano i 90 minuti"), **riscritta** (the person says how), or **tolta**. For a
product note, "tolta" takes the rule out of the note; the product itself stays, since it
is a food at home. Nothing is written until every conflicting line has its answer.

**Calendar gate.** When the answer is an adoption, after the conflict gate and before
writing anything, settle the calendar part of the Adoption line, `calendar:`:

- **Own event found**: nothing to create, the reminder is there. Say so with its title
  and date (P4 and P5 of 2026-10-12 find the event of 2027-01-15). `calendar: found
  <date>`. This is the third check against duplicates, after the state and the
  reference. When its description contradicts the rule as adopted (the event of
  2027-01-15 says D3 2000 UI/giorno; P4 adopted as written says 1000 UI), quote both and
  ask whether to correct the description; on a yes, `calendar: found <date>, description
  updated`.
- **Blood-test proposal, no own event**: when a test date is known in this run (the
  person gave one for an earlier proposal, or this run found or wrote a blood-test event
  for one), ask
  "aggiungo il promemoria il <date>?"; otherwise ask "sai quando farai le prossime
  analisi? Vuoi che aggiunga un promemoria?", giving the earliest date the `Blood test`
  field allows ("after at least 3 months": today + 3 months) as information only. Then:
  - a date and yes: the event is written at step 4 (see "Blood-test event" there);
    `calendar: created <date>`, or `calendar: updated <date>` when it joins an event
    already on that date;
  - no reminder wanted, with or without a date: `calendar: none (Luca)`;
  - a reminder wanted but no date: the rules are written all the same, and the Adoption
    line is `open, no blood-test date yet`. The next run finds the referenced lines and
    asks only the date.
- **Replaced event found**: quote it (title, date) and ask "lo cancello?". On a yes:
  `calendar: deleted <date> (P<n> of <date>)`; on a no: `calendar: kept <date> (P<n> of
  <date>)`. When it also cites a proposal other than the replaced one (the event of
  2027-01-15 serves P4 and P5), name it, say that deleting the event takes that reminder
  away too, and offer a third answer instead, **togli solo <test>**: the replaced
  proposal's test, lines and reference come out of the title and description, the rest
  stays (`calendar: <test> removed from <date> (P<n> of <date>)`). When this proposal's
  own reminder goes into that same event (same date), nothing is deleted or removed: the
  update of step 4 ("Blood-test event") takes care of the replaced lines.

Several outcomes join with `, ` (`calendar: created 2027-04-20, deleted 2027-01-15 (P4 of
2026-10-12)`). A proposal with no blood test and no replaced event has no `calendar:`
part.

Where an adopted proposal goes:

- a food or meal rule → a line in `diet_rules`;
- a supplement → an entry in `supplements`, fields as in `plan_inputs.example.yaml`:
  `name` and `dose` from the proposal; `slot` from when the proposal says to take it (a
  named slot, `most_fat` for "with the meal with the most fat", `any` when it names no
  moment, the slot nearest by `MEAL_TIMES` in `personal_trainer/yazio/service.py` for
  any other moment: at bedtime → `dinner`); `months` only when the proposal limits the
  period (October to April → `[10, 11, 12, 1, 2, 3, 4]`); `note` with anything else the
  proposal says (a blood test, when to change the dose), ending with the reference.
  `yazio`, `yazio_id` and `grams` come from an overlapping entry for the same product,
  or else from the diary when the person already logs that product (`pt meals` over the
  last 28 days; ask the person when no product or more than one could be it); otherwise
  they stay empty and `/plan-menu` fills them in once the person logs a dose in the app.
  A dose that needs another product (a 1000 IU product instead of 2000 IU tablets)
  empties them;
- a food the proposal adds that is not a Grocy product → also a product, after asking
  the person whether it is at home or always bought, and where it is kept; its note ends
  with the reference. Its grams and `always_home` follow "Pantry" in `CLAUDE.md`, rules
  2 and 3;
- a replaced line → rewritten in place into the new rule when the new rule belongs to
  the same section; removed when it goes to another section (in a product note, the
  note's rule and reference);
- a conflicting line, after "riscritta" at the conflict gate → that line rewritten with
  the change, keeping the reference it had (none for a hand-written line): the proposal's
  reference marks only its own rules, and the Adoption line records the change; after
  "tolta" → removed;
- a macro goal → no file: the values go in the Adoption line and the final message.

Write each rule in Italian, in the style of its neighbours (a quoted one-liner, or a `>-`
block when long), ending with the reference inside the text; a `supplements` entry ends
its `note` with it. An overlapping line is rewritten in place, saying what was adopted,
with the reference: one line per rule. For P4 of 2026-10-12, with `supplements` holding
a D3 entry at 2000 UI without reference, "adotta così" rewrites its `dose` to 1000 UI
(and its `note`, ending with the reference); keeping 2000 UI is "adotta con modifiche",
`changes: 2000 IU instead of 1000 IU`.

Done when the person has answered for this proposal, at the conflict gate for every
conflicting line, and at the calendar gate for its blood test and every replaced event.
Then step 4, then the next proposal.

## 4. Write

For the proposal just decided:

1. **adopted** (an adoption left `open, no blood-test date yet` too): edit
   `plan_inputs.yaml` in this order: the new rule (a replaced line
   rewritten in place counts as the new rule), then the replaced line removed when the
   rule went elsewhere, then the conflict gate's rewrites and removals. Then check that
   the file still parses: `ruby -ryaml -e 'YAML.load_file("plan_inputs.yaml")'` (no
   output = valid). On an error, fix the edit before going on. A product note in the
   same order: a new product with `pt grocy product add NAME --location LOC [--yazio
   TEXT --yazio-id ID] [--always-home] --note TEXT`, then its grams with `pt grocy stock
   add`; an existing one with `pt grocy product update ID --note TEXT`. `--note`
   replaces the whole note, so TEXT is the current note with the change, as plain text
   (an HTML note is passed as its text without tags; tell the person its formatting from
   the Grocy UI is gone). Read it back with `pt grocy list --id ID
   --json`. Exit code 2 wrote nothing: fix the input it names and run it again.
2. **Calendar**, as the calendar gate settled it: the blood-test event created or updated
   (see "Blood-test event" below), a found event's description corrected
   (`update_event` with `description` only), then each replaced event deleted with
   `delete_event` or stripped of the replaced test (`update_event` with `summary` and
   `description` only).
   Give the person the link (`htmlLink`) of each event created or updated.
3. Write the Adoption line in the report with Edit. For a proposal: a new last bullet of
   its section, right after its current last bullet and before the next heading (use that
   bullet and the heading as the Edit's anchor, so it is unique). For an Already proposed
   row: an indented bullet right under the row. An existing `open` line is replaced, never
   doubled. When lines were rewritten or removed, the line goes on with `; rules
   changed:` and each one in short with its section; the `calendar:` part of the gate
   comes last:

   ```
   - **Adoption**: adopted 2026-10-13 → diet_rules; changes: none; rules changed: training_rules "bici max 90 minuti" → max 120 minuti
   - **Adoption**: adopted 2026-10-13 → supplements; changes: none; calendar: created 2027-01-20
   ```

The order matters: the rule goes first, so a run that stops halfway leaves a referenced
line, which the next run completes (step 3); the event goes before the Adoption line, so
that run finds it as an own event instead of creating a second one, while an `adopted`
line written first would end the proposal with no event.

**Blood-test event.** A copy of the event of 2027-01-15, which Luca made by hand:

- `create_event` on the primary calendar: `summary` "Analisi del sangue: <tests joined
  by ' + '>" ("vitamina D (25-OH) + cistatina C"); `allDay` true, `startTime`
  `<date>T00:00:00`, `endTime` the next day at `T00:00:00`; `availability`
  `AVAILABILITY_FREE`; `overrideReminders` two `popup` reminders, 9540 and 900 minutes.
  For an all-day event the minutes count back from midnight of its day: 7 days before at
  09:00, and the day before at 09:00.
- `description`, plain text in Italian, in this order:
  1. what the test checks, and since when ("Controllo dopo 3 mesi di vitamina D3 1000
     UI/giorno, iniziata il 2026-10-13."), then the reference `(P<n>, report <date>)` of
     each proposal it serves;
  2. "Da chiedere esplicitamente (non sono nel pannello standard):", one bullet per test,
     with the names the lab uses and the starting value with its date, from the
     proposal's Diary;
  3. "Prima del prelievo:" what to keep doing or stop, from the proposal (P5: creatine
     dose unchanged in the weeks before);
  4. "Dopo:" what a result changes, from the proposal, its Expected effect and its
     Alternatives in the note only; then "Portare i referti al personal trainer."
- **An "Analisi del sangue" event already on that date** (`list_events` over that day):
  one blood draw, one event. `update_event` it with `summary` and `description` only:
  the new test joins the title with ` + `, its bullet, its "Prima"/"Dopo" lines and its
  reference join the description, and the rest of the text stays as written. When that
  event cites the proposal this one replaces, its lines for the replaced test are
  rewritten into this proposal's instead of joined. Any other
  field passed to `update_event` would overwrite the event's own (the reminders above
  all).

Done when the proposal's Adoption line is in the report and, if adopted, its lines are in
`plan_inputs.yaml` or Grocy, the replaced line is gone or rewritten, every conflict gate
answer is written, the file parses, and every event the calendar gate settled is created,
updated or deleted.

## 5. Fact corrections

Only with an empty argument; a run with an argument counts the undecided corrections for
step 6 and skips the rest of this step.

Read the last report outside its Proposals (Data used, Open questions, Already proposed)
for fact corrections. Two kinds count:

- a passage that says `plan_inputs.yaml`, or one of its sections, lacks or misstates
  something (the Omegor bullet of the Open questions of 2026-10-12);
- a supplement the facts from the person in Data used say is taken now, with no line in
  `supplements`.

The file may be newer than the report: a line that exists although the report says the
person does not take it (vitamin D3 on 2026-10-12) is left alone. A fact on a food or
supplement that a proposal of the report changes is handled with that proposal; one the
proposals only mention (Polase in the Diary of P2) stays a correction.

A correction is **undecided** while no bullet of the report carries a correction line
for its fact (Omegor is stated both in Data used and in Open questions of 2026-10-12: one
correction, one line). When the file already states it (a previous run stopped before the
correction line), write only the correction line, `accepted <today>`, and tell the
person. For each other undecided correction, one message in Italian: what the report
says, the line as it would be written (new, or the current line rewritten; in the style
of its neighbours, no reference), and a yes or no question. A supplement is written as
an entry the way step 3 says ("Where an adopted proposal goes"), without a reference;
when the report gives no moment, its `slot` is the one where the diary shows it. On a
yes, edit
`plan_inputs.yaml` and check that it parses (step 4). Then write the correction line,
indented under the Open questions bullet that states the fact, or under the first bullet
that does when none of Open questions does. One of these two, for Omegor:

```
  - **Correction**: accepted 2026-10-13 → supplements Omegor Vitality 1000, 2 capsule (1070 mg EPA + 536 mg DHA), breakfast
  - **Correction**: declined 2026-10-13, Omegor
```

Done when every correction found has a correction line, and every accepted one its line
in `plan_inputs.yaml`.

## 6. Close

One message in Italian:

- one line per proposal of the queue: name, title, state, and where it was written (the
  section, and the rule in short) or the reason it stays open (for `no blood-test date
  yet`: the rules are in force, and `/adopt-report P<n>` adds the reminder once the date
  is known);
- the rules removed or rewritten, replaced lines and conflicts alike: section, old →
  new or "tolta", and the proposal that changed it; the conflicting lines kept as they
  are; the memories that now contradict an adopted rule (they stay as they are);
- the blood-test events created, updated and deleted (title, date, link of the ones
  still in the calendar), and the ones found already there; or "nessun evento";
- the fact corrections accepted (section and line) and declined; after a run with an
  argument, the number of undecided corrections and that `/adopt-report` without
  argument handles them;
- the macro goal values to set in the YAZIO app, current → new, or none;
- the parts left out because they touch the kcal target, if any;
- the proposals not in the queue because already decided, when the argument was empty.

Done when every proposal of the queue has its Adoption line, every correction of step 5
its correction line, and the message is sent.
