# Brief: a model assay dashboard

Build a single-page dashboard that reports a capability-versus-cost assay of
language models. It is an internal instrument for one reader, not a marketing
page, so density and legibility beat decoration.

Use exactly this data:

| model | lane | score | spread | $/task | s/call |
|---|---|---|---|---|---|
| alpha-flash | python | 0.92 | 0.04 | 0.0031 | 4.1 |
| alpha-flash | agentic | 0.50 | 0.35 | 0.0180 | 22.7 |
| beta-pro | python | 0.96 | 0.02 | 0.0290 | 9.8 |
| beta-pro | agentic | 1.00 | 0.00 | 0.1140 | 41.2 |
| gamma-lite | python | 0.71 | 0.21 | 0.0008 | 2.6 |
| gamma-lite | agentic | 0.00 | 0.00 | 0.0044 | 6.9 |
| delta-mini | python | 0.88 | 0.06 | 0.0052 | 5.4 |
| delta-mini | agentic | 0.75 | 0.25 | 0.0310 | 18.3 |

The centrepiece is a cost-versus-score scatter plot, drawn as inline SVG with a
logarithmic cost axis, where the models that are not beaten on both axes at once
are visibly distinguished from the ones that are. Label the points. Include a
sortable or clearly ordered table of the same data beneath it.

Spread is a first-class quantity here, not an error bar to hide: a cheap model
with a wide spread is often a worse buy than a dearer, steadier one, and the
design should make that visible rather than burying it in a column.

Requirements:

- [req] inline svg scatter plot of cost against score with a log cost axis
- [req] the non-dominated models are visually distinguished from the rest
- [req] a data table of all eight rows
- [req] spread shown as a visual quantity, not only a number
- [req] readable at 375px wide with no horizontal page scrolling
- [req] light and dark theme via prefers-color-scheme
- [contains] alpha-flash
- [contains] beta-pro
- [contains] gamma-lite
- [contains] delta-mini
- [contains] <svg
