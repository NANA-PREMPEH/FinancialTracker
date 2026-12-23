# Equity Capital classification checkpoint

Created before implementation. The Equity Capital page already links recorded project expenses to capital, but the action is tucked among the controls for entering new movements. Its history shows the funding account without distinguishing initial capital from an owner top-up.

- Put classification of recorded project expenses first on each business line.
- Let the user pick an expense and identify initial capital, an owner top-up, reinvested profit, or spending from previously recorded contributions.
- Explain each choice and show the saved classification beside the linked expense.
- Reuse the existing reconciliation rules and verify wallet preservation and duplicate protection.

## Original transaction follow-up
Before implementation, confirmed that contributions must be marked on the recorded receipt itself. Store the business line and classification on that row, derive totals from its amount, and support changing or clearing the label without posting cash.

## Expense classification correction
Mark the saved expense as initial capital, owner top-up, or reinvested profit. Preserve the expense in spending reports, count its funding once, and keep earlier receipt classifications removable.

## Mixed funding checkpoint
Expense 5108 is a GHS 4,927 expense without a project or an existing equity allocation. Support a fixed owner-funded portion and derive the profit-funded remainder from the same expense. Verify GHS 2,842 plus GHS 2,085 through the edit form and capital totals.

## Reused capital checkpoint
Distinguish recovered principal from new owner money and reinvested profits. Keep the goods and shipping as their original separate expenses. Validate the GHS 5,452 batch across both expenses and preserve earlier two-source splits.
