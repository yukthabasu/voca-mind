# Voca Mind - Private AI Memory

## Purpose

Optional, consent-controlled personalization for
Voca Mind's listening-first AI companion.

## Implemented features

- Memory disabled by default.
- Explicit user consent before enabling memory.
- Explicit consent for every saved memory.
- Preference, personal context, ongoing concern
  and goal categories.
- Maximum 100 saved memories per account.
- Maximum 1000 characters per memory.
- Relevant keyword-based retrieval.
- Maximum four memories per AI turn.
- Maximum 2000 memory-content characters per turn.
- Local Ollama generator integration.
- Dedicated Flutter memory management screen.
- Individual deletion and clear-all controls.
- Disable-and-delete functionality.
- Consent-version rotation after deletion.
- Client account isolation.
- Guardian, professional and administrator
  memory API access restrictions.

## Safety and privacy

Crisis interception and eligible human takeover
take priority over personalized AI generation.

Saved memories are treated as untrusted contextual
data rather than system instructions.

The implemented private memory context is not
passed to the external OpenAI generator.

Memory is not automatically extracted from chats.

Disabling memory deletes saved memory records
from the active database.

Memory deletion does not delete previous chats,
existing generated responses or backup archives.

## Remaining limitations

- Prompt instructions cannot guarantee resistance
  to malicious saved-memory content.
- Actual local model behavior needs further testing.
- In-flight AI requests may already contain memory
  when consent is withdrawn.
- PostgreSQL concurrency needs further validation.
- Automated Flutter widget tests use fake gateways.
- Authenticated Android-to-backend memory workflows
  require end-to-end verification.
- Database backup restoration has not been tested.
- End-to-end encryption is not implemented.
- Production security and clinical safety reviews
  remain necessary.

This feature is part of a development prototype,
not a clinically validated mental health service.
