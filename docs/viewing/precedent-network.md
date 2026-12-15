# Precedent Network

Choose **Find Similar** on a case to see other opinions ranked against it. From **Case Relations** > **Similar Cases**, select a source opinion and choose **Find Similar Cases**. [Compare Case 24-1 with other opinions](/cases/precedents/?case_id=8)

## Read a similarity score

Under **Retrieval Scores**, read the weight and contribution of each factor. In the example below, D-tuple similarity is 60%. At a weight of 0.40, it accounts for 24 of the 52.8 points.

| Factor | Weight | What ProEthica compares |
| --- | ---: | --- |
| D-tuple Similarity | 40% | The nine ethical components, including the roles, duties and actions in each case. |
| Provision Overlap | 25% | The intersection of the cases' cited Code provisions divided by their union. |
| Outcome Alignment | 15% | Agreement between the recorded Board outcomes. |
| Subject Tags | 10% | The intersection of the NSPE subject tags divided by their union. |
| Tension Overlap | 10% | Similarity between the cases' descriptions of ethical tensions. |

![Retrieval Scores showing the five factors, their weights and their contributions for one match](../assets/images/screenshots/precedent-discovery-content.png)

Open **D-tuple breakdown** to see which individual components contributed. **Section-based comparison** shows similarities for Facts and Discussion separately. Only the five factors in the table enter the ranking. Open a matched opinion to check whether the circumstances that mattered to the Board also apply to the source case.

### How the AAAI paper evaluated retrieval

Of the 119 opinions in the study, 93 cited at least one other opinion in the collection, for 228 citations in total. Each of the 93 served as a query against the other 118. Recall@20 is the fraction of cited opinions that appeared in the first 20 results, averaged across queries.

The authors compared three representations of case content. Recall@20 was 53.6% for Facts and Discussion, 57.7% for the nine components combined and 55.4% for a weighted average of similarities across component types. All three rankings also used provision overlap, outcome alignment and subject tags. [Published retrieval study (ICCBR 2026)](https://doi.org/10.1007/978-3-032-33865-5_13)

**Find Similar** on the site adds **Tension Overlap** to those four factors.

## Explore the network

Choose **Case Relations** > **Similarity Network**. Select a node to inspect a case or an edge to inspect the relationship between two cases. Green nodes indicate an ethical outcome, red an unethical outcome, orange a mixed outcome and gray an unclear one. Use **Min** to change the threshold, **Layout** to rearrange the graph and **Hide unconnected** to show only cases with connections. [Open the Similarity Network](/cases/precedents/network)

Use **D-tuple**, **Provisions** or **Tags** to examine a particular source of similarity. The adjacent tag menu restricts the graph to a subject such as **Employer**. Under **Entity overlap**, choose a component such as **O** for Obligations to see which cases share entity labels of that type. Select an edge to read the labels.

![Similarity Network filtered to Employer, showing Case 24-1 and two other connected opinions](../assets/images/screenshots/similarity-network-content.png)

## Follow a Board citation

Choose **Case Relations** > **Lineage Graph** to follow citations recorded from the opinions. An arrow runs from the citing case to the earlier opinion it cites. Select a case and adjust **Depth** to trace more than one citation. For the references in one opinion, open **Precedents** in its synthesis. [Open the Lineage Graph for Case 24-1](/cases/precedents/lineage?case_id=8)
