# Investment valuations

Account types default to cash. Classification and valuations use case-insensitive account names. The additive SQLite tables are created at initialization; existing transactions and snapshots are retained. Back up the database before upgrading real data.

A valuation represents the entire account at end of day, including all same-day flows. It supersedes earlier snapshots and same-day bank snapshots. Later transactions affect the calculated account value. A second valuation on the same date corrects that record. Market change between two valuations is the difference less intervening net account flows; it is not a transaction or a percentage return. Historical valuation records remain independent of budgets and cash-flow summaries.

No live quotes or security-level holdings are included.
