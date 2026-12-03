"""Check drafts against the verified packet. The model does not get a vote here."""
import re

from .cases import match_case
from .prefs import banned_words, lengths
from .rules_text import NUMBERS, active_limits

EXACT_DATE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
    r"Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|"
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{4}\b",
    re.I,
)
MEETING_DURATION_ASK = re.compile(
    r"\b(?:"
    r"let['’]s\s+(?:catch up|meet|connect|talk)"
    r"|(?:can|could)\s+we\s+(?:catch up|meet|connect|talk)"
    r"|would you\s+(?:be free|be available|have time|be open)"
    r"|are you\s+(?:free|available)"
    r"|do you\s+have time"
    r")\b[^.!?\n]{0,40}"
    r"(?P<duration>15)\s+minutes?\s+this\s+week\b",
    re.I,
)
OBSERVATION = re.compile(
    r"^(?:I(?:'ve|’ve)? (?:see|seen|saw|noticed|read|heard)|(?:Seeing|Reading) about)\b|\bcaught my (?:eye|attention)\b",
    re.I,
)
SECURITY_LEAD = re.compile(r"(?im)^(?:[\w ]*[:,]\s*)?(?:security|regulat(?:ion|ory)|compliance|audit)\b")
SPONSOR_OFFER = re.compile(r"\b(?:could|would|shall|should|let's|lets|try|start|propose|offer|can we|open to|we can|devin can)\b", re.I)
SPONSOR_NARROW = re.compile(r"\b(?:pilot|small test|(?:single|one|scoped) (?:ticket|change|task))\b", re.I)
EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
PHONE = re.compile(r"(?<!\w)(?:\+\d|\(\d{3}\))\d[\d ().-]{6,}\d")
PILOT_TASK = re.compile(
    r"\b(?:pilot|ticket|scoped|(?:one|a|single) (?:named )?(?:migration|integration|service|task|workflow|change|module))\b",
    re.I,
)
SOURCE_LABELS = {"fetched", "snippet", "link-only"}
DRAFTABLE_LABELS = {"fetched", "snippet"}
OPENING_KINDS = {"first_email", "linkedin_note", "linkedin_message"}
ENGINEERING_CENTRES = {"technical_evaluator", "engineering_owner", "transformation", "champion"}
BANNED_POSITIONING = (
    (re.compile(r"\baccenture\b", re.I), "Do not claim a Cognition–Accenture partnership."),
    (re.compile(r"\binfosys\b.{0,40}\bembedded\b|\bembedded\b.{0,40}\binfosys\b", re.I),
     "Do not claim Cognition FDEs are embedded at Infosys."),
)


def word_count(text):
    return len((text or "").split())


def _sentences(text):
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text or "") if part.strip()]


def _unverified_figures(subject, text, sourced):
    approved_meeting_spans = {
        match.span("duration")
        for match in MEETING_DURATION_ASK.finditer(subject + "\n" + text)
    }
    known = set(NUMBERS.findall(sourced))
    unverified = set()
    for match in NUMBERS.finditer(subject + "\n" + text):
        if match.group(0) not in known and match.span() not in approved_meeting_spans:
            unverified.add(match.group(0))
    return unverified


def _body_lines(text, recipient):
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return lines


def _norm(text):
    return (text or "").replace("\u2019", "'").replace("\u2018", "'").casefold()


def banned_hits(text, words):
    """Case-insensitive. A single word also matches its inflections."""
    folded = _norm(text)
    hits = []
    for word in words:
        w = _norm(word).strip()
        if not w:
            continue
        if re.fullmatch(r"[\w-]+", w):
            stem = w[:-1] if w.endswith("e") and len(w) > 4 else w
            pattern = rf"(?<![\w-]){re.escape(stem)}[\w]*"
        else:
            pattern = rf"(?<![\w]){re.escape(w)}(?![\w])"
        if re.search(pattern, folded):
            hits.append(word)
    return hits


def body_words(text, given):
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if lines and lines[0].startswith("Hi ") and lines[0].endswith(","):
        lines = lines[1:]
    if lines and lines[-1] in {"Best,", "Thanks,"}:
        lines = lines[:-1]
    return sum(len(line.split()) for line in lines)


def lint_lengths(draft, text, given, preferences, rules):
    """Caps come from preferences.lengths (and any lower enabled rep rule for the first email)."""
    caps = lengths(preferences)
    kind, step, channel = draft.get("kind"), draft.get("step"), draft.get("channel")
    errors = []
    if kind == "first_email":
        limit, _ = active_limits(rules, preferences)
        floor = caps["first_email_min_words"]
        count = word_count(text)
        if count > limit:
            errors.append(f"First email is {count} words. The standing cap is {limit}.")
        if count < floor:
            errors.append(f"First email is {count} words. The minimum is {floor}.")
    elif kind == "follow_up" and step == "day3" and body_words(text, given) > caps["day3_max_words"]:
        errors.append(f"Day 3 body is {body_words(text, given)} words. The cap is {caps['day3_max_words']}.")
    elif kind == "follow_up" and step == "day7" and body_words(text, given) > caps["day7_max_words"]:
        errors.append(f"Day 7 body is {body_words(text, given)} words. The cap is {caps['day7_max_words']}.")
    elif kind == "linkedin_message" and word_count(text) > caps["linkedin_message_max_words"]:
        errors.append(f"LinkedIn message is {word_count(text)} words. The cap is {caps['linkedin_message_max_words']}.")
    if channel == "linkedin" and kind != "linkedin_message" and len(text) > caps["connection_note_max_chars"]:
        errors.append(f"LinkedIn note is {len(text)} characters. The cap is {caps['connection_note_max_chars']}.")
    return errors


def lint_draft(
    draft, *, facts, signals, people, rules, catalog, account, use_cases, context,
    preferences=None, allow_unqualified_opener=False,
):
    errors = []
    text = draft.get("text") or ""
    subject = draft.get("subject") or ""
    if not text.strip():
        return ["Draft is empty."]
    if EMAIL.search(text) or EMAIL.search(subject) or PHONE.search(text):
        errors.append("Draft contains an email address or phone number.")
    person = next((row for row in people if row["id"] == draft.get("recipient_id")), None)
    if person is None:
        errors.append("Draft recipient is not in the buying centre.")
        return errors
    if person.get("left_company"):
        errors.append("Recipient has left the company.")
    if not person.get("name"):
        errors.append("Recipient is a predicted role with no name. the rep picks a named person before drafting.")
        return errors
    given = person.get("given_name") or person["name"].split()[0]
    if not re.search(rf"\bHi {re.escape(given)},", text):
        errors.append(f"Greeting must use the full given name: Hi {given},")
    _, banned = active_limits(rules, preferences)
    errors.extend(lint_lengths(draft, text, given, preferences, rules))
    for phrase in banned_hits(subject + "\n" + text, banned_words(preferences) + banned):
        errors.append(f"Banned phrase: {phrase}")
    if "!" in subject or "!" in text:
        errors.append("No exclamation marks.")
    for pattern, message in BANNED_POSITIONING:
        if pattern.search(text):
            errors.append(message)
    if SECURITY_LEAD.search(subject + "\n" + text):
        errors.append("Security and regulation cannot lead a draft.")
    if EXACT_DATE.search(text):
        errors.append("Opening outreach keeps the exact date in the source record, not in the copy.")
    if subject and not 1 <= len(subject.split()) < 6:
        errors.append("Use a short subject, under six words.")

    by_id = {row["id"]: row for row in facts}
    signal_by_id = {row["id"]: row for row in signals}
    used = []
    for fact_id in draft.get("fact_ids") or []:
        fact = by_id.get(fact_id)
        if fact is None:
            errors.append(f"Unknown fact {fact_id}.")
            continue
        if fact.get("inference") or fact.get("status") in {"flagged", "excluded", "pending_review"}:
            errors.append(f"{fact_id} is inferred, flagged, or excluded and cannot be quoted.")
            continue
        label = fact.get("source_label")
        if label not in DRAFTABLE_LABELS:
            errors.append(
                f"{fact_id} is labelled {label or 'unlabelled'}. Only fetched or snippet sources can back a draft claim."
                if label else f"{fact_id} has no source label (fetched, snippet, or link-only)."
            )
            continue
        used.append(fact)
    sourced = "\n".join(f"{row.get('claim','')}\n{row.get('quote','')}\n{row.get('result','')}\n{row.get('prose','')}" for row in used)
    if draft.get("kind") == "follow_up" and draft.get("step") == "day3":
        sourced += "\n15 minutes this week"
    unverified = _unverified_figures(subject, text, sourced)
    if unverified:
        errors.append("Unverified figures: " + ", ".join(sorted(unverified)))

    lead = signal_by_id.get(draft.get("signal_id"))
    line = draft.get("personalised_line")
    opening = draft.get("kind") in {"first_email", "linkedin_note"}
    if opening and line in (None, ""):
        if "?" not in text:
            errors.append("No verified personalised line. Ask a question or leave the specific claim out.")
    elif opening:
        if (
            lead is None
            or lead.get("status") != "accepted"
            or (not lead.get("can_lead") and not allow_unqualified_opener)
        ):
            errors.append("The opener is not an accepted signal that is allowed to lead.")
        elif lead.get("copy_clause") is None and re.search(r"\byou're hiring\b", text, re.I):
            errors.append("The hiring clause is blank, so the draft cannot say they're hiring.")
        else:
            opener = _opening_sentence(text, given)
            if lead.get("signal_type") != "timing_trigger" and not OBSERVATION.search(opener):
                errors.append("After the greeting, introduce the news as a personal observation, such as ‘I see that …’.")
            anchors = [part for part in re.split(r"\W+", lead.get("claim") or "") if len(part) > 4]
            if anchors and not any(anchor.casefold() in text.casefold() for anchor in anchors[:6]):
                errors.append("The draft does not use the selected signal.")
        if line not in text:
            errors.append("personalised_line is not the line in the draft.")
        verified_blob = " ".join(f"{row.get('claim','')} {row.get('quote','')}" for row in used)
        if not any(token.casefold() in verified_blob.casefold() for token in line.split() if len(token) > 5):
            errors.append("Personalised line has no verified anchor. Leave it blank or ask a question.")
    for signal in signals:
        if signal.get("status") != "rejected":
            continue
        claim = signal.get("claim") or ""
        if len(claim) > 40 and claim.casefold() in text.casefold():
            errors.append(f"Draft quotes a rejected signal ({signal['id']}).")

    centre = person.get("centre")
    if centre in {"problem_owner", "budget_owner", "executive_sponsor"}:
        for sentence in _sentences(text):
            if SPONSOR_OFFER.search(sentence) and SPONSOR_NARROW.search(sentence):
                errors.append("Ask a sponsor about the outcome, not a scoped pilot or a single ticket.")
                break
    if centre in {"technical_evaluator", "engineering_owner"} and draft.get("kind") == "first_email":
        if not re.search(r"\?", text):
            errors.append("An engineering owner needs a question about a specific workflow.")

    fit = account.get("fit")
    kind = draft.get("kind")
    opening_branch = kind in OPENING_KINDS
    if opening_branch and fit not in {"strong", "mid", "weak"}:
        errors.append("Set account.fit to strong, mid, or weak, with fit_reason, before drafting an opener.")
    weak_branch = opening_branch and fit in {"mid", "weak"}
    proof_facts = [row for row in used if row.get("section") == "customer_proof"]
    chosen = None
    if weak_branch:
        if fit == "mid":
            case_metric = _catalog_figure_in(text, catalog) or _cited_catalog_figure_in(text, proof_facts, catalog)
            named_case = any(row["name"].casefold() in text.casefold() for row in catalog)
            qualitative_case = None
            if proof_facts and draft.get("include_case_study", True) and kind == "first_email":
                qualitative_case = _qualitative_case_after_focus(text, draft, proof_facts, catalog, centre)
            if case_metric:
                errors.append(f"Account fit is {fit}. Keep case examples qualitative, with no case-study figure.")
            elif (proof_facts or named_case) and qualitative_case is None:
                errors.append("A qualitative case example must use one same-run fetched customer proof after the focus signal and any required pilot task.")
            elif qualitative_case is not None:
                live = [row for row in proof_facts if str(row.get("url") or "").rstrip("/") == str(qualitative_case.get("url") or "").rstrip("/")]
                errors.extend(_live_proof(live, qualitative_case, account))
        elif proof_facts or _catalog_figure_in(text, catalog):
            errors.append(f"Account fit is {fit}. Lead with the focus signal and a pilot task, with no case-study figure.")
        if centre in ENGINEERING_CENTRES and kind == "first_email" and not PILOT_TASK.search(text):
            errors.append(f"Account fit is {fit}. Name a pilot task for this engineering owner or champion.")
    elif draft.get("include_case_study", True):
        chosen = match_case(
            catalog,
            industry=account.get("industry"),
            subsector=account.get("subsector"),
            use_cases=draft.get("use_cases", use_cases),
            context=draft.get("context", context),
            account_names=[account.get("name"), account.get("domain")],
            include=True,
        )
        if chosen and chosen["name"].casefold() not in text.casefold():
            errors.append(f"Selected case study {chosen['name']} is missing from the draft.")
        if chosen:
            live = [row for row in proof_facts if str(row.get("url") or "").rstrip("/") == str(chosen.get("url") or "").rstrip("/")]
            errors.extend(_live_proof(live, chosen, account))
            errors.extend(_scope(text, chosen, live, account.get("name") or ""))
    else:
        for row in catalog:
            if _figures(row) and row["name"].casefold() in text.casefold():
                errors.append("Case studies are off, so the customer result has to come out.")
    errors.extend(_cadence(draft, text, given))
    return errors


def lint_followups(drafts, catalog):
    """Day 3 uses a different published customer from the opening email."""
    names = [row["name"] for row in catalog]
    grouped = {}
    for draft in drafts:
        if draft.get("channel") == "email":
            grouped.setdefault(draft.get("recipient_id"), []).append(draft)
    errors = []
    for rows in grouped.values():
        first = next((row for row in rows if row.get("kind") == "first_email"), None)
        day3 = next((row for row in rows if row.get("step") == "day3"), None)
        if not first or not day3:
            continue
        shared = [name for name in names if name.casefold() in first["text"].casefold() and name.casefold() in day3["text"].casefold()]
        if shared:
            errors.append(f"Day 3 repeats {shared[0]} from the opening email.")
    return errors


def lint_swap(drafts):
    """Two recipients must not share a message once the name is swapped."""
    errors = []
    seen = {}
    for draft in drafts:
        if draft.get("kind") not in {"first_email", "linkedin_note"}:
            continue
        key = re.sub(r"\bHi [^,\n]+,", "Hi NAME,", draft.get("text") or "")
        channel = draft.get("channel")
        previous = seen.get((channel, key))
        if previous and previous != draft.get("recipient_id"):
            errors.append(f"{draft['id']} matches {previous} after the name is swapped.")
        seen[(channel, key)] = draft.get("recipient_id")
    return errors


def _opening_sentence(text, given):
    body = re.sub(rf"^Hi {re.escape(given)},\s*", "", text.strip(), flags=re.I)
    return re.split(r"(?<=[.!?])(?:\s|$)|\n", body, maxsplit=1)[0]


def _figures(row):
    texts = [row.get("result") or ""] + [item.get("text") or "" for item in row.get("results") or []]
    return [t for t in texts if re.search(r"\d", t)]


def _catalog_figure_in(text, catalog):
    for row in catalog:
        if row["name"].casefold() not in text.casefold():
            continue
        for sentence in _sentences(text):
            if row["name"].casefold() in sentence.casefold() and NUMBERS.search(sentence):
                return True
    return False


def _cited_catalog_figure_in(text, proof_facts, catalog):
    proof_urls = {str(row.get("url") or "").rstrip("/") for row in proof_facts}
    text_numbers = set(NUMBERS.findall(text))
    for row in catalog:
        if str(row.get("url") or "").rstrip("/") not in proof_urls:
            continue
        case_numbers = {
            number
            for figure in _figures(row)
            for number in NUMBERS.findall(figure)
        }
        if case_numbers & text_numbers:
            return True
    return False


def _qualitative_case_after_focus(text, draft, proof_facts, catalog, centre):
    if len(proof_facts) != 1:
        return None
    proof_url = str(proof_facts[0].get("url") or "").rstrip("/")
    case = next(
        (row for row in catalog if str(row.get("url") or "").rstrip("/") == proof_url),
        None,
    )
    line = draft.get("personalised_line") or ""
    folded_text = text.casefold()
    focus_start = folded_text.find(line.casefold()) if line else -1
    case_start = folded_text.find(str(case.get("name") or "").casefold()) if case else -1
    if case is None or focus_start < 0 or case_start < focus_start + len(line):
        return None
    if centre in ENGINEERING_CENTRES and draft.get("kind") == "first_email":
        pilot = PILOT_TASK.search(text)
        if pilot is None or pilot.start() >= case_start:
            return None
    return case


def _live_proof(live, case, account):
    """Proof is fetched live every run. The catalog is a fallback, labelled verify before use."""
    if not live:
        return [f"{case['name']} proof has no live customer_proof fact from {case.get('url')}. "
                "The catalog is a fallback: verify before use."]
    errors = []
    run_day = str(account.get("research_date") or "")[:10]
    if not any(str(row.get("date_checked") or "")[:10] == run_day for row in live):
        errors.append(f"{case['name']} proof was not checked in this run ({run_day}). Re-fetch the customer page.")
    return errors


def _scope(text, case, live, prospect):
    errors = []
    figures = set()
    for row in live:
        figures.update(NUMBERS.findall(" ".join(str(row.get(k) or "") for k in ("claim", "quote", "result"))))
    present = [number for number in figures if re.search(rf"(?<![\d.,]){re.escape(number)}(?![\d])", text)]
    if not present:
        errors.append(f"Quote the published {case['name']} figure exactly, or leave the proof out.")
        return errors
    for number in present:
        for sentence in _sentences(text):
            if not re.search(rf"(?<![\d.,]){re.escape(number)}(?![\d])", sentence):
                continue
            if case["name"].casefold() not in sentence.casefold():
                errors.append(f"The {number} figure must stay in a sentence that names {case['name']}.")
            if prospect and re.search(rf"\b{re.escape(prospect)}\b", sentence, re.I) and re.search(r"\b(?:would|will|could)\b", sentence, re.I):
                errors.append(f"The {case['name']} result was applied to {prospect}.")
    return errors


def _cadence(draft, text, given):
    if draft.get("channel") != "email":
        return []
    lines = _body_lines(text, given)
    if len(lines) < 3 or lines[0] != f"Hi {given}," or "Best," not in lines[-2:]:
        return ["Use the recipient’s greeting and close with Best."]
    body = lines[1:lines.index("Best,")]
    step = draft.get("step")
    if step == "day3":
        questions = sum(line.count("?") for line in body)
        if not (2 <= len(body) <= 3 and questions == 1 and body[-1].endswith("?") and re.search(r"\b15 minutes this week\b", body[-1], re.I)):
            return ["Day 3 needs two or three body lines and one ask for 15 minutes this week."]
    if step == "day7":
        if (len(body) != 1 or body[0].count("?") != 1 or not body[0].endswith("?")
                or len(body[0].split()) > 25 or re.search(r"https?://|\bminutes?\b|\bmeeting\b", body[0], re.I)):
            return ["Day 7 needs one short priority or referral question, with no proof and no meeting ask."]
    return []
