# Rank candidates from reviewed evidence

From the skill directory, use a merged report or normalized CSVs. Choose fresh private output names to keep prior reports intact.

```sh
python3 -B scripts/score_prospects.py /private/merged.json --evidence /private/reviews.json
python3 -B scripts/score_prospects.py --csv /private/a.csv /private/b.csv \
  --site studio.example --competitors alpha.example beta.example --existing prior.example
```

Either command prints a JSON report with site, coverage and ranked candidates. Without reviews, the ranking prioritizes pages to investigate. It cannot authorize outreach. Use separate inputs for each site's history.

## CSV input

Use comma-separated UTF-8 files with headers. Map vendor columns first. Include the two absolute HTTP(S) URLs for every current link. Optional columns are anchor, provider and first_seen. Keep lost links out of this import. One file may cover multiple competitors.

```csv
source_url,target_url,anchor,provider,first_seen
https://journal.example/list,https://alpha.example/study,Trial results,Example,2026-02-01
https://journal.example/tools,https://beta.example/app,Calculator,Example,2026-03-08
```

A row targeting your own site excludes the referring domain. Supply other known referring domains via `--existing`. An unrelated destination is an input error. The importer ignores leading www, keeps other referring subdomains distinct, and includes destination subdomains under a rival's scope. It requires two distinct rivals per source when comparing multiple rivals. A single-rival run has no pair coverage. CSV pair coverage only means each rival was represented in the exports. It cannot establish completeness.

## Editorial evidence

Review the public source page before recording a citation. Keep the reviewed URLs and the benefit for the publisher's readers together. Supply one current review per host. A provider record or an unverified mention alone cannot establish a citation.

```json
{
  "journal.example": {
    "source_url": "https://journal.example/list",
    "target_url": "https://alpha.example/study",
    "verified": true,
    "relevant": true,
    "reader_benefit": "Readers can compare trial results by cohort.",
    "paid": false,
    "farm": false,
    "opt_out": false,
    "already_linked": false
  }
}
```

These are local prioritization points, independent of DR or any provider metric.

| Evidence | Points |
| --- | ---: |
| Distinct competitors cited | 10 each, capped at 30 |
| Reviewed citation with matching publisher and rival URLs | 35 |
| Explicitly relevant topic | 20 |
| Concrete reader benefit supplied | 15 |

Paid placements, link farms, known opt-outs, existing links and explicitly irrelevant topics score zero. Only a verified citation, positive topic match and nonempty benefit together can qualify a draft. Review flags are user or agent observations. The scorer checks URL scope and field types offline. It never verifies claims over the network. Review the contact history before drafting and always respect refusals. Candidates sort by eligibility first, then points descending and hostname ascending.

## Optional authority screen in weekly reports

To use the original author's heuristic, set `"use_dr_grid": true` and a measured numeric `ahrefs_dr` in the project profile and include each publisher's `ahrefs_dr` in its review. The weekly report holds drafts if either rating is missing or below 10, or if the publisher exceeds three times the site's rating. It suggests a contribution when both are at least 20, and a citation otherwise. The standalone evidence score stays independent. Never convert a different provider metric into DR. These thresholds are editorial preferences and have no guarantee of search performance.
