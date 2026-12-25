# Changelog

## Unreleased

- Establish a sanitized local application baseline without personal financial defaults.
- Add repository documentation, privacy exclusions and initial smoke tests.
- Import N26 account-activity CSV files into an existing bank account in an authenticated shared space, with rule-based category suggestions, explicit review, transactional deduplication and no retained raw statements.
- Reuse newly entered N26 import categories immediately in the other review rows through a native category dropdown; keep draft categories local to the review until confirmation.
- Learn exact N26 counterparty-category suggestions from explicit review choices, fill other untouched rows in the same statement, and preserve the learned mapping for future imports (optional, per shared space).
