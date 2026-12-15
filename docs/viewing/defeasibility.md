# Defeasibility View

Choose **Obligation Conflicts** on a case to inspect competing duties and any resolution the Board reached. The link appears when the committed case ontology includes a conflict or a finding that limits a duty or dissolves the apparent conflict. [Inspect the obligations in Case 24-1](/cases/8/defeasibility)

## Read the resolution

Under **How this case resolved it**, identify the two obligations and the circumstances of the decision. ProEthica records their relationship through three ontology properties.

| Property | How to read it |
| --- | --- |
| `competesWith` | The two obligations are in tension. The relation is symmetric. |
| `prevailsOver` | The first obligation takes precedence over the second in this case. |
| `defeasibleUnder` | The yielding obligation gives way under the specified State. |

When a State is available, the view names it beneath the obligations. An open tension lists the two duties when no resolution has been recorded. The OntServe link beside a recorded resolution opens the triple and its supporting evidence. **What the board concluded** gives the findings recorded from the opinion. [Ontology Properties](../concepts/ontology-properties.md)

### Resolved Without Defeat

Sometimes the Board resolves an apparent conflict by specifying the limits of a duty (**specification**) or by finding that the conflict disappears on the facts (**dissolution**). **Resolved without defeat** shows the passage and associated conclusion when the case records either form of resolution.

## Compare cases

Under **How comparable cases resolved this and related tensions**, read the prevailing and yielding duty types together. **Same tension** means both duty types match, including related classes in the ontology hierarchy. The duties may prevail in the same order or the opposite order. **Related tension** means one type recurs against a different duty.

In the stormwater case, **Same tension** includes two opinions about reporting a hazard. In 89-7, the Board concluded that the engineer should have reported building safety violations to the authorities. In 97-13, the engineer could withhold a report to another authority as long as the responsible public agency took prompt corrective action. [Case 89-7, Board opinion](https://www.nspe.org/career-growth/ethics/board-ethical-review-cases/duty-report-safety-violations) · [Case 97-13, Board conclusion 2 (PDF)](https://www.nspe.org/sites/default/files/Ber97-13-app.pdf#page=4)

The instance-level comparison ranks matches to the particular obligations and circumstances of this case. The prevailing and yielding obligations together account for 70% of the comparison and the State context accounts for 30%. ProEthica shows up to five other cases with scores of at least 0.45. Follow the case link to read the other Board opinion before interpreting the comparison. [How ProEthica records the edges](../admin-guide/architecture.md#edge-materialization)
