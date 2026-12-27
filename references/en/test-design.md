# Test-Design Techniques for Web Testing

**Language:** [RU](../test-design.md) | **EN**

Every `plan.json` must record chosen techniques in `design`: technique → target feature/field → produced case IDs.

## Technique Selection by `input_type`

| `input_type` | Core | Add when relevant |
|---|---|---|
| `url` | `smoke`, `exploratory`, `use_case`, `risk_based`, `error_guessing` | inputs → `equivalence_partitioning`, `boundary_value`, `decision_table`; multi-step flows → `state_transition`; entities → `crud`; layout/screens → `ui_usability`, `compatibility` |
| `test_case` | `use_case` (as written), `decision_table`, `boundary_value`, `regression` | negative variants → `error_guessing` |
| `requirements` | `use_case` (one per acceptance criterion), `decision_table`, `equivalence_partitioning`, `state_transition` | many parameters → `pairwise`; permissions → `security` |
| `bug_report` | `regression` (repro & env), `error_guessing` (similar areas), `state_transition` | post-fix neighboring flows → `regression` |
| `checklist` | `use_case` per item, `error_guessing` | — |

## Technique Cards (exact IDs in `scripts/case_structure.py`)

`smoke`, `use_case`, `equivalence_partitioning`, `boundary_value`, `decision_table`, `state_transition`, `pairwise`, `error_guessing`, `exploratory`, `risk_based`, `crud`, `regression`, `ui_usability`, `accessibility`, `security`, `performance`, `compatibility`.

## Writing Observable Expectations & Atomicity

- Specify concrete URL, text, counts, element state, or sorted values — never "works correctly".
- **One case = one assertion:** split functional checks (e.g., `scrollWidth <= clientWidth` at `390×844`) from visual polish (icon shape, spacing) so minor CSS issues do not hide passing functional behavior.
- Priorities: `P0` critical path, `P1` core & key negatives, `P2` secondary / boundaries / resilience, `P3` UI / usability / compatibility.
