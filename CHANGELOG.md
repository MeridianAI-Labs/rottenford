# Changelog

## 0.1.0 (unreleased)

First version.

- Collects responses from OpenAI-compatible and Anthropic APIs under a spending cap, and resumes where it stopped.
- Imports JSONL and Inspect logs.
- Measures the most common answer, matching, effective and distinct answers, error rates and the kind of error, with intervals.
- Searches for repeated wording and measures it on responses that did not suggest it.
- Reports in the terminal, as one offline HTML page, as JSON and as CSV. Checks limits in CI.
