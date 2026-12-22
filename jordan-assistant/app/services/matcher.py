"""Scenario matching — exact parity with the Apps Script source.

Algorithm (preserved exactly):
1. Normalise: lowercase, replace any character that is not a Unicode letter,
   digit or % with a space, collapse whitespace.
2. Chat: exact normalised match first (unique wins); then keyword match (all
   keyword tokens present, unique wins).  Ambiguous → no match.
3. Email: normalised subject phrase present AND all body keyword tokens present,
   unique wins.
4. Gmail question: try email match; if subject belongs to a known workflow but
   no full match, return None; else try chat match on first line, then full body.
5. Unknown / ambiguous → fallback reply.
6. Template placeholders: first_name, sender_name, sender_email, sender_title,
   sender.  Unknown placeholders are left unchanged.
"""

from __future__ import annotations

import re
from typing import Any, Optional

try:
    import regex as _re_module  # supports \p{L}\p{N}
    _PATTERN = _re_module.compile(r'[^\p{L}\p{N}%]+')

    def normalize(value: str) -> str:
        return _PATTERN.sub(' ', str(value or '').lower()).strip()

except ImportError:
    # Fallback: covers ASCII + common Latin-script letters via \w
    _FALLBACK = re.compile(r'[^\w%]+', re.UNICODE)

    def normalize(value: str) -> str:  # type: ignore[misc]
        return _FALLBACK.sub(' ', str(value or '').lower()).strip()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _all_keywords_present(text: str, keywords: list[str]) -> bool:
    if not keywords:
        return False
    words = set(normalize(text).split())
    return all(
        (norm_kw := normalize(kw)) and all(w in words for w in norm_kw.split() if w)
        for kw in keywords
    )


def _unique(items: list[Any]) -> Optional[Any]:
    return items[0] if len(items) == 1 else None


# ---------------------------------------------------------------------------
# Public matching functions
# ---------------------------------------------------------------------------

METHOD_EXACT = 'exact'
METHOD_KEYWORD = 'keyword'
METHOD_SUBJECT = 'subject_and_keywords'
METHOD_FALLBACK = 'fallback'


def match_chat_detailed(question: str, scenarios: list[dict]) -> tuple[Optional[dict], Optional[str]]:
    """Return (scenario, method) for the unique chat match, or (None, None).

    method is 'exact' (whole question) or 'keyword'. Keywords of one scenario are
    only tried when no scenario matches the whole question, and a keyword hit that
    is shared by more than one scenario is ambiguous, so it matches nothing.
    """
    norm_q = normalize(question)

    exact = [s for s in scenarios
             if normalize(s.get('match', {}).get('text', '')) == norm_q]
    if exact:
        hit = _unique(exact)
        return (hit, METHOD_EXACT) if hit else (None, None)

    kw = [s for s in scenarios
          if _all_keywords_present(question, s.get('match', {}).get('keywords', []))]
    hit = _unique(kw)
    return (hit, METHOD_KEYWORD) if hit else (None, None)


def match_chat(question: str, scenarios: list[dict]) -> Optional[dict]:
    """Return the unique chat scenario that matches question, or None."""
    return match_chat_detailed(question, scenarios)[0]


def match_email(subject: str, body: str, scenarios: list[dict]) -> Optional[dict]:
    """Return the unique email scenario that matches subject+body, or None."""
    norm_subj = normalize(subject)
    matches = []
    for s in scenarios:
        expected = normalize(s.get('match', {}).get('subject_contains', ''))
        if not expected:
            continue
        if f' {expected} ' not in f' {norm_subj} ':
            continue
        if _all_keywords_present(body, s.get('match', {}).get('body_keywords', [])):
            matches.append(s)
    return _unique(matches)


def match_gmail_question(subject: str, body: str, questions: dict) -> Optional[dict]:
    """Full Gmail matching: email workflow first, fallback to chat on body."""
    return match_gmail_detailed(subject, body, questions)[0]


def match_gmail_detailed(subject: str, body: str, questions: dict) -> tuple[Optional[dict], Optional[str]]:
    """Like match_gmail_question but also returns how the message matched."""
    email_scenarios = questions.get('email', [])
    chat_scenarios = questions.get('chat', [])

    workflow = match_email(subject, body, email_scenarios)
    if workflow:
        return workflow, METHOD_SUBJECT

    # If the subject belongs to a known email workflow but didn't fully match,
    # do not fall through to a different scenario.
    norm_subj = normalize(subject)
    is_workflow_subject = any(
        (expected := normalize(s.get('match', {}).get('subject_contains', '')))
        and f' {expected} ' in f' {norm_subj} '
        for s in email_scenarios
    )
    if is_workflow_subject:
        return None, None

    first_line = next(
        (line.strip() for line in body.split('\n') if line.strip()),
        ''
    )
    hit, method = match_chat_detailed(first_line, chat_scenarios)
    if hit:
        return hit, method
    return match_chat_detailed(body, chat_scenarios)


# ---------------------------------------------------------------------------
# Template rendering
# ---------------------------------------------------------------------------

_PLACEHOLDER_PATTERN = re.compile(
    r'\{(first_name|sender_name|sender_email|sender_title|sender)\}'
)


def render_template(text: str, context: dict[str, str]) -> str:
    return _PLACEHOLDER_PATTERN.sub(
        lambda m: context.get(m.group(1), m.group(0)),
        str(text or '')
    )


def render_deep(value: Any, context: dict[str, str]) -> Any:
    """Render {placeholders} in every string of a nested dict/list (trace, goal, ...)."""
    if isinstance(value, str):
        return render_template(value, context)
    if isinstance(value, list):
        return [render_deep(v, context) for v in value]
    if isinstance(value, dict):
        return {k: render_deep(v, context) for k, v in value.items()}
    return value


def sender_context(email: str, display_name: str = '', directory: Optional[dict] = None) -> dict[str, str]:
    """Placeholder values for one sender.

    `directory` is the Google Directory entry (name, first_name, title) when one was
    found; otherwise the name comes from the From header / email address and the
    title is the workspace domain, as the scenario JSON specifies.
    """
    email = email.lower().strip()
    directory = directory or {}
    local = re.sub(r'[._-]+', ' ', email.split('@')[0])
    name = (directory.get('name') or '').strip() or display_name.strip() or ' '.join(
        w.capitalize() for w in local.split()
    )
    parts = name.split()
    first = (directory.get('first_name') or '').strip() or (parts[0] if parts else name)
    domain = email.split('@')[1] if '@' in email else 'vriodigital.com'
    return {
        'first_name': first,
        'sender_name': name,
        'sender_email': email,
        'sender_title': (directory.get('title') or '').strip() or domain,
        'sender': email,
    }


DEFAULT_FALLBACK_TEXT = (
    "I don't have a confirmed answer for that in Northline's data or my role context, "
    "so I have passed it to Nishant Srivastav rather than guess."
)


def fallback_reply(questions: Optional[dict] = None) -> dict:
    """The configured `fallback_reply` (text, context_weave_tag); defaults if absent."""
    fb = (questions or {}).get('fallback_reply') or {}
    return {
        'text': (fb.get('text') or '').strip() or DEFAULT_FALLBACK_TEXT,
        'context_weave_tag': fb.get('context_weave_tag') or 'Passed',
        'delay_seconds': fb.get('delay_seconds'),
    }


def fallback_text(questions: Optional[dict] = None) -> str:
    return fallback_reply(questions)['text']


def scenario_details(
    scenario: Optional[dict],
    questions_version: Optional[str],
    questions: Optional[dict] = None,
) -> dict:
    return {
        'scenarioId': scenario.get('id') if scenario else None,
        'scenarioVersion': questions_version,
        'dataMode': 'DEMO_FIXTURE',
        'contextWeaveTag': (
            (scenario or {}).get('context_weave', {}).get('inbox_tag', 'Unmatched')
            if scenario else fallback_reply(questions)['context_weave_tag']
        ),
        'scenarioTemplate': (scenario or {}).get('context_weave'),
    }


def build_trace(
    scenario: Optional[dict],
    context: dict[str, str],
    method: Optional[str],
    questions: Optional[dict] = None,
) -> dict:
    """"How Jordan handled this": the scenario's trace with placeholders rendered.

    Adds the matching method and, for a refusal or fallback, why nothing was guessed.
    Contains no tokens or secrets: only what the scenario JSON and the sender's
    public directory details provide.
    """
    if scenario is None:
        return {
            'who': f"{context['sender_name']}, {context['sender_title']}.",
            'matched': [f"Sender {context['sender_email']}"],
            'topic': 'Not recognised',
            'want': 'Unclear',
            'decision': 'No scenario matched, so the configured fallback reply was sent. Nothing was guessed.',
            'matchMethod': METHOD_FALLBACK,
        }
    raw = ((scenario.get('context_weave') or {}).get('conversation') or {}).get('trace_of_the_reply') or {}
    trace = render_deep(raw, context)
    trace['matchMethod'] = method
    if (scenario.get('context_weave') or {}).get('inbox_tag') == 'Refused':
        trace.setdefault('refusal_reason', trace.get('decision') or 'Declined: no confirmed source, so Jordan did not guess.')
    return trace
