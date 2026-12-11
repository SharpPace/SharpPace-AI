"""Curated e-commerce golden set + shared retrieval-eval helpers (Task 7.07).

A 28-case support corpus across distinct topics. Each case carries `content`
(the stored chunk text) and `query` (a natural-language paraphrase).

Two evals share this data:

* The **CI gate** (`test_retrieval_quality.py`) embeds with the deterministic
  `FakeEmbeddingProvider` and queries each chunk by its own `content`. Same text
  always yields the same unit vector, so the target chunk sits at cosine
  distance 0 and must rank first: recall@1 is exactly 1.0, with no flakiness and
  no AWS. This gate proves the end-to-end retrieve path — ANN search, the
  min-score filter, dedup, the per-document cap, top_k and label assignment —
  returns the correct nearest chunk and never drops or reorders it.

* The **nightly eval** (`test_retrieval_eval_real.py`) embeds with Bedrock and
  queries with the paraphrases, where only approximate recall is expected. It is
  skipped unless explicitly enabled, because it needs AWS and is non-deterministic;
  answer-quality judgement stays human (PRD.md §14).

The write/recall helpers are provider-agnostic, so the CI gate exercises exactly
the code the nightly eval runs — only the provider and the query text differ.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

from src.modules.knowledge.embeddings.provider import EmbeddingProvider
from src.modules.knowledge.retrieval import Retriever
from src.modules.knowledge.store.repository import ChunkRepository, StoredChunk


@dataclass(frozen=True)
class GoldenCase:
    topic: str  # unique id; stored as the citation title so a hit is identifiable
    content: str
    query: str


CORPUS: list[GoldenCase] = [
    GoldenCase(
        "shipping_time",
        "Standard UK delivery takes three to five working days after dispatch.",
        "how long will standard delivery take to arrive",
    ),
    GoldenCase(
        "express_shipping",
        "Express next-day delivery is available on orders placed before 2pm.",
        "can I get my parcel tomorrow if I order now",
    ),
    GoldenCase(
        "free_shipping_threshold",
        "Delivery is free on all orders over fifty pounds to mainland addresses.",
        "how much do I need to spend to avoid paying for postage",
    ),
    GoldenCase(
        "international_shipping",
        "We ship to the EU, US and Canada; customs duties are paid by the customer.",
        "do you deliver abroad and who covers import taxes",
    ),
    GoldenCase(
        "track_order",
        "You can track your order from the link in your dispatch confirmation email.",
        "where do I find the tracking for my package",
    ),
    GoldenCase(
        "returns_window",
        "Unworn items can be returned within thirty days of delivery for a refund.",
        "how many days do I have to send something back",
    ),
    GoldenCase(
        "return_postage",
        "Return postage is free using the prepaid label inside your parcel.",
        "do I have to pay to return an item",
    ),
    GoldenCase(
        "refund_time",
        "Refunds are processed within five working days of us receiving the return.",
        "how long until the money is back on my card after a return",
    ),
    GoldenCase(
        "exchange_policy",
        "To exchange for a different size, place a new order and return the original.",
        "can I swap my purchase for another size",
    ),
    GoldenCase(
        "faulty_item",
        "Report a faulty item within the warranty period for a free replacement.",
        "my product arrived broken, what should I do",
    ),
    GoldenCase(
        "order_cancel",
        "Orders can be cancelled before dispatch from the orders page in your account.",
        "can I stop an order I just placed",
    ),
    GoldenCase(
        "change_address",
        "We can change a delivery address only before the order has been dispatched.",
        "I put the wrong address, can it still be updated",
    ),
    GoldenCase(
        "payment_methods",
        "We accept Visa, Mastercard, American Express, PayPal and Apple Pay.",
        "which cards and wallets can I pay with",
    ),
    GoldenCase(
        "payment_declined",
        "A declined card is usually a bank check; contact your bank "
        "or try another card.",
        "why was my payment rejected at checkout",
    ),
    GoldenCase(
        "discount_code",
        "Enter a promo code in the basket; only one code applies per order.",
        "where do I add a voucher and can I use two",
    ),
    GoldenCase(
        "gift_card",
        "Gift cards are delivered by email and never expire once purchased.",
        "do gift cards run out and how are they sent",
    ),
    GoldenCase(
        "size_guide",
        "Our size guide lists chest and waist measurements in centimetres per size.",
        "how do I know which size will fit me",
    ),
    GoldenCase(
        "stock_restock",
        "Out-of-stock items show a notify button that emails you when they return.",
        "how will I know when a sold-out product is back",
    ),
    GoldenCase(
        "account_password",
        "Reset a forgotten password from the login page using the reset link.",
        "I cannot log in because I forgot my password",
    ),
    GoldenCase(
        "account_delete",
        "You can request account deletion from the privacy section of your settings.",
        "how do I close my account for good",
    ),
    GoldenCase(
        "newsletter",
        "Unsubscribe from marketing emails using the link at the foot "
        "of any newsletter.",
        "how do I stop receiving promotional emails",
    ),
    GoldenCase(
        "loyalty_points",
        "Loyalty points earn one point per pound and convert to money off at checkout.",
        "how does the rewards points scheme work",
    ),
    GoldenCase(
        "price_match",
        "We price-match identical in-stock items from a list of approved UK retailers.",
        "will you match a cheaper price I saw elsewhere",
    ),
    GoldenCase(
        "vat_invoice",
        "A VAT invoice is available to download from each completed "
        "order in your account.",
        "where can I get a tax receipt for my purchase",
    ),
    GoldenCase(
        "pre_order",
        "Pre-order items are charged at purchase and ship on the stated release date.",
        "when am I billed for a pre-ordered product",
    ),
    GoldenCase(
        "click_collect",
        "Click and collect lets you pick up from a chosen store after an email alert.",
        "can I collect my order from a shop instead of delivery",
    ),
    GoldenCase(
        "damaged_in_transit",
        "If a parcel arrives damaged, keep the packaging and send us photographs.",
        "the box was crushed when it got here, what now",
    ),
    GoldenCase(
        "contact_support",
        "Our support team answers live chat and email from 9am to 6pm on weekdays.",
        "when can I reach a human on the help desk",
    ),
]


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


async def write_corpus(
    session,
    *,
    provider: EmbeddingProvider,
    organisation_id: str,
    knowledge_base_id: str,
    model_key: str,
) -> None:
    """Embed every case with `provider` and store it as its own source/document.

    One chunk per source, so the per-document cap never masks a miss: a failure
    to retrieve a topic is a genuine ranking miss, not a cap artefact.
    """
    async with session.begin():
        repo = ChunkRepository(session)
        for case in CORPUS:
            embedded = await provider.embed_text(case.content)
            await repo.replace_source_chunks(
                organisation_id=organisation_id,
                knowledge_base_id=knowledge_base_id,
                source_id=str(uuid.uuid4()),
                document_id=str(uuid.uuid4()),
                processing_version=1,
                model_key=model_key,
                chunks=[
                    StoredChunk(
                        index=0,
                        content=case.content,
                        token_count=max(1, len(case.content) // 4),
                        citation={"title": case.topic, "location": f"{case.topic}.md"},
                        content_sha256=_sha(case.content),
                        vector=embedded.vector,
                    )
                ],
            )


async def recall_at_k(
    retriever: Retriever,
    *,
    organisation_id: str,
    knowledge_base_id: str,
    model_key: str,
    use_paraphrase: bool,
    k: int,
) -> float:
    """Fraction of cases whose own chunk appears in the top-k retrieved evidence.

    The chunk is identified by its topic, carried through the citation title.
    """
    found = 0
    for case in CORPUS:
        query = case.query if use_paraphrase else case.content
        evidence = await retriever.retrieve(
            organisation_id=organisation_id,
            knowledge_base_ids=[knowledge_base_id],
            model_key=model_key,
            query=query,
        )
        if any(e.title == case.topic for e in evidence[:k]):
            found += 1
    return found / len(CORPUS)
