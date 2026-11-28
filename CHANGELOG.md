# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). ducta_ai is pre-alpha.

## [Unreleased]

### Added

- The AI layer (drafting, fixing and reviewing pipelines with a model, intents
  compiled by a model, Architect, Sentinel), the REST API and the web app, moved
  from Ducta 0.4.0 (ADR 0001): `ducta_ai.ai`, `ducta_ai.server`, `ui/`.
- The `ducta-ai` command: what `ducta ai`, `ducta ui`, `ducta server` and the model
  step of `ducta compile` were.
- `tests/test_ducta_boundary.py`: the internal Ducta modules ducta_ai still imports,
  listed; the list may only shrink.
