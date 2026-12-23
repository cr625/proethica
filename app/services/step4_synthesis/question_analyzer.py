"""Extract Board questions from imported text, with an LLM fallback for parsing.

Legacy categories and response parsers support historical extraction records.
"""
import json
import re
import logging
from typing import List, Dict, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
from app.utils.entity_prompt_utils import format_entities_compact, resolve_entity_labels_to_uris
from app.utils.llm_json_utils import parse_json_response, parse_json_object

logger = logging.getLogger(__name__)


class QuestionType(Enum):
    """Types of ethical questions."""
    BOARD_EXPLICIT = "board_explicit"      # Board's actual questions
    IMPLICIT = "implicit"                   # Questions case raises but weren't asked
    PRINCIPLE_TENSION = "principle_tension" # Where principles conflict
    THEORETICAL = "theoretical"             # Ethical theory framings
    COUNTERFACTUAL = "counterfactual"       # What-if scenarios


# Question-type vocabulary. AUTHORITATIVE SOURCE:
# OntServe/ontologies/proethica-cases.ttl (skos:definition on the
# QuestionTypeScheme concepts, v3.5.0; browsable at /ontology/proethica-cases).
# tests/unit/test_precedent_vocabulary.py asserts this dict matches the
# ontology and the QuestionType enum. The term rides committed question
# individuals as the proeth:questionType literal; the committed question
# number encodes the category by offset (board from 1, implicit from 101,
# principle_tension from 201, theoretical from 301, counterfactual from 401),
# and the parent linkage of an analytical question is the
# proeth-cases:extendsQuestion edge, never the offset.
QUESTION_TYPES = {
    'board_explicit': 'A question the Board of Ethical Review itself posed in the case record, taken from the Questions section of the case (parsed directly when possible, otherwise extracted).',
    'implicit': 'An analytical question the case raises but the Board did not explicitly ask, surfaced from the case facts and extracted entities.',
    'principle_tension': 'An analytical question identifying a conflict between extracted principles or asking how such a conflict is to be balanced in the case.',
    'theoretical': 'An analytical question reframing the case in the terms of an ethical theory (deontological, consequentialist, or virtue-ethical), carrying its framework designation.',
    'counterfactual': 'An analytical question whose antecedent negates or alters a fact the case asserts, testing whether a specific board conclusion would still hold under the altered fact.',
}


class QuestionSource(Enum):
    """Source of question extraction."""
    IMPORTED = "imported"        # Parsed from case text without LLM
    LLM_EXTRACTED = "llm_extracted"  # Extracted via LLM
    LLM_GENERATED = "llm_generated"  # Generated via LLM (analytical)


@dataclass
class EthicalQuestion:
    """Represents an extracted or generated ethical question."""
    question_number: int
    question_text: str
    question_type: str  # QuestionType value
    mentioned_entities: Dict[str, List[str]] = field(default_factory=dict)
    mentioned_entity_uris: Dict[str, List[str]] = field(default_factory=dict)  # URIs for grounding
    related_provisions: List[str] = field(default_factory=list)
    extraction_reasoning: str = ""
    source: str = "llm_extracted"  # QuestionSource value
    # For analytical questions
    source_question: Optional[int] = None  # Links to board_explicit question number
    ethical_framework: Optional[str] = None  # deontological, consequentialist, virtue
    # Implicit questions: the verbatim facts sentence the premise rests on,
    # so a question cannot rest on a premise the facts contradict. Required
    # by the parser for the implicit category.
    grounding_fact: Optional[str] = None


def _normalize_for_quote_match(text: str) -> str:
    """Whitespace-collapsed, lowercase, quote-mark-insensitive form for
    checking that a model-supplied quote appears in a source section."""
    text = (text or '').replace('“', '"').replace('”', '"') \
        .replace('‘', "'").replace('’', "'")
    return re.sub(r'\s+', ' ', text).strip().lower()


def quote_appears_in(quote: str, source: str) -> bool:
    """True when the normalized quote is a substring of the normalized source.
    An empty quote never matches; an empty source cannot be checked and
    returns True (the caller decides whether a check was possible)."""
    q = _normalize_for_quote_match(quote)
    if not q:
        return False
    if not source:
        return True
    return q in _normalize_for_quote_match(source)


class QuestionAnalyzer:
    """Extract only the Board’s questions and identify their source."""

    def __init__(self, llm_client=None):
        """Initialize analyzer."""
        self.llm_client = llm_client
        self.last_prompt = None
        self.last_response = None
        self.stage1_source = None  # Track how Stage 1 was performed

    def _llm_text(self, prompt: str, max_tokens: int, temperature: float = 0.1) -> str:
        """One completion through the provider protocol (default tier)."""
        from app.services.llm.factory import complete_text

        return complete_text(self.llm_client, prompt, max_tokens, temperature)

    def extract_questions(
        self,
        questions_text: str,
        all_entities: Dict[str, List],
        code_provisions: List[Dict] = None
    ) -> List[Dict]:
        """
        Extract Board's explicit questions with entity tagging.
        This is the basic extraction - returns dicts for compatibility.
        """
        questions, source = self._get_board_questions(questions_text, all_entities, code_provisions)
        return [self._question_to_dict(q) for q in questions]

    def extract_questions_with_analysis(
        self,
        questions_text: str,
        all_entities: Dict[str, List],
        code_provisions: List[Dict] = None,
        case_facts: str = "",
        case_conclusion: str = "",
        questions_list: List[str] = None
    ) -> Dict[str, Any]:
        """Return Board records in the existing response format.

        Keep empty legacy categories for callers that read archived responses.
        """
        result = {
            QuestionType.BOARD_EXPLICIT.value: [],
            QuestionType.IMPLICIT.value: [],
            QuestionType.PRINCIPLE_TENSION.value: [],
            QuestionType.THEORETICAL.value: [],
            QuestionType.COUNTERFACTUAL.value: [],
            'stage1_source': None,
            'stage1_used_llm': False
        }

        # Stage 1: Get Board's explicit questions (flexible)
        board_questions, source = self._get_board_questions(
            questions_text, all_entities, code_provisions,
            questions_list=questions_list
        )
        result[QuestionType.BOARD_EXPLICIT.value] = board_questions
        result['stage1_source'] = source.value
        result['stage1_used_llm'] = (source == QuestionSource.LLM_EXTRACTED)

        return result

    def _get_board_questions(
        self,
        questions_text: str,
        all_entities: Dict[str, List],
        code_provisions: List[Dict],
        questions_list: List[str] = None
    ) -> Tuple[List[EthicalQuestion], QuestionSource]:
        """
        Get Board's explicit questions - structured items first, then parsing,
        then LLM fallback.

        Returns:
            Tuple of (questions, source) where source indicates how they were obtained
        """
        # Stage 1A0: the import already parsed the board questions into
        # doc_metadata.questions_list; use them verbatim when present. The
        # regex parse below keeps only the first sentence of a multi-sentence
        # question, which can lose its substantive half.
        if questions_list:
            items = [t.strip() for t in questions_list if t and len(t.strip()) > 5]
            if items:
                parsed = [
                    self._create_parsed_question(
                        question_number=i,
                        question_text=text,
                        all_entities=all_entities,
                    )
                    for i, text in enumerate(items, 1)
                ]
                logger.info(f"Using {len(parsed)} imported questions_list items (no parse, no LLM)")
                self.stage1_source = QuestionSource.IMPORTED
                return parsed, QuestionSource.IMPORTED

        if not questions_text or not questions_text.strip():
            logger.warning("No questions text provided")
            return [], QuestionSource.IMPORTED

        # Stage 1A: Try to parse from imported text (no LLM needed)
        parsed_questions = self._parse_board_questions_from_text(questions_text, all_entities)

        if parsed_questions:
            logger.info(f"Parsed {len(parsed_questions)} Board questions from imported text (no LLM)")
            self.stage1_source = QuestionSource.IMPORTED
            return parsed_questions, QuestionSource.IMPORTED

        # Stage 1B: Fall back to LLM extraction
        if self.llm_client:
            logger.info("Parsing failed, falling back to LLM extraction for Board questions")
            llm_questions = self._extract_board_questions_llm(
                questions_text, all_entities, code_provisions
            )
            self.stage1_source = QuestionSource.LLM_EXTRACTED
            return llm_questions, QuestionSource.LLM_EXTRACTED

        logger.warning("No LLM client and parsing failed")
        return [], QuestionSource.IMPORTED

    def _parse_board_questions_from_text(
        self,
        questions_text: str,
        all_entities: Dict[str, List]
    ) -> List[EthicalQuestion]:
        """
        Parse Board's questions from imported text without LLM.

        Handles various formats:
        - Numbered questions: "1. Was it ethical..."
        - Lettered questions: "a) Was it ethical..."
        - Single question (no numbering)
        - Questions ending with "?"
        """
        questions = []

        # Clean HTML tags
        clean_text = re.sub(r'<[^>]+>', ' ', questions_text)
        clean_text = re.sub(r'\s+', ' ', clean_text).strip()

        # Pattern 1: Numbered questions (1., 2., etc.)
        numbered_pattern = r'(\d+)\.\s*([^?]+\?)'
        numbered_matches = re.findall(numbered_pattern, clean_text)

        if numbered_matches:
            for num, q_text in numbered_matches:
                q_text = q_text.strip()
                if len(q_text) > 20:  # Minimum reasonable question length
                    question = self._create_parsed_question(
                        question_number=int(num),
                        question_text=q_text,
                        all_entities=all_entities
                    )
                    questions.append(question)

            if questions:
                return questions

        # Pattern 2: Lettered questions (a), b), etc. or a., b., etc.)
        lettered_pattern = r'([a-z])[.)\]]\s*([^?]+\?)'
        lettered_matches = re.findall(lettered_pattern, clean_text, re.IGNORECASE)

        if lettered_matches:
            for idx, (letter, q_text) in enumerate(lettered_matches, 1):
                q_text = q_text.strip()
                if len(q_text) > 20:
                    question = self._create_parsed_question(
                        question_number=idx,
                        question_text=q_text,
                        all_entities=all_entities
                    )
                    questions.append(question)

            if questions:
                return questions

        # Pattern 3: Single question (no numbering) - find sentences ending with ?
        single_pattern = r'([A-Z][^?]*\?)'
        single_matches = re.findall(single_pattern, clean_text)

        for idx, q_text in enumerate(single_matches, 1):
            q_text = q_text.strip()
            if len(q_text) > 20:
                question = self._create_parsed_question(
                    question_number=idx,
                    question_text=q_text,
                    all_entities=all_entities
                )
                questions.append(question)

        return questions

    def _create_parsed_question(
        self,
        question_number: int,
        question_text: str,
        all_entities: Dict[str, List]
    ) -> EthicalQuestion:
        """Create an EthicalQuestion from parsed text, with entity matching."""
        # Find mentioned entities by looking for labels in the question text
        mentioned = {}
        mentioned_uris = {}

        entity_types = ['roles', 'obligations', 'principles', 'constraints',
                       'actions', 'events', 'states', 'resources', 'capabilities']

        for entity_type in entity_types:
            entities = all_entities.get(entity_type, [])
            for entity in entities:
                # Get label and URI
                if isinstance(entity, dict):
                    label = entity.get('label', entity.get('entity_label', ''))
                    uri = entity.get('uri', entity.get('entity_uri', ''))
                else:
                    label = getattr(entity, 'entity_label', getattr(entity, 'label', ''))
                    uri = getattr(entity, 'entity_uri', getattr(entity, 'uri', ''))

                if label and label.lower() in question_text.lower():
                    if entity_type not in mentioned:
                        mentioned[entity_type] = []
                        mentioned_uris[entity_type] = []
                    if label not in mentioned[entity_type]:
                        mentioned[entity_type].append(label)
                        if uri:
                            mentioned_uris[entity_type].append(uri)

        return EthicalQuestion(
            question_number=question_number,
            question_text=question_text,
            question_type=QuestionType.BOARD_EXPLICIT.value,
            mentioned_entities=mentioned,
            mentioned_entity_uris=mentioned_uris,
            extraction_reasoning="Parsed from imported case text (no LLM)",
            source=QuestionSource.IMPORTED.value
        )

    def _extract_board_questions_llm(
        self,
        questions_text: str,
        all_entities: Dict[str, List],
        code_provisions: List[Dict]
    ) -> List[EthicalQuestion]:
        """Extract Board's questions using LLM (fallback when parsing fails)."""
        logger.info("Extracting Board's explicit questions via LLM")

        prompt = self._create_board_extraction_prompt(
            questions_text, all_entities, code_provisions
        )
        self.last_prompt = prompt

        try:
            response_text = self._llm_text(prompt, max_tokens=4000, temperature=0.1)
            self.last_response = response_text

            questions = self._parse_board_questions_response(response_text, all_entities)
            logger.info(f"LLM extracted {len(questions)} Board questions")

            return questions

        except Exception as e:
            logger.error(f"Error extracting board questions via LLM: {e}")
            return []

    def _create_board_extraction_prompt(
        self,
        questions_text: str,
        all_entities: Dict[str, List],
        code_provisions: List[Dict]
    ) -> str:
        """Create prompt to extract Board's explicit questions via LLM."""
        from app.services.step4_synthesis.template_loader import get_step4_template
        return get_step4_template('step4_q_board').render(
            **self._board_extraction_variables(questions_text, all_entities, code_provisions)
        )

    def _board_extraction_variables(
        self,
        questions_text: str,
        all_entities: Dict[str, List],
        code_provisions: List[Dict]
    ) -> Dict[str, str]:
        """Variables for the step4_q_board template."""
        return {
            'questions_text': questions_text,
            'entities_text': format_entities_compact(all_entities),
            'provisions_text': self._format_provisions(code_provisions),
        }

    def _create_analytical_prompt(
        self,
        board_questions: List[EthicalQuestion],
        all_entities: Dict[str, List],
        code_provisions: List[Dict],
        case_facts: str,
        case_conclusion: str,
        categories: Optional[List[str]] = None
    ) -> str:
        """Create prompt for analytical question generation.

        Args:
            categories: Which question categories to generate. Defaults to all four.
        """
        from app.services.step4_synthesis.template_loader import get_step4_template
        return get_step4_template('step4_q_analytical').render(
            **self._analytical_prompt_variables(
                board_questions, all_entities, code_provisions,
                case_facts, case_conclusion, categories
            )
        )

    def _analytical_prompt_variables(
        self,
        board_questions: List[EthicalQuestion],
        all_entities: Dict[str, List],
        code_provisions: List[Dict],
        case_facts: str,
        case_conclusion: str,
        categories: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Variables for the step4_q_analytical template.

        The per-category instruction blocks and output-JSON example fragments
        are built here (category selection plus the ontology-sourced
        QUESTION_TYPES text) and passed to the template as the `categories`
        list of {block, example} dicts; the template holds the frame.
        """
        if categories is None:
            categories = ['implicit', 'principle_tension', 'theoretical', 'counterfactual']

        # Format board questions
        if board_questions:
            board_q_text = "\n".join([
                f"{q.question_number}. {q.question_text}" for q in board_questions
            ])
        else:
            board_q_text = "(No explicit Board questions identified - generate based on case facts)"

        entities_text = format_entities_compact(all_entities)
        provisions_text = self._format_provisions(code_provisions)

        # Build category instructions and examples based on requested categories
        category_blocks = []
        example_blocks = []

        # Category definitions lead with the ontology-governed QUESTION_TYPES
        # text (drift-tested against proethica-cases QuestionTypeScheme), so
        # ontology -> vocabulary dict -> prompt is one chain; the operational
        # bullets below each definition stay prompt-local.
        if 'implicit' in categories:
            category_blocks.append(f"""**IMPLICIT QUESTIONS**: {QUESTION_TYPES['implicit']}
   - What ethical issues lurk beneath the surface?
   - What questions should have been asked?
   - GROUNDING: every implicit question MUST carry a "grounding_fact" field quoting,
     verbatim, the sentence or clause of the CASE FACTS its premise rests on. A question
     whose premise the facts do not state (or contradict) is not an implicit question of
     this case and must not be emitted; a question without the quote is discarded.""")
            example_blocks.append("""  "implicit": [
    {
      "question_text": "Should Engineer A have disclosed the conflict earlier?",
      "mentioned_entities": {"roles": ["Engineer A"]},
      "related_provisions": [],
      "source_question": 1,
      "grounding_fact": "verbatim sentence from the case facts that the question rests on"
    }
  ]""")

        if 'principle_tension' in categories:
            from app.utils.entity_prompt_utils import _get_entity_field
            principles = all_entities.get('principles', [])
            principles_list = ""
            if principles:
                for p in principles:
                    label = _get_entity_field(p, 'label', 'entity_label', default='Unknown')
                    principles_list += f"  - {label}\n"

            category_blocks.append(f"""**PRINCIPLE TENSIONS**: {QUESTION_TYPES['principle_tension']}
   - "Does [Principle X] conflict with [Principle Y]?"
   - "How should [Principle X] be balanced against [Principle Y]?"
   Extracted principles:
{principles_list}""")
            example_blocks.append("""  "principle_tension": [
    {
      "question_text": "How should Engineer A balance client loyalty against public safety obligations?",
      "mentioned_entities": {"principles": ["Client Loyalty", "Public Safety"]},
      "related_provisions": ["III.1.a"],
      "source_question": null
    }
  ]""")

        if 'theoretical' in categories:
            category_blocks.append(f"""**THEORETICAL FRAMINGS**: {QUESTION_TYPES['theoretical']}
   - Deontological: "Did the engineer fulfill their duty of...?"
   - Consequentialist: "Did the outcome justify...?"
   - Virtue Ethics: "Did the engineer act with professional integrity when...?"
   Include an "ethical_framework" field (deontological, consequentialist, virtue_ethics).""")
            example_blocks.append("""  "theoretical": [
    {
      "question_text": "From a deontological perspective, did Engineer A fulfill their duty of transparency?",
      "mentioned_entities": {"roles": ["Engineer A"], "obligations": ["Transparency"]},
      "related_provisions": [],
      "ethical_framework": "deontological",
      "source_question": 1
    }
  ]""")

        if 'counterfactual' in categories:
            category_blocks.append(f"""**COUNTERFACTUAL QUESTIONS**: {QUESTION_TYPES['counterfactual']}
   A counterfactual question must satisfy ALL of:
   - Its antecedent NEGATES or ALTERS a fact the case asserts (not a restatement, not
     something the case leaves open, and NOT merely an alternative course of action the
     party could have taken).
   - The altered fact and the entities involved appear in the case material.
   - If the antecedent held, a specific Board conclusion would plausibly change or need
     qualification -- name the duty or conclusion being stressed.
   - It is not a rewording of a Board question or of another generated question.
   Example shape: the case asserts X; ask "If X had not been the case (e.g. the access
   constraint had NOT been disclosed to the contractor), would the Board still have found
   the public safety duty satisfied?" Emit FEWER questions (or none) rather than pad the
   category with items that fail these criteria.""")
            example_blocks.append("""  "counterfactual": [
    {
      "question_text": "If the limited-access condition had not been disclosed on the design documents, would the Board still have concluded that Engineer A met the public safety obligation?",
      "mentioned_entities": {"roles": ["Engineer A"], "obligations": ["Public Safety"]},
      "related_provisions": [],
      "negated_fact": "The design documents disclosed the limited-access condition",
      "source_question": 1
    }
  ]""")

        return {
            'board_q_text': board_q_text,
            'case_facts': case_facts,
            'case_conclusion': case_conclusion,
            'entities_text': entities_text,
            'provisions_text': provisions_text,
            'categories': [
                {'block': block, 'example': example}
                for block, example in zip(category_blocks, example_blocks)
            ],
        }

    def _format_provisions(self, code_provisions: List[Dict]) -> str:
        """Format code provisions for prompt."""
        if not code_provisions:
            return ""

        text = "\n**CODE PROVISIONS EXTRACTED:**\n"
        for prov in code_provisions[:10]:  # Limit for prompt size
            code = prov.get('code_provision', prov.get('codeProvision', 'Unknown'))
            provision_text = prov.get('provision_text', prov.get('provisionText', ''))
            text += f"- {code}: {provision_text[:100]}...\n"
        return text

    def _parse_board_questions_response(
        self,
        response_text: str,
        all_entities: Dict[str, List]
    ) -> List[EthicalQuestion]:
        """Parse Board questions from LLM response."""
        json_data = parse_json_response(response_text, "board questions")
        if not json_data:
            return []

        questions = []
        for q_data in json_data:
            mentioned = q_data.get('mentioned_entities', {})
            question = EthicalQuestion(
                question_number=q_data.get('question_number', 0),
                question_text=q_data.get('question_text', ''),
                question_type=QuestionType.BOARD_EXPLICIT.value,
                mentioned_entities=mentioned,
                mentioned_entity_uris=resolve_entity_labels_to_uris(mentioned, all_entities),
                related_provisions=q_data.get('related_provisions', []),
                extraction_reasoning=q_data.get('extraction_reasoning', ''),
                source=QuestionSource.LLM_EXTRACTED.value
            )
            questions.append(question)

        return questions

    def _parse_analytical_questions_response(
        self,
        response_text: str,
        all_entities: Dict[str, List],
        case_facts: Optional[str] = None,
    ) -> Dict[str, List[EthicalQuestion]]:
        """Parse analytical questions from LLM response.

        Implicit questions must carry a ``grounding_fact`` quote that appears
        in the case facts (when the facts are available for checking); an
        ungrounded implicit question is dropped with a logged reason.
        Numbering stays dense within each category.
        """
        result = {
            'implicit': [],
            'principle_tension': [],
            'theoretical': [],
            'counterfactual': []
        }

        json_data = parse_json_object(response_text, "analytical questions")
        if not json_data:
            return result

        # Number offsets: implicit=101+, principle_tension=201+, theoretical=301+, counterfactual=401+
        number_bases = {'implicit': 101, 'principle_tension': 201, 'theoretical': 301, 'counterfactual': 401}

        for category in result.keys():
            base = number_bases.get(category, 1)
            kept = 0
            for q_data in json_data.get(category, []):
                if not isinstance(q_data, dict):
                    continue
                grounding = (q_data.get('grounding_fact') or '').strip() or None
                if category == 'implicit':
                    text_preview = (q_data.get('question_text') or '')[:80]
                    if not grounding:
                        logger.info("implicit question dropped (no grounding_fact quote): %r",
                                    text_preview)
                        continue
                    if case_facts and not quote_appears_in(grounding, case_facts):
                        logger.info("implicit question dropped (grounding_fact not found in the "
                                    "case facts): %r / quote %r", text_preview, grounding[:80])
                        continue
                mentioned = q_data.get('mentioned_entities', {})
                question = EthicalQuestion(
                    question_number=base + kept,
                    question_text=q_data.get('question_text', ''),
                    question_type=category,
                    mentioned_entities=mentioned,
                    mentioned_entity_uris=resolve_entity_labels_to_uris(mentioned, all_entities),
                    related_provisions=q_data.get('related_provisions', []),
                    extraction_reasoning='',
                    source=QuestionSource.LLM_GENERATED.value,
                    source_question=q_data.get('source_question'),
                    ethical_framework=q_data.get('ethical_framework'),
                    grounding_fact=grounding if category == 'implicit' else None,
                )
                result[category].append(question)
                kept += 1

        return result

    def _question_to_dict(self, q: EthicalQuestion) -> Dict:
        """Convert EthicalQuestion to dict for backward compatibility."""
        return {
            'question_number': q.question_number,
            'question_text': q.question_text,
            'question_type': q.question_type,
            'mentioned_entities': q.mentioned_entities,
            'mentioned_entity_uris': q.mentioned_entity_uris,
            'related_provisions': q.related_provisions,
            'extraction_reasoning': q.extraction_reasoning,
            'source': q.source,
            'source_question': q.source_question,
            'ethical_framework': q.ethical_framework,
            'grounding_fact': q.grounding_fact,
            'label': f"Question_{q.question_number}"
        }

    def get_last_prompt_and_response(self) -> Dict:
        """Return last prompt and response for debugging."""
        return {
            'prompt': self.last_prompt,
            'response': self.last_response,
            'stage1_source': self.stage1_source.value if self.stage1_source else None
        }
