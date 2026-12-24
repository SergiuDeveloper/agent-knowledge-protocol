# Semantics: rdfreif

## 1. Core representation: reified RDF
Every assertion is a statement node with an id; metadata attaches to that id.

    stmt(s1, ada_lind, won, harbour_cup).
    meta(s1, year, 2016).
    meta(s1, source, doc3).

- The subject and object are canonical entity constants (lower_snake_case), numbers,
  or quoted strings. One fact per relation instance; never pack two facts into one
  object atom.
- Predicate names are short verbs or nouns taken from the wording a question would
  use (`born_in`, `founded_by`, `coached_by`, `located_in`, `succeeded`,
  `caused_by`, `has_step`). Reuse one predicate name per relation across the whole
  corpus; do not invent synonyms (`held_position` everywhere, never also
  `served_as`).
- Give every entity `stmt(I, E, name, "Surface Name")` and
  `stmt(I, E, instance_of, Class)`. Record every alias with
  `stmt(I, E, also_known_as, alias_atom)` and `stmt(I, E, also_known_as, "Alias")`.

## 2. Metadata keys (fixed vocabulary)
Use these keys on statements whenever the text supports them:
`year`, `month`, `day`, `date` (number `YYYYMMDD`), `start`, `end` (years, numbers),
`place`, `partner`, `opponent`, `role`, `discipline`, `round`, `rank`, `order`
(integer position in a sequence), `source`, `claimed_by`, `certainty`,
`qualifier`, `condition`, `exception`, `modality`, `reason`, `quote`.

## 3. Numbers, dates and quantities
- Every year, count, score, amount, ranking or measurement is a **number**, never a
  string or atom: `meta(I, year, 1987)`, not `"1987"`. Put the unit in the predicate
  (`height_m`, `speed_kmh`, `population`).
- Paired values (scores like 6-6, ratios) become two numbers:
  `stmt(I, x_rule, playoff_at_points, 9)` plus `meta(I, score_text, "9-9")`.
- Full dates: keep `year` always, plus `date` as an integer `YYYYMMDD` so dates
  compare with `<`.
- Every change, adoption, rule revision or event that the text dates gets
  `meta(I, year, Y)`, so "the state in year Y" and "the next change after" are
  computable.

## 4. Time, states and succession
- A state that holds over a period (office, membership, residence, rule in force)
  is one statement with `meta(I, start, Y1)` and `meta(I, end, Y2)` when known.
- Succession is explicit in both directions whenever the text gives an order or a
  list of holders: `stmt(I, b, succeeded, a)` and `stmt(J, a, succeeded_by, b)`,
  with `meta(_, role, office_atom)`. Use ONE canonical office atom per office
  (spelling variants such as chancellor/chancelor map to one atom).
- Define `holds_at(X, P, O, Y)` for "who/what held at year Y":
      holds_at(X, P, O, Y) :- stmt(I, X, P, O), meta(I, start, S), S =< Y, meta(I, end, E), Y =< E.

## 5. Uncertainty, alternatives, approximations
The query writer only sees `stmt` facts in search results first, so hedges must be
visible there:
- Alternative values ("1220 or 1221", conflicting accounts) become **one stmt per
  alternative**, each with `meta(I, certainty, uncertain)`:
  `stmt(s7, ida, died, 1220)`, `stmt(s8, ida, died, 1221)`.
- Approximate or bounded values keep the number and a qualifier:
  `stmt(I, x, speed_kmh, 120)`, `meta(I, qualifier, over)` (also `about`, `at_least`,
  `at_most`, `estimated`, `between`). Ranges: `meta(I, low, N1)`, `meta(I, high, N2)`.
- Hedged claims ("probably", "may have") get `meta(I, certainty, probable|possible)`.
- Copy the text's exact quantity: if it says "about four months", the value is 4
  with qualifier `about`; never recompute it from other numbers.

## 6. Sources, claims, modality, negation
- Attributed claims: `meta(I, claimed_by, who)` on the claim itself. Only attach a
  claim to a person when the text says *that person* asserted that specific
  statement.
- Disagreements: one statement per version, each with its own `claimed_by`.
- Modality: `meta(I, modality, planned|proposed|required|permitted|forbidden|possible)`;
  outcomes stated separately (`stmt(J, x, status, never_built)`).
- Negative facts the text states explicitly: `stmt(I, x, not_<pred>, y)` or
  `stmt(I, x, status, cancelled)`.

## 7. Causes, reasons, explanations
- `stmt(I, Effect, caused_by, Cause)` and `stmt(I, Effect, reason, "full clause
  from the text")`. Keep the explanatory string complete enough to answer "why /
  how did ..." (e.g. "became duchess by marrying the duke as his second wife").
- List **every** cause, symptom-fix pair or effect the text names; a list of three
  causes is three statements.
- Results that led to achievements: `stmt(I, Achievement, result_of, Event)` with
  the event as an entity (its name/year/tournament), not a guess.

## 8. Hierarchies and general rules
The encoder must define these transitive Horn rules (no negation) for the
relations it uses:

    located_in_trans(X, Y) :- stmt(_, X, located_in, Y).
    located_in_trans(X, Z) :- stmt(_, X, located_in, Y), located_in_trans(Y, Z).
    part_of_trans(X, Y)  :- stmt(_, X, part_of, Y).
    part_of_trans(X, Z)  :- stmt(_, X, part_of, Y), part_of_trans(Y, Z).
    subclass_trans(X, Y) :- stmt(_, X, subclass_of, Y).
    subclass_trans(X, Z) :- stmt(_, X, subclass_of, Y), subclass_trans(Y, Z).
    parent_of(P, C) :- stmt(_, C, child_of, P).
    ancestor_of(A, D) :- parent_of(A, D).
    ancestor_of(A, D) :- parent_of(A, X), ancestor_of(X, D).
    descendant_of(D, A) :- ancestor_of(A, D).

- Kinship: store `child_of` (with `meta(I, role, son|daughter)`) and `spouse` in
  both directions; define `sibling_of`, `son_of`, `daughter_of`.
- Geography: always state the chain up to the country (`located_in` per level) and
  record `borders` in both directions for every neighbour the text names.
- Symmetric relations (`borders`, `spouse`, `sibling_of`, `partnered_with`) are
  stated in both directions.
- Stated general rules ("all members vote except apprentices") become Horn rules
  over class membership plus an explicit exception fact:
  `can_vote(X) :- stmt(_, X, instance_of, member).` plus
  `stmt(I, apprentice, exception_to, can_vote)` and the class facts
  (`stmt(_, y, instance_of, apprentice)`), so the query writer can apply `\+`.

## 9. Lists, rankings, superlatives
- Ranked lists ("the five tallest", "second-largest") become one statement per
  member: `stmt(I, x, ranked_in, longest_rivers)`, `meta(I, rank, 3)`, plus the
  measured value as a number. Include every listed member, even if other facts
  about it are absent; link the list member to the species/entity atom used
  elsewhere (`stmt(_, x, same_as, y)`).
- Superlative descriptions: `stmt(I, x, superlative, largest_lake_in_region)`.

## 10. Procedures
- `stmt(I, Proc, has_step, StepId)`, `meta(I, order, N)`;
  `stmt(_, StepId, step_text, "...")`, `stmt(_, StepId, action, verb)`,
  `stmt(_, StepId, agent, who)`, `stmt(_, StepId, object, what)`.
- `stmt(_, StepB, after, StepA)`, `stmt(_, Step, precondition, "...")`,
  branches as `stmt(I, Step, if_then, Result)` with `meta(I, condition, "...")`,
  effects as `stmt(_, Step, effect, "...")`.
- Rule histories (when a rule changed): one statement per version with
  `meta(I, year, Y)` and the numeric parameter (section 3).
- Algorithms with numeric inputs: also write Horn rules computing them.

## 11. Convenience rules
Define `fact(S, P, O) :- stmt(_, S, P, O).` and
`fact_meta(S, P, O, K, V) :- stmt(I, S, P, O), meta(I, K, V).` Name any further
helper rules after the relation they expose (`won_in_year/3`, `born_in_year/2`).
