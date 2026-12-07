from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.project_pack import (  # noqa: E402
    apply_project_profile_checkpoint,
    create_run_pack,
    init_project,
    load_project_pack,
    refresh_project_manifest,
)
from super_uk_content.learning import (  # noqa: E402
    apply_project_correction,
    prepare_project_learning_intake,
    prepare_training_review_receipt,
    preview_project_correction,
    rollback_project_correction,
)
from super_uk_content.knowledge import index_knowledge_sources  # noqa: E402
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_pack import verify_run_integrity  # noqa: E402
from super_uk_content.style import (  # noqa: E402
    STYLE_BLOCKS,
    activate_style_policy,
    compile_style_instruction_pack,
    empty_style_policy,
    validate_compiled_style_instruction_pack,
    validate_style_policy,
    validate_style_source_snapshots,
    validate_style_transition,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_bytes,
    sha256_file,
    write_json,
    write_yaml,
)


def _rule(
    rule_id: str,
    evidence_id: str,
    instruction: str,
    *,
    replaces: list[str] | None = None,
) -> dict:
    return {
        "rule_id": rule_id,
        "instruction": instruction,
        "description": (
            "Паттерн описывает наблюдаемую манеру подачи мысли и не меняет "
            "факты или требования материала."
        ),
        "applies_to": ["объяснение", "рекомендация"],
        "exceptions": [],
        "pattern_steps": ["Сформулировать мысль", "Объяснить её читателю"],
        "strength": "situational",
        "evidence_refs": [evidence_id],
        "origin": "reference_pattern",
        "check": "Узнаётся ли подтверждённый способ подачи мысли?",
        "replaces_rule_ids": list(replaces or []),
    }


def _dimensions(
    *,
    formats: list[str] | None = None,
    channels: list[str] | None = None,
    platforms: list[str] | None = None,
    audiences: list[str] | None = None,
    authors: list[str] | None = None,
) -> dict[str, list[str]]:
    return {
        "formats": list(formats or []),
        "channels": list(channels or []),
        "platforms": list(platforms or []),
        "audiences": list(audiences or []),
        "authors": list(authors or []),
    }


def _append_source_evidence(
    profile: dict,
    *,
    source_id: str,
    evidence_id: str,
    source_type: str = "reference_text",
    contexts: dict[str, list[str]] | None = None,
    excerpt: str = "Дополнительный подтверждённый фрагмент стиля.",
) -> None:
    source_text = f"Источник {source_id}\n\n{excerpt}"
    profile["style_policy"]["sources"].append({
        "source_id": source_id,
        "source_ref": f"training/style-sources/{source_id}.md",
        "source_type": source_type,
        "content_sha256": sha256_bytes(source_text.encode("utf-8")),
        "role": "Подтверждает отдельное наблюдаемое правило стиля.",
        "contexts": contexts or _dimensions(),
    })
    profile["style_policy"]["evidence"].append({
        "evidence_id": evidence_id,
        "source_id": source_id,
        "excerpt": excerpt,
        "locator": "paragraph-1",
        "excerpt_sha256": sha256_bytes(excerpt.encode("utf-8")),
    })


def _candidate_style() -> dict:
    profile = empty_style_policy("ru")
    profile["status"] = "candidate"
    policy = profile["style_policy"]
    excerpt = (
        "Сначала дайте читателю ясный вывод. После этого спокойно объясните, "
        "почему он применим."
    )
    source_text = "Референс компании\n\n" + excerpt
    policy["sources"] = [{
        "source_id": "source-one",
        "source_ref": "training/style-sources/source-one.md",
        "source_type": "reference_text",
        "content_sha256": sha256_bytes(source_text.encode("utf-8")),
        "role": "Подтверждает голос и способ развития мысли.",
        "contexts": _dimensions(formats=["medical_article"]),
    }]
    policy["evidence"] = [{
        "evidence_id": "evidence-one",
        "source_id": "source-one",
        "excerpt": excerpt,
        "locator": "paragraph-2",
        "excerpt_sha256": sha256_bytes(excerpt.encode("utf-8")),
    }]
    policy["style_core"]["voice"] = [
        _rule(
            "rule-answer-first",
            "evidence-one",
            "Сначала формулируйте ясный вывод, затем объясняйте его.",
        )
    ]
    policy["style_core"]["article_patterns"] = [
        _rule(
            "rule-general-flow",
            "evidence-one",
            "Развивайте материал от вывода к спокойному объяснению.",
        )
    ]
    policy["style_core"]["good_examples"] = [{
        "example_id": "example-one",
        "text": excerpt,
        "function": "Показывает прямой вывод и последующее объяснение.",
        "evidence_ref": "evidence-one",
        "supports_rule_ids": ["rule-answer-first", "rule-general-flow"],
    }]
    policy["style_core"]["anti_patterns"] = [{
        "anti_pattern_id": "anti-delayed-answer",
        "description": "Ответ появляется только после длинного общего вступления.",
        "repair": "Перенесите основной вывод в начало смыслового блока.",
        "origin": "derived_from_positive_rule",
        "rule_refs": ["rule-answer-first"],
        "evidence_refs": ["evidence-one"],
    }]
    policy["style_core"]["quality_checks"] = [{
        "check_id": "check-answer-first",
        "question": "Понятен ли читателю основной вывод до объяснения?",
        "repair": "Сформулируйте вывод раньше и сохраните исходный смысл.",
        "severity": "advisory",
        "rule_refs": ["rule-answer-first"],
    }]
    policy["format_overlays"] = [{
        "overlay_id": "medical-article",
        "label": "Медицинская статья",
        "applies_to": _dimensions(formats=["medical_article"]),
        "blocks": {
            "article_patterns": [
                _rule(
                    "rule-medical-flow",
                    "evidence-one",
                    "Формулируйте вывод осторожно и сразу обозначайте границы.",
                    replaces=["rule-general-flow"],
                )
            ]
        },
    }]
    return profile


def _prepare_style_learning(
    root: Path,
    style_policy: dict,
    behavior_preview: dict,
) -> tuple[dict, str, dict]:
    prepared = prepare_project_learning_intake(
        root,
        target_file="profiles/style/default.yaml",
        field="style_policy",
        new_value=style_policy,
        behavior_preview=behavior_preview,
        feedback_kind="user_correction",
        feedback_text="Apply only the independently reviewed style correction.",
        producer_id="producer:style-training",
        expected_manifest_sha256=sha256_file(
            root / "project-pack/manifest.json"
        ),
    )
    review = prepare_training_review_receipt(
        **prepared["review_bindings"],
        reviewer_id="reviewer:style-training",
        reviewed_at="2026-08-25T11:55:00+00:00",
        verdict="pass",
        findings=["The candidate remains inside the Style Policy field."],
    )
    return prepared["proposal"], prepared["intake_ref"], review


def _write_utf8_exact(path: Path, text: str) -> None:
    """Keep fixture bytes platform-neutral; production hashes remain byte-exact."""

    path.write_bytes(text.encode("utf-8"))


class StylePolicyV2Test(unittest.TestCase):
    def test_training_rejects_inexact_excerpt_before_intake_or_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Evidence preflight")
            candidate = _candidate_style()
            source = candidate['style_policy']['sources'][0]
            original_excerpt = candidate['style_policy']['evidence'][0]['excerpt']
            snapshot = "Референс компании\n\n" + original_excerpt.replace('После этого', 'После\nэтого')
            path = root/'project-pack'/source['source_ref']; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(snapshot, encoding='utf-8')
            source['content_sha256'] = sha256_bytes(snapshot.encode('utf-8'))
            refresh_project_manifest(root)
            manifest = (root/'project-pack/manifest.json').read_bytes()
            before = sorted(str(p.relative_to(root)) for p in (root/'project-pack').rglob('*') if p.is_file())
            with self.assertRaisesRegex(ValueError, 'project_learning_style_source_preflight.*style-evidence-extract'):
                prepare_project_learning_intake(root, target_file='profiles/style/default.yaml', field='style_policy',
                    new_value=candidate['style_policy'], behavior_preview={'before': 'Факт.', 'after': 'Факт.'},
                    feedback_kind='user_feedback', feedback_text='Подготовить предложение.', producer_id='producer:preflight',
                    expected_manifest_sha256=sha256_file(root/'project-pack/manifest.json'))
            self.assertEqual((root/'project-pack/manifest.json').read_bytes(), manifest)
            self.assertEqual(sorted(str(p.relative_to(root)) for p in (root/'project-pack').rglob('*') if p.is_file()), before)

    def test_schema_uses_closed_typed_source_and_overlay_dimensions(self) -> None:
        schema_path = SKILL_ROOT / "references/system/schemas/style-profile.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        dimensions = schema["$defs"]["selectorDimensions"]
        self.assertFalse(dimensions["additionalProperties"])
        self.assertEqual(
            {"formats", "channels", "platforms", "audiences", "authors"},
            set(dimensions["required"]),
        )
        self.assertEqual(
            {"$ref": "#/$defs/selectorDimensions"},
            schema["$defs"]["source"]["properties"]["contexts"],
        )
        self.assertEqual(
            {"$ref": "#/$defs/overlayDimensions"},
            schema["$defs"]["formatOverlay"]["properties"]["applies_to"],
        )

    def test_closed_nine_block_policy_activates_with_evidence(self) -> None:
        candidate = _candidate_style()
        self.assertEqual([], validate_style_policy(candidate))
        self.assertEqual(
            set(STYLE_BLOCKS),
            set(candidate["style_policy"]["style_core"]),
        )
        active = activate_style_policy(
            candidate,
            approved_by="maxim",
            approved_at="2026-08-25T12:00:00+00:00",
            approval_ref="conversation:style-approval-1",
        )
        self.assertEqual("active", active["status"])
        self.assertEqual([], validate_style_policy(active))

    def test_unknown_fields_and_unbound_or_tampered_evidence_are_rejected(self) -> None:
        unknown = _candidate_style()
        unknown["style_policy"]["bad_examples"] = []
        self.assertTrue(
            any("style_field_unknown:style_policy.bad_examples" in value
                for value in validate_style_policy(unknown))
        )

        tampered = _candidate_style()
        tampered["style_policy"]["evidence"][0]["excerpt"] += " Подмена."
        self.assertTrue(
            any("style_evidence_excerpt_hash_mismatch" in value
                for value in validate_style_policy(tampered))
        )

        unbound = _candidate_style()
        unbound["style_policy"]["style_core"]["voice"][0][
            "evidence_refs"
        ] = ["missing-evidence"]
        self.assertTrue(
            any("style_evidence_ref_unbound" in value
                for value in validate_style_policy(unbound))
        )

    def test_style_scope_firewall_rejects_hidden_technical_rules(self) -> None:
        seo = _candidate_style()
        seo["style_policy"]["style_core"]["voice"][0]["instruction"] = (
            "Вставляй главный ключ в каждый H2 и повторяй его пять раз."
        )
        blockers = validate_style_policy(seo)
        self.assertTrue(
            any("seo_heading_or_metadata" in value for value in blockers)
        )
        self.assertTrue(
            any("seo_phrase_manipulation" in value for value in blockers)
        )

        weighted = _candidate_style()
        weighted["style_policy"]["style_core"]["voice"][0]["description"] = (
            "Использовать 60% одного референса и 40% другого."
        )
        self.assertTrue(
            any("numeric_style_blending" in value
                for value in validate_style_policy(weighted))
        )

        source_policy = _candidate_style()
        source_policy["style_policy"]["style_core"]["voice"][0][
            "instruction"
        ] = "Всегда ищи официальные источники и добавляй ссылки."
        self.assertTrue(
            any("research_or_citation_policy" in value
                for value in validate_style_policy(source_policy))
        )

        hidden_example_instruction = _candidate_style()
        hidden_example_instruction["style_policy"]["style_core"][
            "good_examples"
        ][0]["function"] = "Показывает, как вставлять ключевую фразу в H2."
        self.assertTrue(
            any("seo_heading_or_metadata" in value
                for value in validate_style_policy(hidden_example_instruction))
        )

        forbidden = {
            "technical_markup_policy": (
                "Добавляйте HTML-разметку и JSON-LD schema markup."
            ),
            "route_or_pipeline_policy": (
                "Запускайте отдельный pipeline и переключайте маршрут агента."
            ),
            "medical_or_legal_safety_policy": (
                "Всегда добавляйте медицинский дисклеймер и совет обратиться к врачу."
            ),
            "business_claim_or_positioning": (
                "Называйте компанию лидером рынка."
            ),
            "global_typography_policy": (
                "Никогда не используйте тире, дефисы и кавычки-ёлочки."
            ),
        }
        for blocker_code, directive in forbidden.items():
            with self.subTest(blocker_code=blocker_code):
                candidate = _candidate_style()
                candidate["style_policy"]["style_core"]["voice"][0][
                    "instruction"
                ] = directive
                self.assertTrue(
                    any(
                        blocker_code in value
                        for value in validate_style_policy(candidate)
                    )
                )

        legitimate = _candidate_style()
        legitimate["style_policy"]["style_core"]["voice"][0][
            "instruction"
        ] = "Пишите для специалистов по SEO прямо и без снисходительного тона."
        self.assertEqual([], validate_style_policy(legitimate))

    def test_rule_strength_and_anti_pattern_provenance_are_bounded(self) -> None:
        inferred_mandatory = _candidate_style()
        inferred_mandatory["style_policy"]["style_core"]["voice"][0][
            "strength"
        ] = "mandatory"
        self.assertTrue(
            any("style_mandatory_rule_requires_explicit_provenance" in value
                for value in validate_style_policy(inferred_mandatory))
        )

        explicit_mandatory = _candidate_style()
        rule = explicit_mandatory["style_policy"]["style_core"]["voice"][0]
        rule["strength"] = "mandatory"
        rule["origin"] = "company_brief"
        self.assertTrue(
            any("style_rule_origin_source_type_mismatch" in value
                for value in validate_style_policy(explicit_mandatory))
        )

        _append_source_evidence(
            explicit_mandatory,
            source_id="source-brief",
            evidence_id="evidence-brief",
            source_type="company_brief",
        )
        rule["evidence_refs"] = ["evidence-brief"]
        explicit_mandatory["style_policy"]["style_core"]["anti_patterns"][0][
            "evidence_refs"
        ] = ["evidence-brief"]
        self.assertEqual([], validate_style_policy(explicit_mandatory))

        explicit_anti = _candidate_style()
        anti = explicit_anti["style_policy"]["style_core"]["anti_patterns"][0]
        anti["origin"] = "explicit_user_feedback"
        anti["rule_refs"] = []
        self.assertTrue(
            any("style_anti_origin_source_type_mismatch" in value
                for value in validate_style_policy(explicit_anti))
        )
        _append_source_evidence(
            explicit_anti,
            source_id="source-feedback",
            evidence_id="evidence-feedback",
            source_type="user_feedback",
        )
        anti["evidence_refs"] = ["evidence-feedback"]
        self.assertEqual([], validate_style_policy(explicit_anti))

        rejected = _candidate_style()
        rejected_anti = rejected["style_policy"]["style_core"][
            "anti_patterns"
        ][0]
        rejected_anti["origin"] = "rejected_output"
        rejected_anti["rule_refs"] = []
        _append_source_evidence(
            rejected,
            source_id="source-rejected",
            evidence_id="evidence-rejected",
            source_type="rejected_output",
        )
        rejected_anti["evidence_refs"] = ["evidence-rejected"]
        self.assertEqual([], validate_style_policy(rejected))

        derived_anti = _candidate_style()
        derived_anti["style_policy"]["style_core"]["anti_patterns"][0][
            "rule_refs"
        ] = []
        self.assertTrue(
            any("style_array_nonempty_required" in value
                for value in validate_style_policy(derived_anti))
        )

        lineage_mismatch = _candidate_style()
        _append_source_evidence(
            lineage_mismatch,
            source_id="source-two",
            evidence_id="evidence-two",
            contexts=_dimensions(formats=["guide"]),
        )
        lineage_mismatch["style_policy"]["style_core"]["anti_patterns"][0][
            "evidence_refs"
        ] = ["evidence-one", "evidence-two"]
        self.assertTrue(
            any("style_derived_anti_evidence_lineage_mismatch" in value
                for value in validate_style_policy(lineage_mismatch))
        )

    def test_nonmandatory_style_rules_can_only_raise_advisory_checks(self) -> None:
        for severity in ("minor", "major", "blocker"):
            with self.subTest(severity=severity):
                inferred = _candidate_style()
                inferred["style_policy"]["style_core"]["quality_checks"][0][
                    "severity"
                ] = severity
                self.assertTrue(
                    any(
                        "style_nonmandatory_rule_check_must_be_advisory" in value
                        for value in validate_style_policy(inferred)
                    )
                )

        explicit = _candidate_style()
        rule = explicit["style_policy"]["style_core"]["voice"][0]
        rule["strength"] = "mandatory"
        rule["origin"] = "company_brief"
        _append_source_evidence(
            explicit,
            source_id="source-brief",
            evidence_id="evidence-brief",
            source_type="company_brief",
        )
        rule["evidence_refs"] = ["evidence-brief"]
        explicit["style_policy"]["style_core"]["anti_patterns"][0][
            "evidence_refs"
        ] = ["evidence-brief"]
        explicit["style_policy"]["style_core"]["quality_checks"][0][
            "severity"
        ] = "blocker"
        self.assertEqual([], validate_style_policy(explicit))

    def test_numeric_machine_fitting_fields_are_not_style_policy_fields(self) -> None:
        for field, value in (
            ("target_list_count", 3),
            ("paragraph_word_range", [45, 70]),
            ("rhythm_score", 0.92),
            ("format_ratio", {"list": 0.3}),
        ):
            with self.subTest(field=field):
                candidate = _candidate_style()
                candidate["style_policy"]["style_core"]["voice"][0][field] = value
                self.assertTrue(
                    any(
                        f"style_field_unknown:style_policy.style_core.voice[0].{field}"
                        in blocker
                        for blocker in validate_style_policy(candidate)
                    )
                )

    def test_preferred_core_reference_requires_cross_format_evidence(self) -> None:
        single = _candidate_style()
        single_rule = single["style_policy"]["style_core"]["voice"][0]
        single_rule["strength"] = "preferred"
        single_blockers = validate_style_policy(single)
        self.assertTrue(
            any("style_preferred_core_requires_two_reference_sources" in value
                for value in single_blockers)
        )
        self.assertTrue(
            any("style_preferred_core_requires_two_reference_formats" in value
                for value in single_blockers)
        )

        same_format = _candidate_style()
        same_rule = same_format["style_policy"]["style_core"]["voice"][0]
        same_rule["strength"] = "preferred"
        _append_source_evidence(
            same_format,
            source_id="source-two",
            evidence_id="evidence-two",
            contexts=_dimensions(formats=["medical_article"]),
        )
        same_rule["evidence_refs"].append("evidence-two")
        same_blockers = validate_style_policy(same_format)
        self.assertFalse(
            any("style_preferred_core_requires_two_reference_sources" in value
                for value in same_blockers)
        )
        self.assertTrue(
            any("style_preferred_core_requires_two_reference_formats" in value
                for value in same_blockers)
        )

        cross_format = _candidate_style()
        cross_rule = cross_format["style_policy"]["style_core"]["voice"][0]
        cross_rule["strength"] = "preferred"
        _append_source_evidence(
            cross_format,
            source_id="source-two",
            evidence_id="evidence-two",
            contexts=_dimensions(formats=["guide"]),
        )
        cross_rule["evidence_refs"].append("evidence-two")
        cross_format["style_policy"]["style_core"]["anti_patterns"][0][
            "evidence_refs"
        ] = ["evidence-one", "evidence-two"]
        self.assertEqual([], validate_style_policy(cross_format))

    def test_overlay_rule_requires_context_compatible_evidence(self) -> None:
        author_overlay = _candidate_style()
        author_overlay["style_policy"]["format_overlays"][0]["applies_to"] = (
            _dimensions(authors=["doctor-one"])
        )
        self.assertTrue(
            any("style_overlay_rule_evidence_context_mismatch" in value
                for value in validate_style_policy(author_overlay))
        )

        author_overlay["style_policy"]["sources"][0]["contexts"]["authors"] = [
            "doctor-one"
        ]
        self.assertEqual([], validate_style_policy(author_overlay))

        general_feedback = _candidate_style()
        overlay_rule = general_feedback["style_policy"]["format_overlays"][0][
            "blocks"
        ]["article_patterns"][0]
        _append_source_evidence(
            general_feedback,
            source_id="source-feedback",
            evidence_id="evidence-feedback",
            source_type="user_feedback",
        )
        overlay_rule["origin"] = "user_feedback"
        overlay_rule["evidence_refs"] = ["evidence-feedback"]
        self.assertEqual([], validate_style_policy(general_feedback))

    def test_overlay_dimensions_require_all_closed_fields(self) -> None:
        missing = _candidate_style()
        del missing["style_policy"]["format_overlays"][0]["applies_to"][
            "authors"
        ]
        self.assertTrue(
            any("style_field_missing" in value
                for value in validate_style_policy(missing))
        )

        empty = _candidate_style()
        empty["style_policy"]["format_overlays"][0]["applies_to"] = (
            _dimensions()
        )
        self.assertTrue(
            any("style_overlay_dimensions_empty" in value
                for value in validate_style_policy(empty))
        )

        unknown = _candidate_style()
        unknown["style_policy"]["sources"][0]["contexts"]["segment"] = [
            "enterprise"
        ]
        self.assertTrue(
            any("style_field_unknown" in value
                for value in validate_style_policy(unknown))
        )

    def test_compiler_selects_core_and_only_matching_overlay(self) -> None:
        active = activate_style_policy(
            _candidate_style(),
            approved_by="maxim",
            approved_at="2026-08-25T12:00:00+00:00",
            approval_ref="conversation:style-approval-1",
        )
        compiled = compile_style_instruction_pack(
            active,
            {"family": "article", "content_format": "medical_article"},
            source_profile_ref="inputs/style-policy.yaml",
            source_profile_file_sha256="0" * 64,
        )
        self.assertEqual(["medical-article"], compiled["selected_overlay_ids"])
        article_rule_ids = {
            item["rule_id"] for item in compiled["blocks"]["article_patterns"]
        }
        self.assertEqual({"rule-medical-flow"}, article_rule_ids)
        self.assertEqual(
            {"rule-answer-first"},
            {item["rule_id"] for item in compiled["blocks"]["voice"]},
        )
        recommendations = compiled["editorial_recommendation_policy"]
        self.assertEqual("advisory_only", recommendations["enforcement"])
        self.assertTrue(recommendations["calibration"]["during_style_selection"])
        self.assertFalse(
            recommendations["calibration"]["automatic_profile_activation"]
        )
        self.assertTrue(
            recommendations["non_blocking_guarantees"][
                "no_release_block_from_unapplied_recommendation"
            ]
        )
        self.assertTrue(
            recommendations["non_blocking_guarantees"]["no_minimum_list_quota"]
        )
        self.assertTrue(
            recommendations["non_blocking_guarantees"][
                "no_paragraph_length_target"
            ]
        )
        self.assertEqual(
            [],
            validate_compiled_style_instruction_pack(
                compiled,
                active,
                {"family": "article", "content_format": "medical_article"},
            ),
        )

        general = compile_style_instruction_pack(
            active,
            {"family": "article", "content_format": "guide"},
            source_profile_ref="inputs/style-policy.yaml",
            source_profile_file_sha256="0" * 64,
        )
        self.assertEqual([], general["selected_overlay_ids"])
        self.assertEqual(
            {"rule-general-flow"},
            {item["rule_id"] for item in general["blocks"]["article_patterns"]},
        )

    def test_overlay_dimensions_are_or_within_and_and_across(self) -> None:
        candidate = _candidate_style()
        candidate["style_policy"]["format_overlays"][0]["applies_to"] = (
            _dimensions(
                formats=["medical_article", "clinical_guide"],
                audiences=["doctor", "nurse"],
            )
        )
        candidate["style_policy"]["sources"][0]["contexts"]["formats"] = [
            "medical_article"
        ]
        candidate["style_policy"]["sources"][0]["contexts"]["audiences"] = [
            "doctor"
        ]
        active = activate_style_policy(
            candidate,
            approved_by="maxim",
            approved_at="2026-08-25T12:00:00+00:00",
            approval_ref="conversation:style-approval-dimensions",
        )

        format_only = compile_style_instruction_pack(
            active,
            {"content_format": "medical_article"},
            source_profile_ref="inputs/style-policy.yaml",
            source_profile_file_sha256="0" * 64,
        )
        self.assertEqual([], format_only["selected_overlay_ids"])

        both = compile_style_instruction_pack(
            active,
            {"content_format": "clinical_guide", "audience": "doctor"},
            source_profile_ref="inputs/style-policy.yaml",
            source_profile_file_sha256="0" * 64,
        )
        self.assertEqual(["medical-article"], both["selected_overlay_ids"])
        self.assertEqual(
            {
                "formats": ["clinical_guide"],
                "channels": [],
                "platforms": [],
                "audiences": ["doctor"],
                "authors": [],
            },
            both["request_dimensions"],
        )

    def test_overlay_replacements_are_same_block_and_conflict_safe(self) -> None:
        wrong_block = _candidate_style()
        overlay_rule = wrong_block["style_policy"]["format_overlays"][0][
            "blocks"
        ].pop("article_patterns")[0]
        wrong_block["style_policy"]["format_overlays"][0]["blocks"] = {
            "paragraph_patterns": [overlay_rule]
        }
        self.assertTrue(
            any("style_overlay_replacement_not_core_same_block" in value
                for value in validate_style_policy(wrong_block))
        )

        conflict = _candidate_style()
        conflict["style_policy"]["format_overlays"].append({
            "overlay_id": "medical-channel",
            "label": "Медицинский канал",
            "applies_to": _dimensions(formats=["medical_article"]),
            "blocks": {
                "article_patterns": [
                    _rule(
                        "rule-medical-channel-flow",
                        "evidence-one",
                        "Уточняйте границы формулировки в каждом смысловом блоке.",
                        replaces=["rule-general-flow"],
                    )
                ]
            },
        })
        self.assertTrue(
            any("style_overlay_static_replacement_conflict" in value
                for value in validate_style_policy(conflict))
        )

        disjoint = deepcopy(conflict)
        disjoint["style_policy"]["format_overlays"][1]["applies_to"] = (
            _dimensions(formats=["guide"])
        )
        disjoint["style_policy"]["format_overlays"][1]["blocks"][
            "article_patterns"
        ][0]["evidence_refs"] = ["evidence-guide"]
        _append_source_evidence(
            disjoint,
            source_id="source-guide",
            evidence_id="evidence-guide",
            contexts=_dimensions(formats=["guide"]),
        )
        self.assertEqual([], validate_style_policy(disjoint))

    def test_explicit_activation_allows_first_persisted_transition(self) -> None:
        neutral = empty_style_policy("ru")
        direct = activate_style_policy(
            _candidate_style(),
            approved_by="maxim",
            approved_at="2026-08-25T12:00:00+00:00",
            approval_ref="conversation:style-approval-1",
        )
        direct["profile_version"] = 2
        self.assertEqual([], validate_style_transition(neutral, direct))

    def test_snapshot_binding_requires_local_exact_source(self) -> None:
        candidate = _candidate_style()
        with tempfile.TemporaryDirectory() as directory:
            pack_root = Path(directory)
            self.assertIn(
                "style_source_snapshot_missing:source-one",
                validate_style_source_snapshots(candidate, pack_root),
            )
            source_path = pack_root / "training/style-sources/source-one.md"
            source_path.parent.mkdir(parents=True, exist_ok=True)
            excerpt = candidate["style_policy"]["evidence"][0]["excerpt"]
            _write_utf8_exact(source_path, "Референс компании\n\n" + excerpt)
            self.assertEqual(
                [],
                validate_style_source_snapshots(candidate, pack_root),
            )
            _write_utf8_exact(source_path, "Другой текст")
            self.assertIn(
                "style_source_snapshot_hash_mismatch:source-one",
                validate_style_source_snapshots(candidate, pack_root),
            )

        external = _candidate_style()
        external["style_policy"]["sources"][0]["source_ref"] = (
            "https://example.com/reference"
        )
        with tempfile.TemporaryDirectory() as directory:
            self.assertIn(
                "style_source_ref_outside_training_snapshots:source-one",
                validate_style_source_snapshots(external, directory),
            )

    def test_consented_style_change_activates_and_rolls_back_as_one_profile(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Demo")
            candidate = _candidate_style()
            excerpt = candidate["style_policy"]["evidence"][0]["excerpt"]
            source_path = (
                root
                / "project-pack"
                / candidate["style_policy"]["sources"][0]["source_ref"]
            )
            source_path.parent.mkdir(parents=True, exist_ok=True)
            _write_utf8_exact(source_path, "Референс компании\n\n" + excerpt)
            refresh_project_manifest(root)
            proposal, intake_ref, training_review = _prepare_style_learning(
                root,
                candidate["style_policy"],
                {
                    "subjective_change": True,
                    "example": "Ответ появляется раньше объяснения.",
                },
            )
            applied = apply_project_correction(
                root,
                proposal,
                True,
                "none",
                consent_actor="maxim",
                consent_at="2026-08-25T12:00:00+00:00",
                consent_receipt="conversation:approve-style-v2",
                learning_intake_ref=intake_ref,
                training_review_receipt=training_review,
            )
            self.assertEqual("applied", applied["status"])
            active = load_project_pack(root)["style_profiles"]["default"]
            self.assertEqual("active", active["status"])
            self.assertEqual(2, active["profile_version"])
            self.assertEqual("maxim", active["activation"]["approved_by"])

            rolled_back = rollback_project_correction(
                root,
                proposal["proposal_id"],
                consent_actor="maxim",
                consent_at="2026-08-25T12:05:00+00:00",
                consent_receipt="conversation:rollback-style-v2",
                rerun_scope="none",
            )
            self.assertEqual("rolled_back", rolled_back["status"])
            restored = load_project_pack(root)["style_profiles"]["default"]
            self.assertEqual("neutral", restored["status"])
            self.assertEqual(3, restored["profile_version"])
            self.assertIsNone(restored["activation"])

    def test_style_change_rebinds_existing_run_to_new_compiled_pack(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Demo")
            knowledge_source = root / "product-knowledge.md"
            knowledge_source.write_text(
                "Команда объясняет сложный продукт через задачу читателя и пример.",
                encoding="utf-8",
            )
            index_knowledge_sources(root, [{
                "path": str(knowledge_source),
                "source_id": "complex-product-method",
                "title": "Метод объяснения сложного продукта",
                "source_scope": "team",
                "tags": ["сложный продукт", "объяснение"],
            }])
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Как объяснить сложный продукт",
                "content_format": "medical_article",
            }
            run_root = Path(
                create_run_pack(
                    root,
                    "material-before-training",
                    request,
                    build_route_plan(request, project_root=root),
                )["run_root"]
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])
            previous_knowledge_context = read_data(
                run_root / "inputs/knowledge-retrieval-context.json"
            )
            self.assertTrue(previous_knowledge_context["chunks"])
            identity_ledger_bytes = (
                run_root / "inputs/execution-identities.json"
            ).read_bytes()
            source_manifest_bytes = (
                run_root / "inputs/source-input-manifest.json"
            ).read_bytes()

            candidate = _candidate_style()
            excerpt = candidate["style_policy"]["evidence"][0]["excerpt"]
            source_path = (
                root
                / "project-pack"
                / candidate["style_policy"]["sources"][0]["source_ref"]
            )
            source_path.parent.mkdir(parents=True, exist_ok=True)
            _write_utf8_exact(source_path, "Референс компании\n\n" + excerpt)
            refresh_project_manifest(root)
            proposal, intake_ref, training_review = _prepare_style_learning(
                root,
                candidate["style_policy"],
                {"subjective_change": True, "example": "Новый стиль."},
            )
            apply_project_correction(
                root,
                proposal,
                True,
                "downstream",
                consent_actor="maxim",
                consent_at="2026-08-25T12:00:00+00:00",
                consent_receipt="conversation:approve-style-rebind",
                run_roots=[run_root],
                learning_intake_ref=intake_ref,
                training_review_receipt=training_review,
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])
            instructions = read_data(run_root / "inputs/style-instructions.json")
            self.assertEqual("applied", instructions["application_status"])
            self.assertEqual(["medical-article"], instructions["selected_overlay_ids"])
            history = run_root / "inputs/project-pack-history" / proposal["proposal_id"]
            self.assertTrue((history / "style-policy.yaml").is_file())
            self.assertTrue((history / "style-instructions.json").is_file())
            self.assertEqual(
                previous_knowledge_context,
                read_data(history / "knowledge-retrieval-context.json"),
            )
            self.assertTrue((history / "knowledge-index.json").is_file())

            binding = read_data(run_root / "inputs/project-pack-binding.json")
            context_binding = read_data(run_root / "inputs/context-binding.json")
            status = read_data(run_root / "status.yaml")
            manifest = read_data(run_root / "inputs/project-pack-manifest.json")
            knowledge_context = read_data(
                run_root / binding["knowledge_retrieval_context_ref"]
            )
            knowledge_index_path = run_root / binding[
                "knowledge_index_snapshot_ref"
            ]
            self.assertEqual(
                manifest["pack_sha256"],
                knowledge_context["project_pack_sha256"],
            )
            self.assertEqual(
                binding["knowledge_context_sha256"],
                knowledge_context["context_sha256"],
            )
            self.assertEqual(
                binding["knowledge_index_sha256"],
                knowledge_context["index_sha256"],
            )
            self.assertEqual(
                binding["knowledge_index_snapshot_sha256"],
                sha256_file(knowledge_index_path),
            )
            for field in (
                "knowledge_retrieval_context_ref",
                "knowledge_retrieval_context_sha256",
                "knowledge_index_sha256",
                "knowledge_context_sha256",
            ):
                self.assertEqual(binding[field], context_binding[field])
            for field in (
                "knowledge_retrieval_context_sha256",
                "knowledge_index_sha256",
                "knowledge_context_sha256",
            ):
                self.assertEqual(binding[field], status[field])
            self.assertEqual(
                identity_ledger_bytes,
                (run_root / "inputs/execution-identities.json").read_bytes(),
            )
            self.assertEqual(
                source_manifest_bytes,
                (run_root / "inputs/source-input-manifest.json").read_bytes(),
            )
            self.assertEqual(
                read_data(run_root / "inputs/execution-identities.json")[
                    "ledger_sha256"
                ],
                status["execution_identity_ledger_sha256"],
            )

    def test_legacy_style_is_archived_and_replaced_inactive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Demo")
            legacy = {
                "schema_version": 1,
                "profile_version": 1,
                "status": "neutral",
                "language": "ru",
                "register": {"seo_rule": "put keyword in H2"},
                "desired_traits": ["concise"],
                "forbidden_patterns": [],
                "structure_preferences": {"minimum_words": 5000},
                "good_examples": [],
                "bad_examples": ["invented"],
                "training_sources": [],
            }
            legacy_path = root / "project-pack/profiles/style/default.yaml"
            write_yaml(legacy_path, legacy)
            legacy_bytes = legacy_path.read_bytes()
            refresh_project_manifest(root)
            loaded = load_project_pack(root)
            migrated = loaded["style_profiles"]["default"]
            self.assertEqual(2, migrated["schema_version"])
            self.assertEqual("inactive", migrated["status"])
            self.assertEqual([], validate_style_policy(migrated))
            archives = list(
                (root / "project-pack/changes").glob(
                    "migration-*-retired-style-v1-default.yaml"
                )
            )
            self.assertEqual(1, len(archives))
            archive = read_data(archives[0])
            self.assertFalse(archive["active"])
            self.assertEqual(legacy, archive["legacy_profile"])
            source_snapshot = root / "project-pack" / archive[
                "legacy_source_snapshot_ref"
            ]
            self.assertEqual(legacy_bytes, source_snapshot.read_bytes())

    def test_project_run_binds_and_verifies_compiled_style(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Demo")
            candidate = _candidate_style()
            excerpt = candidate["style_policy"]["evidence"][0]["excerpt"]
            source_text = "Референс компании\n\n" + excerpt
            # This checkpoint exercises production's native text writer. Match
            # its platform bytes instead of assuming either LF or CRLF.
            candidate["style_policy"]["sources"][0]["content_sha256"] = sha256_bytes(
                source_text.replace("\n", os.linesep).encode("utf-8")
            )
            active = activate_style_policy(
                candidate,
                approved_by="maxim",
                approved_at="2026-08-25T12:00:00+00:00",
                approval_ref="conversation:style-approval-1",
            )
            active["profile_version"] = 2
            previous = load_project_pack(root)["style_profiles"]["default"]
            apply_project_profile_checkpoint(
                root,
                target_file="profiles/style/default.yaml",
                previous_profile=previous,
                next_profile=active,
                source_ref="style-training:test-approval",
                change_artifacts={
                    "training/style-sources/source-one.md": source_text,
                },
            )
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Как объяснить сложный продукт",
                "content_format": "medical_article",
            }
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "material-one", request, plan)
            run_root = Path(created["run_root"])
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])
            binding = read_data(run_root / "inputs/context-binding.json")
            self.assertEqual(
                "inputs/style-policy.yaml",
                binding["style_policy_snapshot_ref"],
            )
            instructions = read_data(run_root / "inputs/style-instructions.json")
            self.assertEqual("applied", instructions["application_status"])
            self.assertEqual(
                ["medical-article"],
                instructions["selected_overlay_ids"],
            )

            instructions["selected_overlay_ids"] = []
            write_json(run_root / "inputs/style-instructions.json", instructions)
            blockers = verify_run_integrity(run_root)["blockers"]
            self.assertIn("style_instruction_pack_file_hash_mismatch", blockers)

    def test_conflicting_style_rebind_preflight_is_atomic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Demo")
            candidate = _candidate_style()
            conflicting_overlay = deepcopy(
                candidate["style_policy"]["format_overlays"][0]
            )
            conflicting_overlay["overlay_id"] = "medical-channel"
            conflicting_overlay["label"] = "Медицинский канал"
            conflicting_rule = conflicting_overlay["blocks"][
                "article_patterns"
            ][0]
            conflicting_rule["rule_id"] = "rule-medical-channel-flow"
            conflicting_rule["instruction"] = (
                "Уточняйте границы формулировки в каждом смысловом блоке."
            )
            conflicting_overlay["applies_to"] = _dimensions(formats=["guide"])
            _append_source_evidence(
                candidate,
                source_id="source-guide",
                evidence_id="evidence-guide",
                contexts=_dimensions(formats=["guide"]),
            )
            conflicting_rule["evidence_refs"] = ["evidence-guide"]
            candidate["style_policy"]["format_overlays"].append(
                conflicting_overlay
            )
            self.assertEqual([], validate_style_policy(candidate))

            excerpt = candidate["style_policy"]["evidence"][0]["excerpt"]
            source_path = (
                root
                / "project-pack"
                / candidate["style_policy"]["sources"][0]["source_ref"]
            )
            source_path.parent.mkdir(parents=True, exist_ok=True)
            _write_utf8_exact(source_path, "Референс компании\n\n" + excerpt)
            guide_evidence = next(
                item
                for item in candidate["style_policy"]["evidence"]
                if item["evidence_id"] == "evidence-guide"
            )
            guide_source_path = (
                root
                / "project-pack"
                / "training/style-sources/source-guide.md"
            )
            _write_utf8_exact(
                guide_source_path,
                "Источник source-guide\n\n" + guide_evidence["excerpt"],
            )
            refresh_project_manifest(root)

            request = {
                "family": "article",
                "operation": "create",
                "topic": "Как объяснить сложный продукт",
                "content_format": ["medical_article", "guide"],
            }
            run_root = Path(
                create_run_pack(
                    root,
                    "material-conflicting-style",
                    request,
                    build_route_plan(request, project_root=root),
                )["run_root"]
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

            proposal, intake_ref, training_review = _prepare_style_learning(
                root,
                candidate["style_policy"],
                {"subjective_change": True, "example": "Конфликтный стиль."},
            )
            guarded_paths = (
                root / "project-pack/profiles/style/default.yaml",
                root / "project-pack/manifest.json",
                run_root / "inputs/project-pack-binding.json",
                run_root / "status.yaml",
            )
            bytes_before = {
                path: path.read_bytes()
                for path in guarded_paths
            }

            with self.assertRaisesRegex(ValueError, "overlay conflict"):
                apply_project_correction(
                    root,
                    proposal,
                    True,
                    "downstream",
                    consent_actor="maxim",
                    consent_at="2026-08-25T12:00:00+00:00",
                    consent_receipt="conversation:reject-conflicting-style",
                    run_roots=[run_root],
                    learning_intake_ref=intake_ref,
                    training_review_receipt=training_review,
                )

            for path, expected_bytes in bytes_before.items():
                self.assertEqual(expected_bytes, path.read_bytes(), str(path))
            self.assertFalse(
                (root / "project-pack/changes" / proposal["proposal_id"]).exists()
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

    def test_existing_style_binding_history_is_rejected_before_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Demo")
            candidate = _candidate_style()
            excerpt = candidate["style_policy"]["evidence"][0]["excerpt"]
            source_path = (
                root
                / "project-pack"
                / candidate["style_policy"]["sources"][0]["source_ref"]
            )
            source_path.parent.mkdir(parents=True, exist_ok=True)
            _write_utf8_exact(source_path, "Референс компании\n\n" + excerpt)
            refresh_project_manifest(root)

            request = {
                "family": "article",
                "operation": "create",
                "topic": "Как объяснить сложный продукт",
                "content_format": "medical_article",
            }
            run_root = Path(
                create_run_pack(
                    root,
                    "material-existing-style-history",
                    request,
                    build_route_plan(request, project_root=root),
                )["run_root"]
            )
            proposal, intake_ref, training_review = _prepare_style_learning(
                root,
                candidate["style_policy"],
                {"subjective_change": True, "example": "Новый стиль."},
            )
            history_root = (
                run_root
                / "inputs/project-pack-history"
                / proposal["proposal_id"]
            )
            history_root.mkdir(parents=True)
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])

            guarded_paths = (
                root / "project-pack/profiles/style/default.yaml",
                root / "project-pack/manifest.json",
                run_root / "inputs/project-pack-binding.json",
                run_root / "status.yaml",
            )
            bytes_before = {path: path.read_bytes() for path in guarded_paths}

            with self.assertRaisesRegex(
                FileExistsError,
                "binding history already exists",
            ):
                apply_project_correction(
                    root,
                    proposal,
                    True,
                    "downstream",
                    consent_actor="maxim",
                    consent_at="2026-08-25T12:00:00+00:00",
                    consent_receipt="conversation:style-history-preflight",
                    run_roots=[run_root],
                    learning_intake_ref=intake_ref,
                    training_review_receipt=training_review,
                )

            for path, expected_bytes in bytes_before.items():
                self.assertEqual(expected_bytes, path.read_bytes(), str(path))
            self.assertFalse(
                (root / "project-pack/changes" / proposal["proposal_id"]).exists()
            )
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])


if __name__ == "__main__":
    unittest.main()
