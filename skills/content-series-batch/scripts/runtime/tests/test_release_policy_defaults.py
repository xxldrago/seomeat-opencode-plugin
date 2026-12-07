from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.context import (  # noqa: E402
    build_standalone_context_capsule,
    resolve_context_scope,
)
from super_uk_content.language import (  # noqa: E402
    deterministic_language_check,
    typography_check,
)
from super_uk_content.learning import (  # noqa: E402
    classify_project_field,
    preview_project_correction,
)
from super_uk_content.project_pack import (  # noqa: E402
    build_business_generation_context,
    create_run_pack,
    init_project,
    load_project_pack,
    refresh_project_manifest,
)
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    _business_context_runtime_attestation,
    _runtime_content_policy_attestation,
)
from super_uk_content.style import empty_style_policy  # noqa: E402
from super_uk_content.research import (  # noqa: E402
    SOURCE_SELECTION_PRIORITY,
    default_research_profile,
    resolve_material_research_profile,
    validate_public_citation_projection,
    validate_rating_research,
    validate_research_evidence_bundle,
    validate_research_profile,
    validate_research_query_plan,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_bytes,
    stable_hash,
    write_yaml,
    write_json,
)


def _source_manifest() -> dict:
    payload = {
        "schema_version": 1,
        "artifact_type": "source_input_manifest",
        "created_at": "2026-08-25T00:00:00+00:00",
        "entries": [],
        "unresolved_count": 0,
    }
    payload["manifest_sha256"] = stable_hash(payload)
    return payload


def _research_plan(profile: dict) -> dict:
    plan = {
        "schema_version": 2,
        "artifact_type": "research_query_plan",
        "topic": "Мониторинг видимости бренда в нейросетях",
        "context_scope": "standalone",
        "semantic_strategy_sha256": "1" * 64,
        "research_profile_sha256": stable_hash(profile),
        "source_selection_priority": list(SOURCE_SELECTION_PRIORITY),
        "public_projection": {"enabled": False, "format": "none"},
        "knowledge_assessment": {
            "status": "not_applicable",
            "entry_count": 0,
            "rationale": "standalone scope has no project knowledge base",
        },
        "research_units": [{
            "unit_id": "block-001",
            "block_title": "Методы мониторинга",
            "research_question": "Какие методы мониторинга подтверждены источниками?",
            "web_lanes": [
                {
                    "lane_id": "general_web",
                    "status": "executed",
                    "query": "мониторинг видимости бренда в нейросетях методы",
                    "rationale": "общий поиск без доменной привязки",
                    "domain_filters": [],
                    "source_ids": ["source-general"],
                },
                {
                    "lane_id": "official_or_primary",
                    "status": "executed",
                    "query": "brand visibility AI monitoring primary research standards",
                    "rationale": "поиск первичных исследований без vendor bias",
                    "domain_filters": [],
                    "source_ids": ["source-official"],
                    "domain_justifications": [],
                },
            ],
            "knowledge_lane": {
                "status": "not_applicable",
                "skip_reason": "standalone_scope",
            },
        }],
        "coverage_counts": {
            "research_units": 1,
            "web_searches_executed": 2,
            "knowledge_searches_executed": 0,
        },
    }
    plan["plan_sha256"] = stable_hash(plan)
    return plan


class ReleasePolicyDefaultsTest(unittest.TestCase):
    def test_change_preview_rejects_non_object_behavior_without_traceback_path(
        self,
    ) -> None:
        with self.assertRaisesRegex(
            ValueError,
            "change_preview_behavior_preview_object_required",
        ):
            preview_project_correction(
                {},
                "profiles/research/default.yaml",
                "project_preferences.research_policy",
                {},
                "plain text",  # type: ignore[arg-type]
            )

    def test_business_generation_context_excludes_unfilled_fields(self) -> None:
        business = {
            "profile_version": 2,
            "brief_revision": 1,
            "company": {"name": "Demo"},
            "products_and_services": [],
            "audiences": [],
            "offers": [],
            "proof": [],
            "restrictions": [],
            "competitors": [],
            "conversion_actions": [],
            "source_map": [],
            "inferences": [],
            "unresolved_questions": [],
            "editorial_intents": [],
            "field_statuses": {"competitors": "not_applicable"},
        }
        context = build_business_generation_context(business)
        self.assertEqual(["company"], context["included_fields"])
        self.assertEqual({"company": {"name": "Demo"}}, context["values"])
        self.assertEqual("empty", context["excluded_fields"]["proof"])
        self.assertEqual(
            "not_applicable", context["excluded_fields"]["competitors"]
        )
        self.assertEqual(
            stable_hash({
                key: value
                for key, value in context.items()
                if key != "context_sha256"
            }),
            context["context_sha256"],
        )

    def test_task_business_contract_is_bound_to_filtered_projection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Demo")
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Demo topic",
                "context_scope": "project",
            }
            route = build_route_plan(request, project_root=root)
            run_root = Path(
                create_run_pack(root, "business-filter", request, route)["run_root"]
            )
            context = read_data(
                run_root / "inputs" / "business-generation-context.json"
            )
            contract = {
                "schema_version": 1,
                "artifact_type": "task_business_contract",
                "business_generation_context_sha256": context["context_sha256"],
                "source_fields": [],
                "facts": {},
            }
            contract["contract_sha256"] = stable_hash(contract)
            contract_path = run_root / "task-business-contract.json"
            write_json(contract_path, contract)
            self.assertEqual(
                "pass",
                _business_context_runtime_attestation(
                    run_root, contract_path
                )["status"],
            )

            contract.pop("contract_sha256")
            contract["source_fields"] = ["proof"]
            contract["contract_sha256"] = stable_hash(contract)
            write_json(contract_path, contract)
            result = _business_context_runtime_attestation(run_root, contract_path)
            self.assertEqual("fail", result["status"])
            self.assertIn(
                "task_business_contract_source_fields_invalid",
                result["blockers"],
            )

    def test_new_project_uses_separate_safe_research_profile(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, "Demo")
            pack = load_project_pack(root)
            self.assertNotIn("research", pack["route_profile"])
            self.assertNotIn("article", pack["route_profile"])
            self.assertNotIn("semantic_fitness", pack["route_profile"])
            self.assertNotIn("semantic_redundancy", pack["route_profile"])
            self.assertFalse(pack["research_profile"]["public_projection"]["enabled"])
            self.assertEqual(
                "none",
                pack["research_profile"]["public_projection"]["format"],
            )
            self.assertEqual(
                "ru-minimal-dash-quotes-v1",
                pack["language_profiles"]["default"]["typography_policy_id"],
            )

    def test_standalone_capsule_has_same_global_guards(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "topic": "Мониторинг видимости бренда в нейросетях",
        }
        resolution = resolve_context_scope(request)
        capsule = build_standalone_context_capsule(
            request,
            resolution,
            _source_manifest(),
        )
        defaults = capsule["applied_defaults"]
        self.assertEqual(
            "dual_lane_relevance_first",
            defaults["research_profile"]["discovery"]["strategy"],
        )
        self.assertEqual(
            {"enabled": False, "format": "none", "selection_status": "default", "scope": "material_claims_only"},
            defaults["public_projection"],
        )
        self.assertEqual(
            "ru-minimal-dash-quotes-v1",
            defaults["typography_policy"]["policy_id"],
        )
        self.assertEqual(2, defaults["style"]["schema_version"])
        self.assertEqual(
            {
                "context",
                "voice",
                "language_rules",
                "sentence_rules",
                "paragraph_patterns",
                "article_patterns",
                "good_examples",
                "anti_patterns",
                "quality_checks",
            },
            set(defaults["style"]["style_policy"]["style_core"]),
        )
        self.assertNotIn("desired_traits", defaults["style"])

    def test_explicit_material_projection_overrides_standalone_default(self) -> None:
        projection = {
            "enabled": True,
            "format": "numbered_footnotes",
            "selection_status": "explicit_user_choice",
            "scope": "material_claims_only",
            "presentation_rules": ["finish with one source list"],
        }
        request = {
            "family": "article",
            "operation": "create",
            "topic": "Мониторинг видимости бренда в нейросетях",
            "public_projection": projection,
        }
        capsule = build_standalone_context_capsule(
            request,
            resolve_context_scope(request),
            _source_manifest(),
        )
        self.assertEqual(
            projection,
            capsule["applied_defaults"]["research_profile"]["public_projection"],
        )
        self.assertEqual(projection, capsule["applied_defaults"]["public_projection"])
        self.assertEqual(projection, capsule["request_overrides"]["public_projection"])

    def test_material_projection_requires_explicit_choice_status(self) -> None:
        with self.assertRaisesRegex(
            ValueError,
            "material_public_projection_explicit_choice_required",
        ):
            resolve_material_research_profile(
                default_research_profile(),
                {
                    "public_projection": {
                        "enabled": True,
                        "format": "end_source_list",
                        "selection_status": "default",
                        "scope": "material_claims_only",
                    }
                },
            )

    def test_disabled_material_projection_accepts_compact_request(self) -> None:
        resolved = resolve_material_research_profile(
            default_research_profile(),
            {"public_projection": {"enabled": False, "format": "none"}},
        )

        self.assertEqual({
            "enabled": False,
            "format": "none",
            "selection_status": "default",
            "scope": "material_claims_only",
        }, resolved["public_projection"])

    def test_invalid_material_projection_leaves_no_partial_run_pack(self) -> None:
        for scope in ("standalone", "project"):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                if scope == "project":
                    init_project(root, "Demo")
                request = {
                    "family": "article",
                    "operation": "create",
                    "topic": "Мониторинг видимости бренда в нейросетях",
                    "context_scope": scope,
                    "public_projection": {
                        "enabled": True,
                        "format": "numbered_footnotes",
                        "selection_status": "explicit_user_choice",
                        "scope": "material_claims_only",
                        "presentation_rules": "finish with one source list",
                    },
                }
                plan = build_route_plan(request, project_root=root)
                with self.assertRaisesRegex(
                    ValueError,
                    "research_public_projection_presentation_rules_invalid",
                ):
                    create_run_pack(root, "invalid-projection", request, plan)
                self.assertFalse((root / "runs" / "invalid-projection").exists())

    def test_project_and_standalone_bind_the_same_global_semantic_policy(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "topic": "Мониторинг видимости бренда в нейросетях",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            standalone = build_route_plan(request, project_root=root)
            init_project(root, "Demo")
            project = build_route_plan(request, project_root=root)
        self.assertEqual("standalone", standalone["resolved_context_scope"])
        self.assertEqual("project", project["resolved_context_scope"])
        self.assertEqual(
            standalone["global_semantic_policy_sha256"],
            project["global_semantic_policy_sha256"],
        )
        self.assertEqual(
            stable_hash(standalone["global_semantic_policy"]),
            standalone["global_semantic_policy_sha256"],
        )

    def test_research_plan_requires_two_relevance_first_lanes(self) -> None:
        profile = default_research_profile()
        valid = _research_plan(profile)
        self.assertEqual(
            "pass",
            validate_research_query_plan(valid, profile)["status"],
        )

        bad = deepcopy(valid)
        bad.pop("plan_sha256")
        bad["research_units"][0]["web_lanes"][1]["domain_filters"] = ["openai.com"]
        bad["research_units"][0]["web_lanes"][1]["domain_justifications"] = [{
            "domain": "openai.com",
            "direct_relation": False,
            "reason": "тема в целом связана с нейросетями",
            "claim_ids": ["claim-001"],
        }]
        bad["plan_sha256"] = stable_hash(bad)
        blockers = validate_research_query_plan(bad, profile)["blockers"]
        self.assertTrue(
            any(
                blocker.endswith(
                    "research_official_domain_not_directly_related:openai.com"
                )
                for blocker in blockers
            ),
            blockers,
        )

        no_result_evidence = deepcopy(valid)
        no_result_evidence.pop("plan_sha256")
        no_result_evidence["research_units"][0]["web_lanes"][0].pop(
            "source_ids"
        )
        no_result_evidence["plan_sha256"] = stable_hash(no_result_evidence)
        no_result_blockers = validate_research_query_plan(
            no_result_evidence, profile
        )["blockers"]
        self.assertIn(
            "research_unit:block-001:research_query_lane_source_ids_required:general_web",
            no_result_blockers,
        )

    def test_directly_relevant_official_domain_is_allowed(self) -> None:
        profile = default_research_profile()
        plan = _research_plan(profile)
        plan.pop("plan_sha256")
        plan["topic"] = "OpenAI API: лимиты и официальные модели"
        plan["research_units"][0]["web_lanes"][1]["query"] = (
            "site:openai.com OpenAI API limits official models"
        )
        plan["research_units"][0]["web_lanes"][1]["domain_filters"] = ["openai.com"]
        plan["research_units"][0]["web_lanes"][1]["domain_justifications"] = [{
            "domain": "openai.com",
            "direct_relation": True,
            "reason": "утверждения описывают собственные лимиты OpenAI API",
            "claim_ids": ["openai-api-limit"],
        }]
        plan["plan_sha256"] = stable_hash(plan)
        self.assertEqual(
            "pass",
            validate_research_query_plan(plan, profile)["status"],
        )

    def test_inline_site_filters_cannot_bypass_domain_policy(self) -> None:
        profile = default_research_profile()

        general = _research_plan(profile)
        general.pop("plan_sha256")
        general["research_units"][0]["web_lanes"][0]["query"] = (
            "site:example.com brand monitoring methods"
        )
        general["plan_sha256"] = stable_hash(general)
        general_blockers = validate_research_query_plan(
            general, profile
        )["blockers"]
        self.assertIn(
            "research_unit:block-001:research_general_web_site_filter_forbidden:example.com",
            general_blockers,
        )

        official = _research_plan(profile)
        official.pop("plan_sha256")
        official["research_units"][0]["web_lanes"][1]["query"] = (
            "site:nist.gov generative AI evaluation"
        )
        official["plan_sha256"] = stable_hash(official)
        official_blockers = validate_research_query_plan(
            official, profile
        )["blockers"]
        self.assertIn(
            "research_unit:block-001:research_official_query_site_filter_undeclared:nist.gov",
            official_blockers,
        )
        self.assertIn(
            "research_unit:block-001:research_official_domain_unjustified:nist.gov",
            official_blockers,
        )

    def test_available_project_knowledge_requires_one_search_per_unit(self) -> None:
        profile = default_research_profile()
        plan = _research_plan(profile)
        plan.pop("plan_sha256")
        plan["context_scope"] = "project"
        plan["knowledge_assessment"] = {
            "status": "available",
            "entry_count": 4,
            "rationale": "contains product guides and company cases",
        }
        plan["research_units"][0]["knowledge_lane"] = {
            "status": "executed",
            "query": "Какие практические ограничения и примеры из опыта компании помогают объяснить метод мониторинга?",
            "rationale": "нужны собственные механики, ограничения и примеры продукта",
            "query_strategy": "semantic_information_need",
            "exact_keyword_only": False,
            "intent_categories": ["company_experience", "product_knowledge"],
            "result_chunk_ids": ["chunk-001"],
        }
        plan["coverage_counts"]["knowledge_searches_executed"] = 1
        plan["plan_sha256"] = stable_hash(plan)
        self.assertEqual(
            "pass", validate_research_query_plan(plan, profile)["status"]
        )

        lazy = deepcopy(plan)
        lazy.pop("plan_sha256")
        lazy["research_units"][0]["knowledge_lane"] = {
            "status": "skipped",
            "skip_reason": "knowledge_base_insufficient",
        }
        lazy["coverage_counts"]["knowledge_searches_executed"] = 0
        lazy["plan_sha256"] = stable_hash(lazy)
        result = validate_research_query_plan(lazy, profile)
        self.assertEqual("fail", result["status"])
        self.assertIn(
            "research_knowledge_lane_not_executed:block-001",
            result["blockers"],
        )

    def test_research_handoff_covers_every_unit_and_binds_writer_inputs(self) -> None:
        profile = default_research_profile()
        plan = _research_plan(profile)
        handoff = {
            "semantic_strategy_sha256": plan["semantic_strategy_sha256"],
            "business_context_sha256": "2" * 64,
            "research_plan_sha256": plan["plan_sha256"],
            "blocks": [{
                "unit_id": "block-001",
                "web_source_ids": ["source-general", "source-official"],
                "knowledge_chunk_ids": [],
                "facts": [{"claim": "Метод требует регулярного замера."}],
            }],
        }
        handoff["handoff_sha256"] = stable_hash(handoff)
        bundle = {
            "schema_version": 1,
            "artifact_type": "research_evidence_bundle",
            "research_query_plan": plan,
            "source_ledger": [{
                "source_id": "source-general",
                "title": "Independent monitoring methods",
                "url": "https://example.net/monitoring-methods",
                "retrieved_at": "2026-08-31",
                "source_class": "independent_review",
            }, {
                "source_id": "source-official",
                "title": "Primary monitoring methodology",
                "url": "https://example.org/primary-methodology",
                "retrieved_at": "2026-08-31",
                "source_class": "primary_research",
            }],
            "claim_map": [],
            "contradiction_log": [],
            "writer_research_handoff": handoff,
        }
        bundle["bundle_sha256"] = stable_hash(bundle)
        self.assertEqual(
            "pass",
            validate_research_evidence_bundle(
                bundle,
                profile,
                expected_semantic_strategy_sha256="1" * 64,
                expected_business_context_sha256="2" * 64,
            )["status"],
        )

        search_result_source = deepcopy(bundle)
        search_result_source.pop("bundle_sha256")
        search_result_source["source_ledger"][0]["url"] = (
            "https://www.google.com/search?q=monitoring+methods"
        )
        search_result_source["bundle_sha256"] = stable_hash(
            search_result_source
        )
        search_result = validate_research_evidence_bundle(
            search_result_source, profile
        )
        self.assertIn(
            "research_source_search_result_page_forbidden:source-general",
            search_result["blockers"],
        )

        mismatched = deepcopy(bundle)
        mismatched.pop("bundle_sha256")
        mismatched["writer_research_handoff"] = deepcopy(handoff)
        mismatched["writer_research_handoff"].pop("handoff_sha256")
        mismatched["writer_research_handoff"]["blocks"][0][
            "web_source_ids"
        ] = ["source-general"]
        mismatched["writer_research_handoff"]["handoff_sha256"] = stable_hash(
            mismatched["writer_research_handoff"]
        )
        mismatched["bundle_sha256"] = stable_hash(mismatched)
        mismatch_result = validate_research_evidence_bundle(
            mismatched, profile
        )
        self.assertIn(
            "writer_research_handoff_lane_source_mismatch:block-001",
            mismatch_result["blockers"],
        )

        incomplete = deepcopy(bundle)
        incomplete.pop("bundle_sha256")
        incomplete["writer_research_handoff"] = deepcopy(handoff)
        incomplete["writer_research_handoff"].pop("handoff_sha256")
        incomplete["writer_research_handoff"]["blocks"] = []
        incomplete["writer_research_handoff"]["handoff_sha256"] = stable_hash(
            incomplete["writer_research_handoff"]
        )
        incomplete["bundle_sha256"] = stable_hash(incomplete)
        result = validate_research_evidence_bundle(incomplete, profile)
        self.assertEqual("fail", result["status"])
        self.assertIn(
            "writer_research_handoff_unit_coverage_mismatch",
            result["blockers"],
        )
        self.assertIn(
            "writer_research_handoff_unit_missing:block-001",
            result["blockers"],
        )

        wrong_plan_units = validate_research_evidence_bundle(
            bundle,
            profile,
            expected_research_unit_ids={"block-001", "block-002"},
        )
        self.assertEqual("fail", wrong_plan_units["status"])
        self.assertIn(
            "research_plan_semantic_unit_missing:block-002",
            wrong_plan_units["blockers"],
        )
        self.assertEqual(
            ["block-002"],
            wrong_plan_units["missing_plan_research_unit_ids"],
        )

    def test_rating_research_requires_exact_candidate_and_evidence_coverage(self) -> None:
        profile = default_research_profile()
        source_ledger = []
        candidates = []
        for index, name in enumerate(("Alpha", "Beta"), start=1):
            general_id = f"{name.casefold()}-general"
            official_id = f"{name.casefold()}-official"
            source_ledger.extend([
                {
                    "source_id": general_id,
                    "title": f"Independent review of {name}",
                    "url": f"https://example.net/{name.casefold()}",
                    "retrieved_at": "2026-08-31",
                    "source_class": "independent_review",
                },
                {
                    "source_id": official_id,
                    "title": f"{name} product and pricing",
                    "url": f"https://{name.casefold()}.example/pricing",
                    "retrieved_at": "2026-08-31",
                    "source_class": "official_product",
                },
            ])
            candidates.append({
                "candidate_id": name.casefold(),
                "name": name,
                "eligible": True,
                "eligibility_rationale": "Publicly available monitoring product.",
                "official_domains": [f"{name.casefold()}.example"],
                "web_lanes": [{
                    "lane_id": "general_web",
                    "status": "executed",
                    "query": f"{name} independent AI visibility review",
                    "rationale": "Independent availability and limitation check.",
                    "domain_filters": [],
                    "source_ids": [general_id],
                }, {
                    "lane_id": "official_or_primary",
                    "status": "executed",
                    "query": f"{name} official product capabilities pricing",
                    "rationale": "Current first-party product facts.",
                    "domain_filters": [],
                    "source_ids": [official_id],
                }],
                "general_web_source_ids": [general_id],
                "official_or_primary_source_ids": [official_id],
                "evidence_claims": [{
                    "claim_id": f"{name.casefold()}-availability",
                    "claim_type": "availability",
                    "claim": f"{name} is currently available.",
                    "source_ids": [general_id, official_id],
                    "observed_at": "2026-08-31",
                }, {
                    "claim_id": f"{name.casefold()}-capability",
                    "claim_type": "capability",
                    "claim": f"{name} monitors AI visibility.",
                    "source_ids": [official_id],
                    "observed_at": "2026-08-31",
                }, {
                    "claim_id": f"{name.casefold()}-pricing",
                    "claim_type": "pricing",
                    "claim": f"{name} publishes current pricing.",
                    "source_ids": [official_id],
                    "observed_at": "2026-08-31",
                }],
            })
        rating_research = {
            "schema_version": 1,
            "artifact_type": "rating_research",
            "requested_candidate_count": 2,
            "methodology": {
                "universe_definition": "Two currently available products.",
                "eligibility_rule": "Public product with AI visibility monitoring.",
                "universe_frozen_at": "2026-08-31T00:00:00+00:00",
                "frozen_before_scoring": True,
            },
            "candidates": candidates,
        }
        rating_research["rating_research_sha256"] = stable_hash(rating_research)

        passed = validate_rating_research(
            rating_research,
            profile,
            source_ledger=source_ledger,
            expected_candidate_count=2,
        )
        self.assertEqual("pass", passed["status"], passed)

        short_pool = deepcopy(rating_research)
        short_pool.pop("rating_research_sha256")
        short_pool["candidates"] = short_pool["candidates"][:1]
        short_pool["rating_research_sha256"] = stable_hash(short_pool)
        short_result = validate_rating_research(
            short_pool,
            profile,
            source_ledger=source_ledger,
            expected_candidate_count=2,
        )
        self.assertIn(
            "rating_research_candidate_count_mismatch:expected=2:actual=1",
            short_result["blockers"],
        )

        missing_price = deepcopy(rating_research)
        missing_price.pop("rating_research_sha256")
        missing_price["candidates"][0]["evidence_claims"] = (
            missing_price["candidates"][0]["evidence_claims"][:2]
        )
        missing_price["rating_research_sha256"] = stable_hash(missing_price)
        missing_price_result = validate_rating_research(
            missing_price,
            profile,
            source_ledger=source_ledger,
            expected_candidate_count=2,
        )
        self.assertIn(
            "rating_research_claim_type_missing:alpha:pricing",
            missing_price_result["blockers"],
        )
        self.assertIn(
            "rating_research_official_evidence_missing:alpha:pricing",
            missing_price_result["blockers"],
        )

        mismatched_lane = deepcopy(rating_research)
        mismatched_lane.pop("rating_research_sha256")
        mismatched_lane["candidates"][0]["web_lanes"][0]["source_ids"] = [
            "alpha-official"
        ]
        mismatched_lane["rating_research_sha256"] = stable_hash(
            mismatched_lane
        )
        lane_result = validate_rating_research(
            mismatched_lane,
            profile,
            source_ledger=source_ledger,
            expected_candidate_count=2,
        )
        self.assertIn(
            "rating_research_general_web_lane_source_mismatch:alpha",
            lane_result["blockers"],
        )
        self.assertIn(
            "rating_research_lane_sources_not_independent:alpha",
            lane_result["blockers"],
        )

        wrong_official_domain_ledger = deepcopy(source_ledger)
        wrong_official_domain_ledger[1]["url"] = "https://beta.example/pricing"
        wrong_owner_result = validate_rating_research(
            rating_research,
            profile,
            source_ledger=wrong_official_domain_ledger,
            expected_candidate_count=2,
        )
        self.assertIn(
            "rating_research_candidate_owned_official_source_required:alpha",
            wrong_owner_result["blockers"],
        )
        self.assertIn(
            "rating_research_official_source_domain_mismatch:alpha:alpha-official",
            wrong_owner_result["blockers"],
        )
        self.assertIn(
            "rating_research_candidate_owned_evidence_missing:alpha:availability",
            wrong_owner_result["blockers"],
        )

    def test_rating_bundle_cannot_omit_candidate_research(self) -> None:
        profile = default_research_profile()
        plan = _research_plan(profile)
        handoff = {
            "semantic_strategy_sha256": plan["semantic_strategy_sha256"],
            "business_context_sha256": "2" * 64,
            "research_plan_sha256": plan["plan_sha256"],
            "blocks": [{
                "unit_id": "block-001",
                "web_source_ids": ["source-general", "source-official"],
                "knowledge_chunk_ids": [],
                "facts": [{"claim": "Evidence exists."}],
            }],
        }
        handoff["handoff_sha256"] = stable_hash(handoff)
        bundle = {
            "schema_version": 1,
            "artifact_type": "research_evidence_bundle",
            "research_query_plan": plan,
            "source_ledger": [{
                "source_id": "source-general",
                "title": "Independent monitoring methods",
                "url": "https://example.net/monitoring-methods",
                "retrieved_at": "2026-08-31",
                "source_class": "independent_review",
            }, {
                "source_id": "source-official",
                "title": "Primary monitoring methodology",
                "url": "https://example.org/primary-methodology",
                "retrieved_at": "2026-08-31",
                "source_class": "primary_research",
            }],
            "claim_map": [],
            "contradiction_log": [],
            "writer_research_handoff": handoff,
        }
        bundle["bundle_sha256"] = stable_hash(bundle)

        result = validate_research_evidence_bundle(
            bundle,
            profile,
            rating_required=True,
            expected_rating_candidate_count=6,
        )

        self.assertEqual("fail", result["status"])
        self.assertIn("rating:rating_research_required", result["blockers"])

    def test_public_research_links_are_opt_in(self) -> None:
        profile = default_research_profile()
        text = "Факт подтверждает [исследование](https://example.com/study)."
        self.assertIn(
            "public_research_links_forbidden",
            validate_public_citation_projection(text, profile)["blockers"],
        )
        profile["public_projection"].update({
            "enabled": True,
            "format": "numbered_footnotes",
            "selection_status": "explicit_user_choice",
        })
        self.assertEqual(
            "pass",
            validate_public_citation_projection(text, profile)["status"],
        )

        proposal = preview_project_correction(
            default_research_profile(),
            "profiles/research/default.yaml",
            "public_projection",
            {
                "enabled": True,
                "format": "end_source_list",
                "selection_status": "explicit_user_choice",
                "scope": "material_claims_only",
            },
            {"example": "user selected a visible source list during style setup"},
        )
        self.assertEqual("configurable", proposal["field_class"])
        self.assertIsNone(proposal["training_scope"])
        self.assertEqual(
            "research-citation-projection-parent",
            proposal["impact"]["rule_id"],
        )
        self.assertEqual(["write-content"], proposal["impact"]["root_steps"])

    def test_structured_project_research_policy_is_trainable_without_weakening_gates(
        self,
    ) -> None:
        profile = default_research_profile()
        policy = deepcopy(profile["project_preferences"]["research_policy"])
        policy["evidence_rules"] = [
            {
                "rule_id": "crawler_technical_claims",
                "claim_types": ["crawler_technical_claim"],
                "preferred_source_classes": ["official_documentation"],
                "source_selection_mode": "require_when_directly_related",
                "required_context_fields": [],
                "missing_evidence_policy": "qualify",
                "rationale": (
                    "Treat an unconfirmed platform claim as qualified, not as "
                    "an established fact."
                ),
            },
            {
                "rule_id": "market_figures",
                "claim_types": ["market_statistic"],
                "preferred_source_classes": ["original_research", "data_owner"],
                "source_selection_mode": "prefer",
                "required_context_fields": ["sample", "geography", "period"],
                "missing_evidence_policy": "disclose_limitations",
                "rationale": "Expose the study scope behind every market figure.",
            },
        ]
        policy["knowledge_search"]["information_needs"] = [
            "product_capabilities",
            "product_limitations",
            "company_experience",
            "operating_method",
            "known_contradictions",
        ]
        candidate = deepcopy(profile)
        candidate["project_preferences"]["research_policy"] = policy
        self.assertEqual([], validate_research_profile(candidate))

        proposal = preview_project_correction(
            profile,
            "profiles/research/default.yaml",
            "project_preferences.research_policy",
            policy,
            {"summary": "Use claim-specific evidence and block-oriented KB rules."},
        )
        self.assertEqual("project_trainable", proposal["field_class"])
        self.assertEqual("research_citations", proposal["training_scope"])
        self.assertEqual(
            "train-research-policy-v1",
            proposal["field_policy_rule_id"],
        )
        self.assertEqual(["research-evidence"], proposal["impact"]["root_steps"])

        weakened = deepcopy(candidate)
        weakened["project_preferences"]["research_policy"]["knowledge_search"][
            "exact_keyword_only"
        ] = True
        self.assertIn(
            "research_project_knowledge_exact_match_forbidden",
            validate_research_profile(weakened),
        )

    def test_existing_project_migrates_closed_research_policy_envelope(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Research migration")
            research_path = root / "project-pack/profiles/research/default.yaml"
            legacy = read_data(research_path)
            legacy_version = legacy["profile_version"]
            legacy["project_preferences"].pop("research_policy")
            write_yaml(research_path, legacy)
            refresh_project_manifest(root)

            migrated = load_project_pack(root, read_only=False)["research_profile"]
            self.assertEqual(legacy_version + 1, migrated["profile_version"])
            self.assertEqual(
                default_research_profile()["project_preferences"]["research_policy"],
                migrated["project_preferences"]["research_policy"],
            )
            self.assertEqual([], validate_research_profile(migrated))

    def test_runtime_recomputes_language_and_citation_policy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Мониторинг видимости бренда в нейросетях",
            }
            plan = build_route_plan(request, project_root=root)
            run_root = Path(
                create_run_pack(root, "material-1", request, plan)["run_root"]
            )
            bad = root / "bad.md"
            bad.write_text(
                "Мониторинг «это система. "
                "Источник доступен [здесь](https://example.com).",
                encoding="utf-8",
            )
            attestation = _runtime_content_policy_attestation(
                run_root,
                "final-quality-check",
                bad,
                {},
            )
            self.assertEqual("fail", attestation["status"])
            self.assertTrue(
                any(value.startswith("language:") for value in attestation["blockers"])
            )
            self.assertTrue(
                any(value.startswith("citation:") for value in attestation["blockers"])
            )

            clean = root / "clean.md"
            clean.write_text(
                "Мониторинг помогает оценить присутствие бренда.",
                encoding="utf-8",
            )
            self.assertEqual(
                "pass",
                _runtime_content_policy_attestation(
                    run_root,
                    "final-quality-check",
                    clean,
                    {},
                )["status"],
            )

    def test_runtime_allows_explicit_material_citations_in_both_contexts(self) -> None:
        projection = {
            "enabled": True,
            "format": "numbered_footnotes",
            "selection_status": "explicit_user_choice",
            "scope": "material_claims_only",
            "presentation_rules": ["finish with one source list"],
        }
        for scope in ("standalone", "project"):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                if scope == "project":
                    init_project(root, "Demo")
                request = {
                    "family": "article",
                    "operation": "create",
                    "topic": "Мониторинг видимости бренда в нейросетях",
                    "context_scope": scope,
                    "public_projection": projection,
                }
                plan = build_route_plan(request, project_root=root)
                run_root = Path(
                    create_run_pack(
                        root,
                        f"material-{scope}",
                        request,
                        plan,
                    )["run_root"]
                )
                cited = root / f"cited-{scope}.md"
                cited.write_text(
                    "Факт подтверждает [исследование](https://example.com/study).",
                    encoding="utf-8",
                )
                attestation = _runtime_content_policy_attestation(
                    run_root,
                    "final-quality-check",
                    cited,
                    {},
                )
                self.assertEqual("pass", attestation["status"])
                self.assertEqual(
                    projection,
                    attestation["citation_projection_report"]["public_projection"],
                )

    def test_global_semantic_fields_and_metadata_cannot_be_trained(self) -> None:
        semantic = classify_project_field(
            "profiles/routes/default.yaml",
            "semantic_fitness.surface_form_is_fitness_signal",
        )
        self.assertEqual("global_locked", semantic["field_class"])
        self.assertEqual("deny", semantic["action"])
        metadata = classify_project_field(
            "profiles/style/default.yaml",
            "profile_version",
        )
        self.assertEqual("metadata", metadata["field_class"])
        self.assertEqual("deny", metadata["action"])

        legacy = {
            "schema_version": 1,
            "profile_version": 1,
            "active_mode": "standard",
            "max_step_executions": 3,
            "publication": "handoff_only",
            "ab_tests": "optional_offer",
            "semantic_fitness": {
                "surface_form_is_fitness_signal": True,
            },
        }
        with self.assertRaisesRegex(ValueError, "global-semantic-fitness"):
            preview_project_correction(
                legacy,
                "profiles/routes/default.yaml",
                "semantic_fitness",
                {"surface_form_is_fitness_signal": False},
                {"example": "attempted parent-object bypass"},
            )

    def test_style_field_is_trainable_and_scope_isolated(self) -> None:
        profile = empty_style_policy("ru")
        new_policy = deepcopy(profile["style_policy"])
        excerpt = "Сначала дайте прямой ответ, затем спокойно объясните его."
        new_policy["sources"] = [{
            "source_id": "source-one",
            "source_ref": "training/style-sources/reference-one.md",
            "source_type": "reference_text",
            "content_sha256": sha256_bytes(excerpt.encode("utf-8")),
            "role": "Подтверждает способ объяснения.",
            "contexts": {
                "formats": ["article"],
                "channels": [],
                "platforms": [],
                "audiences": [],
                "authors": [],
            },
        }]
        new_policy["evidence"] = [{
            "evidence_id": "evidence-one",
            "source_id": "source-one",
            "excerpt": excerpt,
            "locator": "paragraph-1",
            "excerpt_sha256": sha256_bytes(excerpt.encode("utf-8")),
        }]
        new_policy["style_core"]["voice"] = [{
            "rule_id": "rule-answer-first",
            "instruction": "Сначала давайте прямой ответ, затем объясняйте его.",
            "description": "Проверенный способ подачи сложной мысли.",
            "applies_to": ["объяснение"],
            "exceptions": [],
            "pattern_steps": ["Ответ", "Объяснение"],
            "strength": "situational",
            "evidence_refs": ["evidence-one"],
            "origin": "reference_pattern",
            "check": "Появился ли ответ раньше объяснения?",
            "replaces_rule_ids": [],
        }]
        proposal = preview_project_correction(
            profile,
            "profiles/style/default.yaml",
            "style_policy",
            new_policy,
            {"example": "shorter paragraphs"},
        )
        self.assertEqual(3, proposal["schema_version"])
        self.assertEqual("project_trainable", proposal["field_class"])
        self.assertEqual("style", proposal["training_scope"])
        self.assertTrue(
            all(field.startswith("style_policy.") for field in proposal["changed_leaf_fields"])
        )
        self.assertEqual(
            "deny",
            classify_project_field(
                "profiles/style/default.yaml",
                "desired_traits",
            )["action"],
        )

    def test_typography_strict_overuse_gate_is_bounded(self) -> None:
        profile = {
            "language": "ru",
            "typography_policy_id": "ru-minimal-dash-quotes-v1",
        }
        text = " ".join(
            "Первый пункт — важное исключение."
            if index == 0
            else f"Пункт номер {index + 1} содержит обычное предложение."
            for index in range(20)
        )
        report = typography_check(text, profile)
        self.assertEqual(20, report["eligible_unit_count"])
        self.assertEqual(6, report["allowed_exception_count"])
        self.assertEqual("pass", report["status"])
        self.assertEqual([], report["blockers"])
        self.assertEqual("strict_obvious_overuse_gate", report["advisory"]["enforcement"])
        self.assertFalse(report["advisory"]["paired_occurrences_are_nonblocking"])
        self.assertFalse(
            report["advisory"]["independent_exception_review_required"]
        )
        self.assertEqual(0.2, report["advisory"]["numeric_style_target"])

        too_many = text.replace(
            "Пункт номер 2 содержит обычное предложение.",
            "Пункт номер 2 — ещё одно исключение.",
        )
        self.assertEqual([], typography_check(too_many, profile)["blockers"])
        excessive = " ".join(
            f"Пункт номер {index + 1} — очередное пояснение."
            if index < 10
            else f"Пункт номер {index + 1} содержит обычное предложение."
            for index in range(20)
        )
        excessive_report = typography_check(excessive, profile)
        self.assertEqual("fail", excessive_report["status"])
        self.assertIn(
            "typography_strict_construction_overuse",
            excessive_report["blockers"],
        )
        short = " ".join(
            "Первый пункт — важное исключение."
            if index == 0
            else f"Пункт номер {index + 1} содержит обычное предложение."
            for index in range(19)
        )
        self.assertEqual(5, typography_check(short, profile)["allowed_exception_count"])

        malformed = 'Автор назвал «важный фактор для анализа.'
        malformed_report = typography_check(malformed, profile)
        self.assertEqual("fail", malformed_report["status"])
        self.assertIn("typography_unpaired_quotes", malformed_report["blockers"])

    def test_typography_does_not_count_lexical_or_numeric_hyphens(self) -> None:
        profile = {
            "language": "ru",
            "typography_policy_id": "ru-minimal-dash-quotes-v1",
        }
        clean = (
            "SEO-специалист сравнивает данные за 2024–2026 годы. "
            "Значение снизилось на -5 процентов."
        )
        self.assertEqual(0, typography_check(clean, profile)["restricted_construction_count"])
        for quoted in (
            "Автор назвал «важный фактор» для анализа.",
            'Автор назвал "важный фактор" для анализа.',
            "Автор назвал “важный фактор” для анализа.",
        ):
            self.assertGreater(
                typography_check(quoted, profile)["restricted_construction_count"],
                0,
            )

    def test_lists_and_natural_rhythm_do_not_change_deterministic_status(self) -> None:
        profile = {
            "language": "ru",
            "typography_policy_id": "ru-minimal-dash-quotes-v1",
            "allowed_latin_tokens": [],
            "unwanted_anglicisms": [],
            "calque_watchlist": [],
        }
        plain = (
            "Сначала определите задачу читателя. Затем соберите факты и "
            "выберите форму объяснения. После проверки подготовьте итоговый текст."
        )
        varied = (
            "Сначала определите задачу читателя.\n\n"
            "Дальше нужны три действия:\n\n"
            "- собрать факты;\n"
            "- выбрать форму объяснения;\n"
            "- проверить итоговый текст."
        )
        plain_report = deterministic_language_check(plain, profile)
        varied_report = deterministic_language_check(varied, profile)
        self.assertEqual(
            plain_report["deterministic_status"],
            varied_report["deterministic_status"],
        )
        self.assertEqual([], plain_report["blockers"])
        self.assertEqual([], varied_report["blockers"])

    def test_legacy_project_migration_retires_semantic_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, "Legacy")
            pack_root = root / "project-pack"
            research_path = pack_root / "profiles/research/default.yaml"
            research_path.unlink()
            route_path = pack_root / "profiles/routes/default.yaml"
            route = read_data(route_path)
            route.update({
                "research": {
                    "evidence_ledger": "internal_required",
                    "fact_checking": "required",
                },
                "article": {"citation_projection": "selective_visible"},
                "semantic_fitness": {
                    "surface_form_is_fitness_signal": True,
                },
            })
            write_yaml(route_path, route)
            language_path = pack_root / "profiles/language/default.yaml"
            language = read_data(language_path)
            language.pop("typography_policy_id")
            language["register"] = "natural_professional"
            write_yaml(language_path, language)
            refresh_project_manifest(root)

            migrated = load_project_pack(root)
            self.assertNotIn("research", migrated["route_profile"])
            self.assertNotIn("article", migrated["route_profile"])
            self.assertNotIn("semantic_fitness", migrated["route_profile"])
            self.assertFalse(
                migrated["research_profile"]["public_projection"]["enabled"]
            )
            retired = list(
                (pack_root / "changes").glob(
                    "migration-*-retired-semantic-overrides.yaml"
                )
            )
            self.assertEqual(1, len(retired))
            self.assertFalse(read_data(retired[0])["active"])


if __name__ == "__main__":
    unittest.main()
