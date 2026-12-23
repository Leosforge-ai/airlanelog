# Disclosures: what is filled in, how it is flagged and how accurate it is

Owner rule (2026-12-23): whenever missing information is filled in, say so in the documentation and next to the
value in the site. The list below is the single registry (`airlanelog.disclosure.KINDS`). A leg carries its kinds in
`fill_kinds`, an aggregate carries the share of its legs per kind in `pct_fill_<code>`, and every Gold sidecar and
static file carries a `disclosure` block with the plain-language text and the count of legs per kind. A check
(`disclosure.verify_gold`) refuses to export a Gold view that shows a derived value without its flag.

All accuracy figures are **measurements on one day (2026-12-18, 39,821 legs)** of the changes a filling causes, produced by
`python -m airlanelog.uncertainty` (see METHODOLOGY, uncertainty and accuracy). None of them is a validation against
measured fuel, because no measured fuel from operators is available.

__KIND_TABLE__
