"""Runtime adapter for the compiled DSPy explicit skill extraction module."""

import asyncio
import hashlib
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import dspy
from pydantic import ValidationError

from app.ai_runtime import active
from app.openrouter_transport import dspy_openrouter_client
from app.provider_routing import ProviderUnavailable, background_call, background_key, openrouter_extra_body
from matching_cv.app.core.config import settings
from matching_cv.app.schemas.skill_extraction import check_verbatim_mention
from matching_cv.dspy_modules.modules import (
    DSPyCompactExplicitSkillExtractorModule,
    DSPyExplicitSkillExtractorModule,
)
from matching_cv.dspy_modules.schemas import (
    CompactExplicitSkillMention,
    ExplicitSkillMention,
    NON_SKILL_KINDS,
)
from matching_cv.dspy_modules.signatures import (
    CompactExplicitSkillExtractionSignature,
    ExplicitSkillExtractionSignature,
)
from matching_cv.app.services.section_tagger import find_section_spans
from matching_cv.app.services.skill_postprocessor import skill_postprocessor
from matching_cv.app.services.span_first_locator import (
    SpanFirstLocator,
    filter_grounded_mentions_by_context,
)
from matching_cv.app.services.text_locator import locate_sentence
from matching_cv.dspy_modules.dataset import get_train_val_split

COORDINATE_TEST_PHRASE_RE = re.compile(
    r"\b(unit)\s+(?:and|or|&)\s+(?:end-to-end|e2e|integration|functional|regression)\s+(tests?|testing)\b",
    re.IGNORECASE,
)
STANDALONE_ACRONYM_BEFORE_PARENS_RE = re.compile(r"\b(PWA)\s*\(")

logger = logging.getLogger(__name__)
COMPILED_MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "dspy_modules"
    / "compiled_modules"
    / "explicit_skill_extractor.json"
)


class DSPyExplicitSkillService:
    """Load a compiled module once and adapt its predictions to the legacy schema."""

    def __init__(self, compiled_path: Optional[Path] = None) -> None:
        self._compiled_path = compiled_path or COMPILED_MODULE_PATH
        self._module: Optional[DSPyExplicitSkillExtractorModule] = None
        self._compact_module: Optional[DSPyCompactExplicitSkillExtractorModule] = None
        self._lms: dict[str, dspy.LM] = {}
        self._lm_revision: Optional[int] = None
        self._lock = threading.Lock()
        self._prompt_sha256: Optional[str] = None
        self._compact_prompt_sha256: Optional[str] = None

    async def extract(self, text: str, document_type: str, *, model: str | None = None) -> Dict[str, Any]:
        """Run DSPy away from the event loop and return only grounded skill mentions."""
        return await asyncio.to_thread(self._extract_sync, text, document_type, model or settings.OPENROUTER_MODEL)

    def _extract_sync(self, text: str, document_type: str, model: str) -> Dict[str, Any]:
        lm = self._active_lm(model)
        if settings.MATCHING_CV_DSPY_COMPACT_MODE:
            try:
                return self._extract_compact_sync(text, document_type, lm)
            except (ProviderUnavailable, ValueError):
                raise
            except Exception as exc:
                logger.warning(
                    "Compact DSPy extraction failed (%s); falling back to full explicit extraction.",
                    type(exc).__name__,
                )
        return self._extract_full_sync(text, document_type, lm)

    def _extract_full_sync(self, text: str, document_type: str, lm: dspy.LM) -> Dict[str, Any]:
        self._ensure_initialized()
        assert self._module is not None
        with background_call(), dspy.context(lm=lm):
            prediction = self._module(document_type=document_type, document_text=text)
        candidates = getattr(prediction, "explicit_skills", None)
        if candidates is None:
            raise ValueError("DSPy output is missing explicit_skills.")

        skills = [
            item
            for raw_item in candidates
            if (item := self._validated_candidate(raw_item, text)) is not None
        ]
        skills = skill_postprocessor._expand_slash_compound_raw_items(skills)
        skills = self._backfill_missing_line_occurrences(skills, text)
        return {"explicit_skills": skills}

    def _extract_compact_sync(self, text: str, document_type: str, lm: dspy.LM) -> Dict[str, Any]:
        self._ensure_compact_initialized()
        assert self._compact_module is not None
        with background_call(), dspy.context(lm=lm):
            prediction = self._compact_module(document_type=document_type, document_text=text)
        candidates = getattr(prediction, "explicit_skills", None)
        if candidates is None:
            raise RuntimeError("Compact DSPy output is missing explicit_skills.")

        skills = self._ground_compact_candidates(candidates, text, document_type)
        return {"explicit_skills": skills}

    def _ground_compact_candidates(
        self,
        candidates: Any,
        text: str,
        document_type: str,
    ) -> List[Dict[str, Any]]:
        """Deterministically localize compact (mention, kind, category) items into verbatim sentences."""
        raw_normalized: List[Dict[str, Any]] = []
        for raw_item in candidates:
            item_dict = raw_item.model_dump() if hasattr(raw_item, "model_dump") else raw_item
            try:
                cand = CompactExplicitSkillMention.model_validate(item_dict)
            except ValidationError as exc:
                logger.warning("Compact DSPy returned invalid item; dropping it: %s", exc)
                continue
            if cand.kind in NON_SKILL_KINDS or not cand.mention.strip():
                continue
            raw_normalized.append(
                {
                    "mention": cand.mention.strip(),
                    "kind": cand.kind,
                    "category": cand.category,
                    "source_sentence": cand.mention.strip(),
                }
            )

        expanded = skill_postprocessor._expand_slash_compound_raw_items(raw_normalized)

        deduped: Dict[str, Dict[str, Any]] = {}
        for item in expanded:
            mention = str(item.get("mention", "")).strip()
            if not mention:
                continue
            key = mention.casefold()
            if key not in deduped:
                deduped[key] = item

        # Longest mentions claim character spans first so 'Java 21' / 'React Hook Form' precede 'Java' / 'React'
        ordered_items = sorted(deduped.values(), key=lambda it: len(str(it["mention"])), reverse=True)
        locator = SpanFirstLocator(doc_type=document_type or "CV")
        section_spans = find_section_spans(text, document_type or "CV") if text else []
        claimed_spans: List[Tuple[int, int]] = []
        grounded_skills: List[Dict[str, Any]] = []

        for item in ordered_items:
            mention = str(item["mention"])
            kind = str(item["kind"])
            category = item.get("category")

            located = locator.locate_mention(
                document_text=text,
                mention=mention,
                section_spans=section_spans,
                return_all_matches=True,
            )
            valid_mentions = filter_grounded_mentions_by_context(located, mention, doc_type=document_type)
            matched_any = False
            for gm in valid_mentions:
                if gm.mention_start is not None and gm.mention_end is not None:
                    if any(
                        not (gm.mention_end <= cs or gm.mention_start >= ce)
                        for cs, ce in claimed_spans
                    ):
                        continue
                    claimed_spans.append((gm.mention_start, gm.mention_end))
                grounded_skills.append(
                    {
                        "mention": gm.surface_form or mention,
                        "kind": kind,
                        "category": category,
                        "source_sentence": gm.sentence,
                    }
                )
                matched_any = True

            # Preserve valid 2-token coordinate ellipsis phrases (e.g. 'unit tests' in 'unit and end-to-end tests')
            if not matched_any:
                for raw_line in text.splitlines():
                    line = raw_line.strip()
                    if line and self._is_coordinate_ellipsis_mention(mention, line):
                        grounded_skills.append(
                            {
                                "mention": mention,
                                "kind": kind,
                                "category": category,
                                "source_sentence": line,
                            }
                        )
                        break

        return self._backfill_missing_line_occurrences(grounded_skills, text)

    @staticmethod
    def _is_coordinate_ellipsis_mention(mention: str, sentence: str) -> bool:
        """
        Return True when mention is a 2-token coordinate ellipsis phrase whose head noun is
        shared across 'and'/'or' in sentence (e.g. 'unit tests' in 'Write unit and end-to-end tests').
        """
        tokens = mention.strip().split()
        if len(tokens) != 2:
            return False
        mod_tok, head_tok = re.escape(tokens[0]), re.escape(tokens[1])
        pat = re.compile(
            rf"\b{mod_tok}\s+(?:and|or|&|/|,)\s+(?:[\w\-]+\s+){{1,2}}{head_tok}\b",
            re.IGNORECASE,
        )
        return bool(pat.search(sentence))

    @staticmethod
    def _backfill_missing_line_occurrences(
        skills: List[Dict[str, Any]], text: str
    ) -> List[Dict[str, Any]]:
        """
        Deterministically backfill verbatim occurrences of already-extracted skills
        in other lines/sections of the document that the LLM omitted, plus coordinate
        test phrases ('unit and end-to-end tests') and standalone 'PWA (' acronyms.
        Uses longest-match-first per line to prevent shorter names (e.g. 'Java', 'React', 'Docker')
        from matching inside longer names ('Java 21', 'React Hook Form', 'Docker Compose').
        """
        if not skills or not text:
            return skills

        # Map lowercase mention -> (canonical_mention, kind, category)
        unique_mentions: Dict[str, Tuple[str, str, Optional[str]]] = {}
        covered_spans_by_mention: Dict[str, List[Tuple[int, int]]] = {}
        existing_mention_keys: Set[str] = set()

        for item in skills:
            m_str = str(item.get("mention", "")).strip()
            k_str = str(item.get("kind", "skill"))
            c_str = item.get("category")
            sent_str = str(item.get("source_sentence", ""))
            if len(m_str) < 2 or k_str not in ("skill", "domain", "certification"):
                continue
            m_key = m_str.casefold()
            existing_mention_keys.add(m_key)
            if m_key not in unique_mentions:
                unique_mentions[m_key] = (m_str, k_str, c_str)
            span = locate_sentence(text, sent_str)
            if span is not None:
                covered_spans_by_mention.setdefault(m_key, []).append(span)

        if not unique_mentions:
            return skills

        # Sort unique mentions by length descending so longer compound tools claim spans first
        sorted_mentions = sorted(
            unique_mentions.items(), key=lambda kv: len(kv[1][0]), reverse=True
        )
        compiled_patterns = [
            (
                m_key,
                m_str,
                k_str,
                c_str,
                re.compile(rf"(?<![\w\.\-]){re.escape(m_str)}(?![\w\.\-])", re.IGNORECASE),
            )
            for m_key, (m_str, k_str, c_str) in sorted_mentions
        ]

        backfilled = list(skills)
        offset = 0
        for raw_line in text.splitlines(keepends=True):
            line_start = offset
            offset += len(raw_line)
            line_end = offset
            line_stripped = raw_line.strip()
            if len(line_stripped) < 4:
                continue

            claimed_line_spans: List[Tuple[int, int]] = []
            for m_key, m_str, k_str, c_str, pat in compiled_patterns:
                for match in pat.finditer(line_stripped):
                    ms, me = match.start(), match.end()
                    if any(not (me <= cs or ms >= ce) for cs, ce in claimed_line_spans):
                        continue
                    claimed_line_spans.append((ms, me))

                    # Check if this line is already covered by an existing evidence sentence for m_key
                    existing_spans = covered_spans_by_mention.get(m_key, [])
                    if any(not (line_end <= es or line_start >= ee) for es, ee in existing_spans):
                        continue

                    actual_sf = line_stripped[ms:me]
                    backfilled.append(
                        {
                            "mention": actual_sf,
                            "kind": k_str,
                            "category": c_str,
                            "source_sentence": line_stripped,
                        }
                    )
                    covered_spans_by_mention.setdefault(m_key, []).append((line_start, line_end))
                    break

            # Recover first conjunct in coordinate test phrases (e.g. 'Write unit and end-to-end tests')
            m_coord = COORDINATE_TEST_PHRASE_RE.search(line_stripped)
            if m_coord:
                coord_mention = f"{m_coord.group(1)} {m_coord.group(2)}"
                coord_key = coord_mention.casefold()
                existing_spans = covered_spans_by_mention.get(coord_key, [])
                if not any(not (line_end <= es or line_start >= ee) for es, ee in existing_spans):
                    backfilled.append(
                        {
                            "mention": coord_mention,
                            "kind": "skill",
                            "category": "Engineering Practice",
                            "source_sentence": line_stripped,
                        }
                    )
                    covered_spans_by_mention.setdefault(coord_key, []).append((line_start, line_end))

            # Recover standalone 'PWA (' acronym when omitted before a parenthetical tech stack
            m_acr = STANDALONE_ACRONYM_BEFORE_PARENS_RE.search(line_stripped)
            if m_acr:
                acr_str = m_acr.group(1)
                acr_key = acr_str.casefold()
                existing_spans = covered_spans_by_mention.get(acr_key, [])
                if not any(not (line_end <= es or line_start >= ee) for es, ee in existing_spans):
                    backfilled.append(
                        {
                            "mention": acr_str,
                            "kind": "skill",
                            "category": "Technical Concept",
                            "source_sentence": line_stripped,
                        }
                    )
                    covered_spans_by_mention.setdefault(acr_key, []).append((line_start, line_end))

        return backfilled

    def _validated_candidate(self, raw_item: Any, text: str) -> Optional[Dict[str, str]]:
        """Reject malformed or ungrounded predictions before legacy post-processing."""
        if hasattr(raw_item, "model_dump"):
            raw_item = raw_item.model_dump()
        try:
            candidate = ExplicitSkillMention.model_validate(raw_item)
        except ValidationError as exc:
            logger.warning("DSPy returned an invalid explicit skill candidate; dropping it: %s", exc)
            return None
        if not candidate.mention.strip() or (
            not check_verbatim_mention(candidate.mention, candidate.source_sentence)
            and not self._is_coordinate_ellipsis_mention(candidate.mention, candidate.source_sentence)
        ):
            logger.warning("DSPy returned a mention not present in its evidence sentence; dropping it.")
            return None
        if locate_sentence(text, candidate.source_sentence) is None:
            logger.warning("DSPy returned an evidence sentence not found in the document; dropping it.")
            return None
        return candidate.model_dump()

    def _ensure_initialized(self) -> None:
        if self._module is not None:
            return
        with self._lock:
            if self._module is not None:
                return
            self._initialize()

    def _initialize(self) -> None:
        module = self._load_module()
        self._prompt_sha256 = self._hash_module(module)
        self._module = module

    def _ensure_compact_initialized(self) -> None:
        if self._compact_module is not None:
            return
        with self._lock:
            if self._compact_module is not None:
                return
            module = self._load_compact_module()
            self._compact_prompt_sha256 = self._hash_module(module)
            self._compact_module = module

    def _active_lm(self, model: str) -> dspy.LM:
        revision = active.get().revision
        with self._lock:
            if self._lm_revision != revision:
                self._lms.clear()
                self._lm_revision = revision
            if model not in self._lms:
                self._lms[model] = self._create_lm(model)
            return self._lms[model]

    @staticmethod
    def _create_lm(model_name: str) -> dspy.LM:
        api_key = background_key(settings.OPENROUTER_API_KEY)
        if not api_key or api_key.strip() in {"your_openrouter_api_key_here", "not_configured"}:
            raise ValueError("OPENROUTER_API_KEY chưa được cấu hình hợp lệ trong file .env.")
        model = model_name if model_name.startswith("openrouter/") else f"openrouter/{model_name}"
        return dspy.LM(
            model,
            api_key=api_key,
            api_base=settings.OPENROUTER_BASE_URL,
            client=dspy_openrouter_client(settings.OPENROUTER_BASE_URL),
            temperature=0.0,
            max_tokens=4096,
            cache=False,
            timeout=settings.PIPELINE_LLM_TIMEOUT_SECONDS,
            num_retries=0,
            extra_body=openrouter_extra_body({"reasoning": {"effort": "none"}}),
        )

    def _load_compact_module(self) -> DSPyCompactExplicitSkillExtractorModule:
        module = DSPyCompactExplicitSkillExtractorModule()
        trainset, _ = get_train_val_split()
        compact_examples: List[dspy.Example] = []
        for ex in trainset[:6]:
            seen: Set[str] = set()
            compact_skills: List[CompactExplicitSkillMention] = []
            for raw in getattr(ex, "explicit_skills", []) or []:
                item = raw.model_dump() if hasattr(raw, "model_dump") else dict(raw)
                mention = str(item.get("mention", "")).strip()
                kind = str(item.get("kind", "skill"))
                if not mention or kind in NON_SKILL_KINDS or mention.casefold() in seen:
                    continue
                seen.add(mention.casefold())
                compact_skills.append(
                    CompactExplicitSkillMention(
                        mention=mention,
                        kind=kind,  # type: ignore[arg-type]
                        category=item.get("category"),
                    )
                )
            compact_examples.append(
                dspy.Example(
                    document_type=ex.document_type,
                    document_text=ex.document_text,
                    explicit_skills=compact_skills,
                ).with_inputs("document_type", "document_text")
            )
        if compact_examples:
            module = dspy.LabeledFewShot(k=min(4, len(compact_examples))).compile(
                module, trainset=compact_examples
            )
        if CompactExplicitSkillExtractionSignature.__doc__:
            module.extract.signature = module.extract.signature.with_instructions(
                CompactExplicitSkillExtractionSignature.__doc__.strip()
            )
        return module

    def _load_module(self) -> DSPyExplicitSkillExtractorModule:
        module = DSPyExplicitSkillExtractorModule()
        if self._compiled_path.is_file():
            module.load(str(self._compiled_path))
            if ExplicitSkillExtractionSignature.__doc__:
                module.extract.signature = module.extract.signature.with_instructions(
                    ExplicitSkillExtractionSignature.__doc__.strip()
                )
            logger.info("Loaded compiled explicit skill DSPy module from %s", self._compiled_path)
            return module
        trainset, _ = get_train_val_split()
        seeded = dspy.LabeledFewShot(k=min(6, len(trainset))).compile(module, trainset=trainset)
        logger.warning(
            "No compiled explicit skill module at %s; seeded DSPy with local gold examples.",
            self._compiled_path,
        )
        return seeded

    @staticmethod
    def _hash_module(module: Any) -> str:
        signature_text = module.extract.signature.instructions
        state_text = json.dumps(module.dump_state(), sort_keys=True, default=str)
        payload = f"{signature_text}\n{state_text}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @property
    def prompt_sha256(self) -> str:
        """Return a stable digest for the active signature and compiled demonstrations."""
        if settings.MATCHING_CV_DSPY_COMPACT_MODE:
            self._ensure_compact_initialized()
            assert self._compact_prompt_sha256 is not None
            return self._compact_prompt_sha256
        self._ensure_initialized()
        assert self._prompt_sha256 is not None
        return self._prompt_sha256


dspy_explicit_skill_service = DSPyExplicitSkillService()
