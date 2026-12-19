# Changes

ProEthica is a research prototype. Its case data change when the extraction improves and when the extracted relations are checked against the opinions of the Board of Ethical Review. This page lists the changes that alter what the case pages show, newest first, by the date of the change to the data. Figures and examples in publications show the data of their date of writing; each **Obligation Conflicts** page states the date of the case version it shows.

## 2026-12-19

### Resolutions Without Defeat

An earlier automatic classification had marked 63 resolutions in 37 cases as settled without defeat, either by limiting the scope of a duty (specification) or by finding that two duties did not collide (dissolution), and each of these cases showed an **Obligation Conflicts** page. A reading of the Board opinions found 14 specifications in 7 cases, where the Board limits the scope of one obligation so that another obligation of the same agent applies; the other classifications were removed. Each specification names its two obligations and the limited one (`concernsObligation`, `limitsScopeOf`) and quotes the Board sentence it rests on. The kind dissolution was withdrawn, since a finding that two duties do not collide resolves no conflict. **Obligation Conflicts** pages now appear for 18 cases instead of 48. [Defeasibility View](viewing/defeasibility.md)

### Comparison Across Cases

The closest matches of a conflict are ranked only among cases that share at least one duty type with it. The table of duty types also lists the resolutions without defeat and shows how the Board resolved each pair: one duty prevailed, or a scope was limited.

### Timelines

The timeline of a case shows only what occurred in the case. Actions and events that the opinion prescribes, projects, mentions as context or cites from earlier cases remain in the case data but are no longer placed on its timeline (169 in 60 cases).

### Extraction of New Cases

The extraction of the relations between obligations keeps a relation only when it quotes the Discussion or Conclusions of the Board, and the extraction of the timeline records whether an action or event occurred in the case.

## 2026-12-18

### Obligation Conflicts Checked Against the Board Opinion

The relations between obligations (`competesWith`, `prevailsOver`, `defeasibleUnder`) of the 40 cases that carried them or were candidates for them were checked against the Discussion and Conclusions of the Board. A relation is kept where the Board treats two duties of the same agent as calling for incompatible responses; `prevailsOver` records the duty the Board holds to govern, and `defeasibleUnder` the circumstance under which the other duty gives way. Relations that the opinion does not support in this way were removed, among them relations between duties of different agents and relations between duties that the Board finds jointly met. The relations now cover 11 cases (66 triples) instead of 26 (165). The core ontology (`proethica-core` 2.10.25) states that both duties of a pair bind the same agent, and validation rules check the relations of every case. [Ontology Properties](concepts/ontology-properties.md)
