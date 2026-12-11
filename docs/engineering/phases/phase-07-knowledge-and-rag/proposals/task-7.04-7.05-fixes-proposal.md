# Tasks 7.04 and 7.05: chunker recursion fix and embedding input guard (proposal)

Status: APPROVED by the project owner (2026-12-11), including the amended guard rule in section 2. The owner incorporates the code. The assistant has not changed `ai/src/`. The owner incorporates the code.
Branch: `phase-07`. Closes the two RED groups in `ai/tests/unit/test_chunk_hard_wrap.py` and `ai/tests/unit/test_embedding_input_guard.py`.
Implements decisions D-7.04 and D-7.05 in `phase-07-open-items-proposal.md`, with one amendment (section 2).

## 1. Problem

- **7.04:** `_hard_wrap` emits a piece once its estimate reaches the bound, so the last word can push the piece past the bound. `add_unit` then wraps that piece again and gets the same piece back, so it recurses until `RecursionError`. Reproduced by `RED`: `test_a_unit_with_no_boundaries_above_the_ceiling_is_chunked_without_recursion` and `test_a_single_word_above_the_ceiling_is_split_so_every_chunk_fits`.
- **7.04, second cause found while writing the fix:** after a chunk is emitted, its tail is carried into the next buffer as overlap. If the next unit is large, the carried tail plus the unit can exceed `MAX_CHUNK_TOKENS`, even after `_hard_wrap` is fixed. The fix below drops the overlap tail in that case.
- **7.05:** `bedrock.MAX_INPUT_TOKENS` is defined but unused, so oversize text reaches the provider.

## 2. Amendment to D-7.05

The approved decision text says the guard is `len(text) // TOKEN_CHARS > MAX_INPUT_TOKENS`. That form does not refuse 32,769 characters, because `32769 // 4` is 8,192, which is not greater than 8,192. The RED test requires refusal at 32,769 characters, and that matches the intent. This proposal therefore amends the guard to:

`len(text) > MAX_INPUT_TOKENS * TOKEN_CHARS`

This is the same limit in characters, without the floor division. The owner must approve the amendment. `task-status.md` and `PHASE-07.md` record the old form and should be corrected after approval.

## 3. Sources consulted (CLAUDE.md section 8a)

| Source | What it says | How this proposal uses it |
|---|---|---|
| AmosFastapi pack | Read earlier in this task for the FastAPI work. | Not relevant to these pure-Python changes. Not re-fetched in this step. |
| Context7 | Not queried. | No library API is used. The change is standard-library string handling and an existing constant. |
| Project code, read this step | `ai/src/modules/knowledge/ingestion/chunk.py` (132 lines), `ai/src/modules/knowledge/embeddings/bedrock.py` (104 lines), both read in full before writing the replacements. | Full replacements below are based on the current files. |
| RED tests, run this step | `test_chunk_hard_wrap.py` (2 RecursionError, 1 bound failure, 1 guard passing), `test_embedding_input_guard.py` (1 DID NOT RAISE, 1 guard passing). | The acceptance tests for this change. |

Honest gap: the Amos pack was not re-checked for this step. The change is a self-contained fix with no framework API, so no pack rule applies beyond the project's own conventions.

## 4. Decisions

| # | Decision | Recommended | Alternative and cost |
|---|---|---|---|
| F1 | Where the shared token constant lives | **New module `ai/src/modules/knowledge/tokens.py`** holding `TOKEN_CHARS`. Both `chunk.py` and `bedrock.py` import it. `chunk.py` still exposes `TOKEN_CHARS`, so the existing test import keeps working. | Import `TOKEN_CHARS` from `chunk.py` in `bedrock.py`: makes the embedding adapter depend on the ingestion package. Duplicating the constant: violates CLAUDE.md section 5a. |
| F2 | Overlap tail with an oversize unit | **Drop the carried tail** when tail plus unit would exceed `MAX_CHUNK_TOKENS`. Normal chunking is unchanged, because the rule fires only above the ceiling. | Carry the tail and split again: more code, and the overlap is not needed for an oversize unit. |
| F3 | Guard placement | **In `embed_text`, before the semaphore.** Terminal error, no provider call. | In `_invoke`: runs inside the worker thread after the semaphore is held. |

## 5. Files (full, flat)

### 5.1 New: `ai/src/modules/knowledge/tokens.py`

```python
"""Shared token estimate for knowledge ingestion and embedding (Tasks 7.04, 7.05).

Tokens are estimated as characters divided by TOKEN_CHARS (P7-OD6). The estimate
is a heuristic for sizing and limits, not for billing: exact billing uses the
provider's returned token count. Shared so the chunker and the embedding adapter
cannot drift apart.
"""

TOKEN_CHARS = 4  # rough chars-per-token heuristic
```

### 5.2 Replace: `ai/src/modules/knowledge/ingestion/chunk.py`

```python
"""Structure-aware chunking (Task 7.04, P7-OD6).

~600 target tokens, 15% overlap, never split mid-word, each chunk < 8,192
tokens. Tokens are estimated as len(text)//4 (P7-OD6); exact billing uses the
provider's returned token count elsewhere. heading_path is tracked from Markdown-
style headings when present; it is best-effort and may be empty for flat text.
"""

from __future__ import annotations

import re

from src.modules.knowledge.ingestion.schemas import Chunk, ExtractedDocument
from src.modules.knowledge.tokens import TOKEN_CHARS

MAX_CHUNK_TOKENS = 8_000  # below Titan's 8,192 ceiling
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // TOKEN_CHARS)


def _split_paragraphs(text: str) -> list[str]:
    return [block.strip() for block in text.split("\n\n") if block.strip()]


def _split_sentences(text: str) -> list[str]:
    # Split on sentence boundaries, keeping the delimiter; falls back to the
    # whole string. Never splits inside a word.
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if p.strip()] or [text]


def _hard_wrap(text: str, max_tokens: int) -> list[str]:
    """Split one over-long unit into pieces that each fit within max_tokens.

    Words are packed greedily while the piece stays within the bound. A single
    word longer than the bound is split by characters. Every piece is within the
    bound, so the caller never wraps a piece again: no recursion without progress.
    """
    max_chars = max_tokens * TOKEN_CHARS
    pieces: list[str] = []
    current = ""
    for word in text.split(" "):
        while len(word) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(word[:max_chars])
            word = word[max_chars:]
        candidate = f"{current} {word}" if current else word
        if len(candidate) > max_chars:
            pieces.append(current)
            current = word
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def chunk_document(
    document: ExtractedDocument,
    *,
    citation_base: dict,
    target_tokens: int = 600,
    overlap_ratio: float = 0.15,
) -> list[Chunk]:
    if target_tokens < 1:
        raise ValueError("target_tokens must be at least 1")
    if not 0.0 <= overlap_ratio < 1.0:
        raise ValueError("overlap_ratio must be in [0, 1)")

    overlap_tokens = int(target_tokens * overlap_ratio)
    chunks: list[Chunk] = []
    heading_path: list[str] = []
    buffer: list[str] = []
    buffer_tokens = 0
    index = 0
    dirty = False  # True once a real unit has been added since the last emit

    def flush() -> None:
        nonlocal buffer, buffer_tokens, index, dirty
        if not buffer:
            return
        content = "\n\n".join(buffer).strip()
        # Only emit when new content was added since the last flush; an
        # overlap-only buffer (the tail carried forward) must never become a chunk.
        if not (content and dirty):
            return
        citation = dict(citation_base)
        citation["heading_path"] = list(heading_path)
        citation["chunk_index"] = index
        chunks.append(
            Chunk(
                index=index,
                content=content,
                token_count=_estimate_tokens(content),
                citation=citation,
            )
        )
        index += 1
        dirty = False
        # Carry the tail of this chunk forward as overlap.
        if overlap_tokens:
            tail_words = content.split(" ")
            keep: list[str] = []
            while tail_words and _estimate_tokens(" ".join(keep)) < overlap_tokens:
                keep.insert(0, tail_words.pop())
            buffer = [" ".join(keep)] if keep else []
            buffer_tokens = _estimate_tokens(buffer[0]) if buffer else 0
        else:
            buffer, buffer_tokens = [], 0

    def add_unit(unit: str) -> None:
        nonlocal buffer, buffer_tokens, dirty
        unit_tokens = _estimate_tokens(unit)
        if unit_tokens > MAX_CHUNK_TOKENS:
            for piece in _hard_wrap(unit, MAX_CHUNK_TOKENS):
                add_unit(piece)
            return
        if buffer and buffer_tokens + unit_tokens > target_tokens:
            flush()
        if buffer and buffer_tokens + unit_tokens > MAX_CHUNK_TOKENS:
            # A carried-over overlap tail must not share a chunk with a unit that
            # would push the chunk past the ceiling; drop the tail instead.
            buffer, buffer_tokens = [], 0
        buffer.append(unit)
        buffer_tokens += unit_tokens
        dirty = True

    for paragraph in _split_paragraphs(document.text):
        heading = _HEADING.match(paragraph)
        if heading:
            flush()
            level = len(heading.group(1))
            title = heading.group(2).strip()
            del heading_path[level - 1 :]
            heading_path.append(title)
            continue
        if _estimate_tokens(paragraph) > target_tokens:
            for sentence in _split_sentences(paragraph):
                add_unit(sentence)
        else:
            add_unit(paragraph)

    flush()
    return chunks
```

### 5.3 Replace: `ai/src/modules/knowledge/embeddings/bedrock.py`

```python
"""Amazon Bedrock Titan Text Embeddings V2 adapter (Task 7.05, P7-D1).

Verified request/response via aws-mcp:
    body     = {"inputText": str, "dimensions": 1024|512|256,
                "normalize": true, "embeddingTypes": ["float"]}
    response = {"embedding": [float, ...], "inputTextTokenCount": int}

boto3 is synchronous, so calls are offloaded with asyncio.to_thread. Batch
embedding is bounded by a semaphore to avoid provider throttling (guide-09).
Input longer than the model's ceiling is refused before any provider call.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from src.modules.knowledge.embeddings.provider import (
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingResult,
)
from src.modules.knowledge.tokens import TOKEN_CHARS

MAX_INPUT_TOKENS = 8_192  # Titan V2 input ceiling
MAX_INPUT_CHARS = MAX_INPUT_TOKENS * TOKEN_CHARS

# Error classes treated as retryable (throttling, transient service faults).
_RETRYABLE_ERROR_CODES = frozenset(
    {"ThrottlingException", "ServiceUnavailableException", "ModelTimeoutException",
     "InternalServerException", "ServiceQuotaExceededException"}
)


class BedrockTitanEmbeddingProvider(EmbeddingProvider):
    def __init__(
        self,
        *,
        client: Any,
        model_id: str,
        dimension: int,
        concurrency: int = 8,
    ) -> None:
        if dimension not in (256, 512, 1024):
            raise ValueError("Titan V2 supports dimensions 256, 512, or 1024")
        self._client = client
        self._model_id = model_id
        self._dimension = dimension
        self._semaphore = asyncio.Semaphore(concurrency)

    @property
    def model_key(self) -> str:
        return f"{self._model_id}@{self._dimension}"

    @property
    def dimension(self) -> int:
        return self._dimension

    def _invoke(self, text: str) -> EmbeddingResult:
        from botocore.exceptions import BotoCoreError, ClientError  # noqa: PLC0415

        body = json.dumps(
            {
                "inputText": text,
                "dimensions": self._dimension,
                "normalize": True,
                "embeddingTypes": ["float"],
            }
        )
        try:
            response = self._client.invoke_model(
                body=body,
                modelId=self._model_id,
                accept="application/json",
                contentType="application/json",
            )
            payload = json.loads(response["body"].read())
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            raise EmbeddingProviderError(
                f"Bedrock error: {code or 'unknown'}",
                retryable=code in _RETRYABLE_ERROR_CODES,
            ) from exc
        except BotoCoreError as exc:
            raise EmbeddingProviderError("Bedrock transport error", retryable=True) from exc

        vector = payload.get("embedding")
        if not isinstance(vector, list) or len(vector) != self._dimension:
            raise EmbeddingProviderError(
                "Bedrock returned an unexpected embedding shape", retryable=False
            )
        return EmbeddingResult(
            vector=[float(x) for x in vector],
            input_tokens=int(payload.get("inputTextTokenCount", 0)),
        )

    async def embed_text(self, text: str) -> EmbeddingResult:
        if not text or not text.strip():
            raise EmbeddingProviderError("cannot embed empty text", retryable=False)
        if len(text) > MAX_INPUT_CHARS:
            raise EmbeddingProviderError(
                "input exceeds the embedding model's token limit", retryable=False
            )
        async with self._semaphore:
            return await asyncio.to_thread(self._invoke, text)

    async def embed_batch(self, texts: list[str]) -> list[EmbeddingResult]:
        if not texts:
            return []
        return list(await asyncio.gather(*(self.embed_text(t) for t in texts)))
```

## 6. Test mapping

| Test | File | Expected before the change | Expected after the change |
|---|---|---|---|
| `test_a_unit_with_no_boundaries_above_the_ceiling_is_chunked_without_recursion` | `ai/tests/unit/test_chunk_hard_wrap.py` | FAIL (RecursionError) | PASS |
| `test_a_single_word_above_the_ceiling_is_split_so_every_chunk_fits` | `ai/tests/unit/test_chunk_hard_wrap.py` | FAIL (RecursionError) | PASS |
| `test_hard_wrap_never_emits_a_piece_over_the_bound` | `ai/tests/unit/test_chunk_hard_wrap.py` | FAIL | PASS |
| `test_hard_wrap_loses_no_words` (guard) | `ai/tests/unit/test_chunk_hard_wrap.py` | PASS | PASS |
| `test_text_over_the_input_ceiling_is_refused_before_any_call` | `ai/tests/unit/test_embedding_input_guard.py` | FAIL (DID NOT RAISE) | PASS |
| `test_text_at_the_input_ceiling_is_sent` (guard) | `ai/tests/unit/test_embedding_input_guard.py` | PASS | PASS |
| Existing chunker tests (`test_extract_and_chunk.py`, 23 tests with extraction) | `ai/tests/unit/test_extract_and_chunk.py` | PASS | PASS (the overlap change only fires above the ceiling) |
| Existing embedding tests (`test_embeddings.py`, 17 tests) | `ai/tests/unit/test_embeddings.py` | PASS | PASS |

Expected full AI suite after incorporation: 429 passed, 2 skipped, 0 failed. Before: 425 passed, 4 failed, 2 skipped.

## 7. Security and database impact

- No security boundary changes. The guard reduces provider cost and avoids sending oversize input.
- No database, migration or settings change.

## 8. Owner steps

1. Approve F1 to F3 and the amendment in section 2.
2. Create `ai/src/modules/knowledge/tokens.py` with the content in 5.1.
3. Replace `chunk.py` and `bedrock.py` with 5.2 and 5.3.
4. Run `scripts/run-ai-tests.ps1 --no-cov -q`, and send me the summary.
5. After approval, I update `task-status.md` and `PHASE-07.md` with the amended guard rule.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
