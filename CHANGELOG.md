# Changelog

## 0.1.0 (unreleased)

First version.

- Collects responses from OpenAI-compatible and Anthropic APIs under a spending cap, and resumes where it stopped.
- Imports JSONL and Inspect logs, both `.eval` and JSON.
- Measures the most common answer, matching, effective and distinct answers, error rates and the kind of error, with intervals.
- Says whether asking again and keeping the most common answer would help, from the responses already collected.
- Searches for repeated wording and measures it on responses that did not suggest it.
- Shows every response as a dot, packed with the ones that gave the same answer, and saves that picture as a PNG.
- Reports in the terminal, as one offline HTML page, as JSON and as CSV. Checks limits in CI.
