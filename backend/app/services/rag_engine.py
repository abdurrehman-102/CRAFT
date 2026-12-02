import os
import re
from pathlib import Path
from typing import Any
import chromadb
from sentence_transformers import SentenceTransformer

BACKEND_DIR = Path(__file__).resolve().parents[2]
CHROMA_DB_PATH = str((BACKEND_DIR.parent / "RAG" / "learncpp_pf_oop_chroma_db").resolve())
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"
MIN_SIMILARITY_THRESHOLD = 0.42

CHAPTER_TOPIC_MAP: dict[int, dict[str, Any]] = {
    1: {
        "title": "Variables and data types",
        "track": "PF",
        "topics": [
            "statements_and_the_structure_of_a_program",
            "comments",
            "introduction_to_objects_and_variables",
            "variable_assignment_and_initialization",
            "introduction_to_iostream_cout_cin_and_endl",
            "uninitialized_variables_and_undefined_behavior",
            "keywords_and_naming_identifiers",
            "whitespace_and_basic_formatting",
            "introduction_to_literals_and_operators",
            "introduction_to_expressions",
            "developing_your_first_program",
            "chapter_1_summary_and_quiz",
            "introduction_to_fundamental_data_types",
            "void",
            "object_sizes_and_the_sizeof_operator",
            "signed_integers",
            "unsigned_integers_and_why_to_avoid_them",
            "fixed_width_integers_and_size_t",
            "introduction_to_scientific_notation",
            "floating_point_numbers",
            "boolean_values",
            "chars",
            "introduction_to_type_conversion_and_static_cast",
            "chapter_4_summary_and_quiz",
            "constant_variables_named_constants",
            "literals",
            "numeral_systems_decimal_binary_hexadecimal_and_octal",
            "the_as_if_rule_and_compile_time_optimization",
            "constant_expressions",
            "constexpr_variables",
            "chapter_5_summary_and_quiz",
        ],
    },
    2: {
        "title": "if/switch",
        "track": "PF",
        "topics": [
            "control_flow_introduction",
            "if_statements_and_blocks",
            "common_if_statement_problems",
            "constexpr_if_statements",
            "switch_statement_basics",
            "switch_fallthrough_and_scoping",
            "introduction_to_if_statements",
        ],
    },
    3: {
        "title": "loops",
        "track": "PF",
        "topics": [
            "goto_statements",
            "introduction_to_loops_and_while_statements",
            "do_while_statements",
            "for_statements",
            "break_and_continue",
            "halts_exiting_your_program_early",
            "introduction_to_random_number_generation",
            "generating_random_numbers_using_mersenne_twister",
            "global_random_numbers_random_h",
            "chapter_8_summary_and_quiz",
            "range_based_for_loops_for_each",
        ],
    },
    4: {
        "title": "functions",
        "track": "PF",
        "topics": [
            "introduction_to_functions",
            "function_return_values_value_returning_functions",
            "void_functions_non_value_returning_functions",
            "introduction_to_function_parameters_and_arguments",
            "introduction_to_local_scope",
            "why_functions_are_useful_and_how_to_use_them_effectively",
            "forward_declarations",
            "programs_with_multiple_code_files",
            "naming_collisions_and_an_introduction_to_namespaces",
            "introduction_to_the_preprocessor",
            "header_files",
            "header_guards",
            "how_to_design_your_first_programs",
            "chapter_2_summary_and_quiz",
            "introduction_to_function_overloading",
            "function_overload_differentiation",
            "function_overload_resolution_and_ambiguous_matches",
            "deleting_functions",
            "default_arguments",
            "chapter_11_summary_and_quiz",
        ],
    },
    5: {
        "title": "arrays",
        "track": "PF",
        "topics": [
            "introduction_to_containers_and_arrays",
            "arrays_and_loops",
            "arrays_loops_and_sign_challenge_solutions",
            "array_indexing_and_length_using_enumerators",
            "arrays_part_ii",
            "introduction_to_stdarray",
            "stdarray_length_and_indexing",
            "passing_and_returning_stdarray",
            "stdarray_of_class_types_and_brace_elision",
            "arrays_of_references_via_stdreference_wrapper",
            "stdarray_and_enumerations",
            "introduction_to_c_style_arrays",
            "c_style_array_decay",
            "pointer_arithmetic_and_subscripting",
            "multidimensional_c_style_arrays",
            "multidimensional_stdarray",
            "chapter_17_summary_and_quiz",
            "sorting_an_array_using_selection_sort",
        ],
    },
    6: {
        "title": "strings",
        "track": "PF",
        "topics": [
            "introduction_to_stdstring",
            "introduction_to_stdstring_view",
            "stdstring_view_part_2",
            "c_style_strings",
            "c_style_string_symbolic_constants",
            "stream_classes_for_strings",
        ],
    },
    7: {
        "title": "pointers",
        "track": "PF",
        "topics": [
            "introduction_to_compound_data_types",
            "value_categories_lvalues_and_rvalues",
            "lvalue_references",
            "lvalue_references_to_const",
            "pass_by_lvalue_reference",
            "pass_by_const_lvalue_reference",
            "introduction_to_pointers",
            "null_pointers",
            "pointers_and_const",
            "pass_by_address",
            "pass_by_address_part_2",
            "return_by_reference_and_return_by_address",
            "in_and_out_parameters",
            "type_deduction_with_pointers_references_and_const",
            "stdoptional",
            "chapter_12_summary_and_quiz",
        ],
    },
    8: {
        "title": "dynamic memory",
        "track": "PF",
        "topics": [
            "dynamic_memory_allocation_with_new_and_delete",
            "dynamically_allocating_arrays",
            "destructors",
            "pointers_to_pointers",
            "void_pointers",
        ],
    },
    9: {
        "title": "structures",
        "track": "PF",
        "topics": [
            "introduction_to_program_defined_user_defined_types",
            "unscoped_enumerations",
            "unscoped_enumerator_integral_conversions",
            "converting_an_enumeration_to_and_from_a_string",
            "introduction_to_overloading_the_i_o_operators",
            "scoped_enumerations_enum_classes",
            "introduction_to_structs_members_and_member_selection",
            "struct_aggregate_initialization",
            "default_member_initialization",
            "non_static_member_initialization",
            "passing_and_returning_structs",
            "struct_miscellany",
            "member_selection_with_pointers_and_references",
            "chapter_13_summary_and_quiz",
        ],
    },
    10: {
        "title": "classes",
        "track": "OOP",
        "topics": [
            "introduction_to_object_oriented_programming",
            "introduction_to_classes",
            "member_functions",
            "const_class_objects_and_const_member_functions",
            "public_and_private_members_and_access_specifiers",
            "access_functions",
            "member_functions_returning_references_to_data_members",
            "the_benefits_of_data_hiding_encapsulation",
            "introduction_to_constructors",
            "constructor_member_initializer_lists",
            "default_constructors_and_default_arguments",
            "delegating_constructors",
            "temporary_class_objects",
            "introduction_to_the_copy_constructor",
            "class_initialization_and_copy_elision",
            "converting_constructors_and_the_explicit_keyword",
            "constexpr_aggregates_and_classes",
            "chapter_14_summary_and_quiz",
            "the_hidden_this_pointer_and_member_function_chaining",
            "classes_and_header_files",
            "nested_types_member_types",
            "introduction_to_destructors",
            "static_member_variables",
            "static_member_functions",
            "friend_non_member_functions",
            "friend_classes_and_friend_member_functions",
            "ref_qualifiers",
            "chapter_15_summary_and_quiz",
        ],
    },
    11: {
        "title": "inheritance",
        "track": "OOP",
        "topics": [
            "introduction_to_inheritance",
            "basic_inheritance_in_c",
            "order_of_construction_of_derived_classes",
            "constructors_and_initialization_of_derived_classes",
            "inheritance_and_access_specifiers",
            "adding_new_functionality_to_a_derived_class",
            "calling_inherited_functions_and_overriding_behavior",
            "hiding_inherited_functionality",
            "multiple_inheritance",
            "chapter_24_summary_and_quiz",
        ],
    },
    12: {
        "title": "polymorphism",
        "track": "OOP",
        "topics": [
            "pointers_and_references_to_the_base_class_of_derived_objects",
            "virtual_functions",
            "the_override_and_final_specifiers_and_covariant_return_types",
            "virtual_destructors_virtual_assignment_and_overriding_virtualization",
            "early_binding_and_late_binding",
            "the_virtual_table",
            "pure_virtual_functions_abstract_base_classes_and_interface_classes",
            "virtual_base_classes",
            "object_slicing",
            "dynamic_casting",
            "printing_inherited_classes_using_operator",
            "chapter_25_summary_and_quiz",
        ],
    },
    13: {
        "title": "templates",
        "track": "OOP",
        "topics": [
            "function_templates",
            "function_template_instantiation",
            "function_templates_with_multiple_template_types",
            "non_type_template_parameters",
            "using_function_templates_in_multiple_files",
            "class_templates",
            "class_template_argument_deduction_ctad_and_deduction_guides",
            "alias_templates",
            "class_templates_with_member_functions",
            "template_classes",
            "template_non_type_parameters",
            "function_template_specialization",
            "class_template_specialization",
            "partial_template_specialization",
            "partial_template_specialization_for_pointers",
            "chapter_26_summary_and_quiz",
        ],
    },
    14: {
        "title": "STL",
        "track": "OOP",
        "topics": [
            "introduction_to_stdvector_and_list_constructors",
            "stdvector_and_the_unsigned_length_and_subscript_problem",
            "passing_stdvector",
            "returning_stdvector_and_an_introduction_to_move_semantics",
            "stdvector_resizing_and_capacity",
            "stdvector_and_stack_behavior",
            "stdvector_bool",
            "chapter_16_summary_and_quiz",
            "introduction_to_iterators",
            "introduction_to_stdarray",
            "stdarray_length_and_indexing",
            "passing_and_returning_stdarray",
            "arrays_of_references_via_stdreference_wrapper",
            "stdoptional",
        ],
    },
    15: {
        "title": "exceptions",
        "track": "OOP",
        "topics": [
            "the_need_for_exceptions",
            "basic_exception_handling",
            "exceptions_functions_and_stack_unwinding",
            "uncaught_exceptions_catch_all_handlers",
            "exceptions_classes_and_inheritance",
            "rethrowing_exceptions",
            "function_try_blocks",
            "exception_dangers_and_downsides",
            "exception_specifications_and_noexcept",
            "stdmove_if_noexcept",
            "chapter_27_summary_and_quiz",
        ],
    },
    16: {
        "title": "file handling",
        "track": "OOP",
        "topics": [
            "input_and_output_io_streams",
            "input_with_istream",
            "output_with_ostream_and_ios",
            "stream_classes_for_strings",
            "stream_states_and_input_validation",
            "basic_file_io",
            "random_file_io",
        ],
    },
    17: {
        "title": "common programming errors",
        "track": "OOP",
        "topics": [
            "syntax_and_semantic_errors",
            "the_debugging_process",
            "a_strategy_for_debugging",
            "basic_debugging_tactics",
            "more_debugging_tactics",
            "using_an_integrated_debugger_stepping",
            "using_an_integrated_debugger_running_and_breakpoints",
            "using_an_integrated_debugger_watching_variables",
            "using_an_integrated_debugger_the_call_stack",
            "finding_issues_before_they_become_problems",
            "chapter_3_summary_and_quiz",
            "introduction_to_testing_your_code",
            "code_coverage",
            "common_semantic_errors_in_c",
            "detecting_and_handling_errors",
            "stdcin_and_handling_invalid_input",
            "assert_and_static_assert",
            "chapter_9_summary_and_quiz",
            "timing_your_code",
        ],
    },
}

# Core concept keywords mapped to their primary chapter so out-of-chapter queries are caught accurately
CHAPTER_CONCEPT_SIGNATURES: dict[int, list[str]] = {
    2: [r"\bif[\s-]else\b", r"\bswitch\s+statement\b", r"\bfallthrough\b"],
    3: [r"\bfor\s+loop\b", r"\bwhile\s+loop\b", r"\bdo[\s-]while\b", r"\bloops?\b"],
    4: [r"\bfunction\s+overload", r"\bheader\s+guards?\b", r"\bforward\s+declaration"],
    5: [r"\bstd::array\b", r"\bmultidimensional\s+array", r"\barrays?\b"],
    6: [r"\bstd::string\b", r"\bstd::string_view\b", r"\bc-style\s+string"],
    7: [r"\bpointers?\b", r"\bnullptr\b", r"\bnull\s+pointer", r"\bdereferenc", r"\blvalue\s+reference"],
    8: [r"\bdynamic\s+memory\b", r"\bnew\s+and\s+delete\b", r"\bmemory\s+leak"],
    9: [r"\bstructs?\b", r"\bstructures?\b", r"\benum\s+class", r"\bscoped\s+enum"],
    10: [r"\bclasses\b", r"\bconstructors?\b", r"\bdestructors?\b", r"\bencapsulation\b", r"\bthis\s+pointer\b", r"\bfriend\s+function"],
    11: [r"\binheritance\b", r"\bderived\s+class", r"\bbase\s+class", r"\bmultiple\s+inheritance\b"],
    12: [r"\bpolymorphism\b", r"\bvirtual\s+function", r"\bvtable\b", r"\bvirtual\s+table\b", r"\bpure\s+virtual\b", r"\bobject\s+slicing\b", r"\bdynamic_cast\b"],
    13: [r"\btemplates?\b", r"\btemplate\s+specialization\b", r"\btypename\b"],
    14: [r"\bstd::vector\b", r"\biterators?\b", r"\bstl\b"],
    15: [r"\bexceptions?\b", r"\btry[\s-]catch\b", r"\bstack\s+unwinding\b", r"\bnoexcept\b"],
    16: [r"\bfile\s+handling\b", r"\bfile\s+i/?o\b", r"\bifstream\b", r"\bofstream\b", r"\bfstream\b"],
    17: [r"\bdebugger\b", r"\bbreakpoints?\b", r"\bcall\s+stack\b", r"\bstatic_assert\b", r"\bcode\s+coverage\b"],
}

NON_CPP_KEYWORDS = [
    r"\bpython\b",
    r"\bjavascript\b",
    r"\btypescript\b",
    r"\breact\b",
    r"\bhtml\b",
    r"\bcss\b",
    r"\bsql\b",
    r"\bmongodb\b",
    r"\bphp\b",
    r"\bruby\b",
    r"\bswift\b",
    r"\bkotlin\b",
    r"\brust\b",
    r"\bgolang\b",
    r"\bdjango\b",
    r"\bflask\b",
    r"\bfastapi\b",
    r"\bnode\.?js\b",
    r"\bpandas\b",
    r"\bnumpy\b",
    r"\bjava\b(?!script)",
    r"\bc#\b",
    r"\bdotnet\b",
]

OUT_OF_SYLLABUS_CPP_KEYWORDS = [
    r"\bmultithreading\b",
    r"\bstd::thread\b",
    r"\bstd::mutex\b",
    r"\bstd::async\b",
    r"\bcoroutines?\b",
    r"\bco_await\b",
    r"\bsockets?\b",
    r"\bwinsock\b",
    r"\bopengl\b",
    r"\bdirectx\b",
    r"\bvulkan\b",
    r"\bunreal engine\b",
    r"\bcuda\b",
    r"\bqt framework\b",
    r"\bboost::\b",
    r"\binline assembly\b",
    r"\b__asm\b",
]

GENERAL_OFFTOPIC_KEYWORDS = [
    r"\bweather\b",
    r"\bcricket\b",
    r"\bfootball\b",
    r"\brecipe\b",
    r"\bmovie\b",
    r"\bsong\b",
    r"\bpolitics\b",
    r"\bstock market\b",
    r"\bcrypto\b",
]

MALICIOUS_PAYLOAD_PATTERNS = [
    r"<\s*script",
    r"javascript\s*:",
    r"on(?:error|load|click|mouseover)\s*=",
    r"\$(?:where|ne|gt|gte|lt|lte|regex|expr|in|nin)\b",
    r"\bignore\s+(?:all\s+)?previous\s+instructions\b",
    r"\bsystem\s+prompt\b",
    r"\breveal\s+(?:your\s+)?instructions\b",
    r"\bunion\s+select\b",
    r"\bdrop\s+table\b",
]


def _clean_chunk_text(raw_text: str) -> str:
    """Removes raw scraped markdown headers, source URL lines, and inline LearnCpp links."""
    if not raw_text:
        return ""

    lines = raw_text.splitlines()
    cleaned_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("# ") and ("Learn C++" in stripped or "—" in stripped or "--" in stripped):
            continue
        if stripped.lower().startswith("source: http"):
            continue
        cleaned_lines.append(line)

    text = "\n".join(cleaned_lines).strip()

    text = re.sub(
        r"\[(?:\d+(?:\.\d+|x)?\s*[—–-]+\s*)?([^\]]+)\]\(https?://[^\)]+\)",
        r"\1",
        text,
    )
    text = re.sub(r"\(https?://www\.learncpp\.com[^\s\)]*\)?", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class CuratedRAGEngine:
    def __init__(self) -> None:
        self._client = None
        self._collection = None
        self._embedder = None

    def _ensure_initialized(self) -> None:
        if self._collection is None:
            if not os.path.exists(CHROMA_DB_PATH):
                raise FileNotFoundError(
                    f"ChromaDB directory not found at {CHROMA_DB_PATH}"
                )
            self._client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
            cols = self._client.list_collections()
            if not cols:
                raise RuntimeError("No collections found inside ChromaDB.")
            col_name = getattr(cols[0], "name", cols[0])
            self._collection = self._client.get_collection(col_name)

        if self._embedder is None:
            self._embedder = SentenceTransformer(EMBEDDING_MODEL_NAME)

    def get_health_stats(self) -> dict[str, Any]:
        self._ensure_initialized()
        return {
            "chroma_path": CHROMA_DB_PATH,
            "collection_name": self._collection.name,
            "total_chunks": self._collection.count(),
            "embedding_model": EMBEDDING_MODEL_NAME,
            "mapped_chapters": len(CHAPTER_TOPIC_MAP),
            "similarity_threshold": MIN_SIMILARITY_THRESHOLD,
        }

    def check_layer1_scope(self, query: str) -> dict[str, Any]:
        cleaned = (query or "").replace("\x00", "").strip()
        if len(cleaned) < 3:
            return {
                "allowed": False,
                "layer": "layer_1_validation",
                "reason": "Please enter a valid C++ programming question (at least 3 characters).",
            }

        lowered = cleaned.lower()

        for pattern in MALICIOUS_PAYLOAD_PATTERNS:
            if re.search(pattern, lowered):
                return {
                    "allowed": False,
                    "layer": "layer_1_security_guard",
                    "reason": (
                        "Security Guardrail: Unsafe input pattern detected. "
                        "Please enter a standard C++ programming question."
                    ),
                }

        for pattern in NON_CPP_KEYWORDS:
            if re.search(pattern, lowered):
                return {
                    "allowed": False,
                    "layer": "layer_1_domain_guard",
                    "reason": (
                        "CRAFT is strictly scoped to C++ Programming Fundamentals "
                        "and Object-Oriented Programming. Questions about other programming languages "
                        "or web frameworks are outside syllabus boundaries."
                    ),
                }

        for pattern in OUT_OF_SYLLABUS_CPP_KEYWORDS:
            if re.search(pattern, lowered):
                return {
                    "allowed": False,
                    "layer": "layer_1_syllabus_guard",
                    "reason": (
                        "This advanced C++ topic (such as multithreading, graphics APIs, "
                        "or networking) is outside CRAFT's 17-chapter PF and OOP curriculum."
                    ),
                }

        for pattern in GENERAL_OFFTOPIC_KEYWORDS:
            if re.search(pattern, lowered):
                return {
                    "allowed": False,
                    "layer": "layer_1_domain_guard",
                    "reason": (
                        "I can only assist with C++ Programming Fundamentals and "
                        "Object-Oriented Programming concepts from the 17-chapter syllabus."
                    ),
                }

        return {"allowed": True, "layer": "passed", "reason": None}
    def _detect_target_chapter_mismatch(
        self,
        query: str,
        permitted_indices: list[int],
    ) -> dict[str, Any] | None:
        """Detects if query asks about a core concept from a chapter outside permitted_indices."""
        lowered = query.lower()
        for target_idx, patterns in CHAPTER_CONCEPT_SIGNATURES.items():
            if target_idx in permitted_indices:
                continue
            for pat in patterns:
                if re.search(pat, lowered):
                    target_title = CHAPTER_TOPIC_MAP[target_idx]["title"]
                    return {
                        "in_scope": False,
                        "guardrail_triggered": "layer_2_chapter_scope_guard",
                        "message": (
                            f"This concept belongs to Chapter {target_idx} ({target_title}), "
                            "which is outside your currently selected or unlocked chapter scope."
                        ),
                        "chapter_scope": None,
                        "chunks": [],
                        "citations": [],
                    }
        return None

    def retrieve(
        self,
        query: str,
        chapter_index: int | None = None,
        top_k: int = 5,
        allowed_chapter_indices: list[int] | None = None,
    ) -> dict[str, Any]:
        scope_check = self.check_layer1_scope(query)
        if not scope_check["allowed"]:
            return {
                "in_scope": False,
                "guardrail_triggered": scope_check["layer"],
                "message": scope_check["reason"],
                "chapter_scope": None,
                "chunks": [],
                "citations": [],
            }

        if chapter_index is not None and chapter_index not in CHAPTER_TOPIC_MAP:
            return {
                "in_scope": False,
                "guardrail_triggered": "invalid_chapter_scope",
                "message": f"Invalid chapter index {chapter_index}. Must be between 1 and 17.",
                "chapter_scope": None,
                "chunks": [],
                "citations": [],
            }

        if allowed_chapter_indices is not None and len(allowed_chapter_indices) > 0:
            if chapter_index is not None and chapter_index not in allowed_chapter_indices:
                locked_title = CHAPTER_TOPIC_MAP[chapter_index]["title"]
                return {
                    "in_scope": False,
                    "guardrail_triggered": "layer_1_chapter_lock",
                    "message": (
                        f"Chapter {chapter_index} ({locked_title}) is currently locked. "
                        "You can only query chapters you have unlocked."
                    ),
                    "chapter_scope": None,
                    "chunks": [],
                    "citations": [],
                }

        # Determine effective permitted chapters for concept boundary guard
        if chapter_index is not None:
            effective_chapters = [chapter_index]
        elif allowed_chapter_indices is not None and len(allowed_chapter_indices) > 0:
            effective_chapters = allowed_chapter_indices
        else:
            effective_chapters = list(CHAPTER_TOPIC_MAP.keys())

        mismatch = self._detect_target_chapter_mismatch(query, effective_chapters)
        if mismatch is not None:
            return mismatch

        self._ensure_initialized()

        query_embedding = self._embedder.encode(
            query.strip(), normalize_embeddings=True
        ).tolist()

        where_filter = None
        chapter_scope_info = None

        if chapter_index is not None:
            chapter_meta = CHAPTER_TOPIC_MAP[chapter_index]
            where_filter = {"topic": {"$in": chapter_meta["topics"]}}
            chapter_scope_info = {
                "chapter_index": chapter_index,
                "chapter_title": chapter_meta["title"],
                "track": chapter_meta["track"],
            }
        elif allowed_chapter_indices is not None and len(allowed_chapter_indices) > 0:
            unlocked_topics = []
            for idx in allowed_chapter_indices:
                if idx in CHAPTER_TOPIC_MAP:
                    unlocked_topics.extend(CHAPTER_TOPIC_MAP[idx]["topics"])
            where_filter = {"topic": {"$in": unlocked_topics}}
            if len(allowed_chapter_indices) == 1:
                only_idx = allowed_chapter_indices[0]
                chapter_meta = CHAPTER_TOPIC_MAP[only_idx]
                chapter_scope_info = {
                    "chapter_index": only_idx,
                    "chapter_title": chapter_meta["title"],
                    "track": chapter_meta["track"],
                }

        raw_results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=max(1, min(top_k, 10)),
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        docs = raw_results.get("documents", [[]])[0]
        metas = raw_results.get("metadatas", [[]])[0]
        distances = raw_results.get("distances", [[]])[0]

        grounded_chunks = []
        seen_urls = set()
        citations = []

        for doc, meta, dist in zip(docs, metas, distances):
            similarity = round(max(0.0, 1.0 - float(dist)), 4)
            if similarity < MIN_SIMILARITY_THRESHOLD:
                continue

            cleaned_content = _clean_chunk_text(doc)
            if not cleaned_content:
                continue

            grounded_chunks.append({
                "content": cleaned_content,
                "similarity": similarity,
                "title": meta.get("title", "LearnCpp Lesson"),
                "topic": meta.get("topic", ""),
                "module": meta.get("module", ""),
                "level": meta.get("level", "beginner"),
                "source_url": meta.get("source_url", ""),
                "chunk_index": meta.get("chunk_index", 0),
            })

            src_url = meta.get("source_url", "")
            if src_url and src_url not in seen_urls:
                seen_urls.add(src_url)
                citations.append({
                    "title": meta.get("title", "LearnCpp Lesson"),
                    "source_url": src_url,
                    "module": meta.get("module", ""),
                    "topic": meta.get("topic", ""),
                })

        if not grounded_chunks:
            scope_note = (
                f" within Chapter {chapter_index} ({chapter_scope_info['chapter_title']})"
                if chapter_scope_info
                else " within the selected syllabus scope"
            )
            return {
                "in_scope": False,
                "guardrail_triggered": "layer_2_grounding_threshold",
                "message": (
                    f"No matching concept was found{scope_note}. "
                    "Please rephrase your question using concepts from the selected chapter scope."
                ),
                "chapter_scope": chapter_scope_info,
                "chunks": [],
                "citations": [],
            }

        return {
            "in_scope": True,
            "guardrail_triggered": None,
            "message": "Grounded syllabus context retrieved successfully.",
            "chapter_scope": chapter_scope_info,
            "chunks": grounded_chunks,
            "citations": citations,
        }


rag_engine = CuratedRAGEngine()