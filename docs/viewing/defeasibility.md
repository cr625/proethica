# Defeasibility View

Choose **Obligation Conflicts** on a case to inspect competing duties and any resolution the Board reached. The link appears when the committed case ontology includes a conflict or a finding that limits the scope of a duty. The line beneath the case title gives the date and the OntServe version of the case data that the page shows; [Changes](../changes.md) lists the changes to the data. [Inspect the obligations in Case 24-1](/cases/8/defeasibility)

## Read the resolution

Under **How this case resolved it**, identify the two obligations and the circumstances of the decision. ProEthica records their relationship through three ontology properties.

| Property | How to read it |
| --- | --- |
| `competesWith` | Two obligations of the same agent are in tension. The relation is symmetric. |
| `prevailsOver` | The first obligation takes precedence over the second in this case. Precedence implies competition. |
| `defeasibleUnder` | The yielding obligation gives way under the specified State. |

When a State is available, the view names it beneath the obligations. An open tension lists the two duties when no resolution has been recorded. The OntServe link beside a recorded resolution opens the triple and its supporting evidence. **What the board concluded** gives the findings recorded from the opinion. [Ontology Properties](../concepts/ontology-properties.md)

### Resolved Without Defeat

Sometimes the Board resolves an apparent conflict by limiting the scope of one duty, so that the other applies (**specification**). **Resolved without defeat** shows one card for each pair of obligations of the same agent that the case resolves in this way, naming the obligation whose scope the Board limits and the obligation that therefore applies. The card lists the conclusions whose resolutions settle the pair, the Board conclusions before those of the analysis, and quotes the sentence of the Board opinion on which the reading rests, with the section it comes from.

| Property | How to read it |
| --- | --- |
| `concernsObligation` | The resolution settles an apparent conflict between this obligation and one other obligation of the same agent. |
| `limitsScopeOf` | The Board limits the scope of this obligation, so the other obligation of the resolution applies. |

Each pair was checked against the Board's own text; the quoted sentence is kept as the provenance of the link. A resolution that relates a single duty, or a duty and an interest that is not a duty, records no form of resolution and does not appear here. Neither does a finding that two duties do not collide on the facts, since no conflict is resolved there.

## Compare cases

Under **How comparable cases resolved this and related tensions**, read the two duty types of each case together with **How the board resolved it there**. A row resolved by one duty prevailing shows the duty type that prevailed and the one that yielded; a row resolved without defeat shows the type that applied and the one whose scope was limited. **Same tension** means both duty types match, including related classes in the ontology hierarchy. The duties may prevail in the same order or the opposite order, or the other case may settle the same pair without defeat. **Related tension** means one type recurs against a different duty.

A case without a resolved conflict compares its own pair in the same table: the pair of its resolution without defeat, or the two duties of an open tension.

In the stormwater case, **Same tension** lists four opinions in which a safety duty prevails over the faithful agent duty. In 89-7, the Board concluded that the engineer should have reported building safety violations to the authorities. In 18-9, the engineer should withdraw from the project if the client refuses to build to the higher storm-surge standard. [Case 89-7, Board opinion](https://www.nspe.org/career-growth/ethics/board-ethical-review-cases/duty-report-safety-violations)

For a case whose conflict was resolved by one duty prevailing, the instance-level comparison ranks matches to the particular obligations and circumstances of this case. The prevailing and yielding obligations together account for 70% of the comparison and the State context accounts for 30%. ProEthica shows up to five other cases that share at least one duty type with this case and score at least 0.45. Follow the case link to read the other Board opinion before interpreting the comparison. [How ProEthica records the edges](../admin-guide/architecture.md#edge-materialization)
