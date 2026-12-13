"""Conservative grounding of public copy: approved text is the facts oracle."""

import re

from pms_api.ai.responses import ProviderError

GENERIC = "Liên hệ khách sạn để được tư vấn cho kỳ lưu trú của bạn."


def approved_fragments(snapshot):
    facts = snapshot.get("facts") or {}
    values = [facts.get(key, "") for key in ("publicName", "description", "address", "facts")]
    original = snapshot["document"]
    values += [original["seo"]["description"]]
    values += [s["body"] for s in original["sections"]]
    return {
        s.strip()
        for value in values
        for s in re.split(r"[\n;]+", value)
        if s.strip() and "{{" not in s
    } | {GENERIC}


def ground_copy(document, snapshot):
    """LLM may arrange blocks, but factual body copy must quote approved fragments.

    This intentionally sacrifices free paraphrasing to make unsupported claims
    rejectable without another LLM. Missing facts become visible draft markers and
    block publication. The user may edit and approve additional copy manually.
    """
    allowed = approved_fragments(snapshot)
    original = snapshot["document"]
    safe_headings = {s["heading"] for s in original["sections"]}
    from .documents import SECTION_TYPES, initial_document

    safe_headings.update(
        s["heading"] for s in initial_document(original["brand"]["name"])["sections"]
    )
    for section in document["sections"]:
        pieces = [s.strip() for s in re.split(r"[\n;]+", section["body"]) if s.strip()]
        if any(
            piece not in allowed and not re.fullmatch(r"\{\{[^{}]{1,160}\}\}", piece)
            for piece in pieces
        ):
            raise ProviderError("unsupported_business_claim")
        if section["heading"] not in safe_headings:
            if section["type"] not in SECTION_TYPES:
                raise ProviderError("unsupported_business_claim")
            # Keep layout flexibility without displaying an unsupported business claim.
            default = next(
                s["heading"]
                for s in initial_document(original["brand"]["name"])["sections"]
                if s["type"] == section["type"]
            )
            section["heading"] = default
        if not section["body"] and section["type"] in {
            "rooms",
            "amenities",
            "offers",
            "contact",
            "about",
            "faq",
        }:
            section["body"] = "{{Bổ sung thông tin đã xác nhận}}"
    if document["seo"]["description"] and document["seo"]["description"] not in allowed:
        raise ProviderError("unsupported_business_claim")
    document["seo"]["title"] = original["seo"]["title"]
    document["cta"]["label"] = original["cta"]["label"]
    return document
