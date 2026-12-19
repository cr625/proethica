# Defeasibility View

Choose **Obligation Conflicts** on a case to inspect competing duties and any resolution the Board reached. The link appears when the committed case ontology includes a conflict or a finding that limits a duty or dissolves the apparent conflict. [Inspect the obligations in Case 24-1](/cases/8/defeasibility)

## Read the resolution

Under **How this case resolved it**, identify the two obligations and the circumstances of the decision. ProEthica records their relationship through three ontology properties.

| Property | How to read it |
| --- | --- |
| `competesWith` | Two obligations of the same agent are in tension. The relation is symmetric. |
| `prevailsOver` | The first obligation takes precedence over the second in this case. Precedence implies competition. |
| `defeasibleUnder` | The yielding obligation gives way under the specified State. |

When a State is available, the view names it beneath the obligations. An open tension lists the two duties when no resolution has been recorded. The OntServe link beside a recorded resolution opens the triple and its supporting evidence. **What the board concluded** gives the findings recorded from the opinion. [Ontology Properties](../concepts/ontology-properties.md)

### Resolved Without Defeat

Sometimes the Board resolves an apparent conflict by specifying the limits of a duty (**specification**) or by finding that the conflict disappears on the facts (**dissolution**). **Resolved without defeat** shows the passage and associated conclusion when the case records either form of resolution.

## Compare cases

Under **How comparable cases resolved this and related tensions**, read the prevailing and yielding duty types together. **Same tension** means both duty types match, including related classes in the ontology hierarchy. The duties may prevail in the same order or the opposite order. **Related tension** means one type recurs against a different duty.

In the stormwater case, **Same tension** lists four opinions in which a safety duty prevails over the faithful agent duty. In 89-7, the Board concluded that the engineer should have reported building safety violations to the authorities. In 18-9, the engineer should withdraw from the project if the client refuses to build to the higher storm-surge standard. [Case 89-7, Board opinion](https://www.nspe.org/career-growth/ethics/board-ethical-review-cases/duty-report-safety-violations)

The instance-level comparison ranks matches to the particular obligations and circumstances of this case. The prevailing and yielding obligations together account for 70% of the comparison and the State context accounts for 30%. ProEthica shows up to five other cases that share at least one duty type with this case and score at least 0.45. Follow the case link to read the other Board opinion before interpreting the comparison. [How ProEthica records the edges](../admin-guide/architecture.md#edge-materialization)
