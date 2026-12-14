"""Unit and regression tests for Phase 3B Evidence-Grounded Implicit Skill Hardening."""
import pytest

from matching_cv.app.schemas.implicit_skill_extraction import ImplicitEvidence, ImplicitEvidenceSnippet, ImplicitExtractedSkill
from matching_cv.app.schemas.skill_extraction import ExtractedSkill, ExtractionResult, ExtractionStats
from matching_cv.app.services.implicit_evidence_verifier import ImplicitEvidenceVerifier
from matching_cv.app.services.skill_postprocessor import skill_postprocessor


# Independent CV/JD evidence cases. Expected dispositions are part of the test, not a local audit file.
@pytest.mark.parametrize(("side", "label", "evidence", "decision", "reason"), [
    ("CV", "Release Automation", "Engineered automated release pipelines with automated rollback hooks and canary deployments.", "accepted", "reasonably inferred"),
    ("CV", "Incident Management", "Managed incidents, responded to outages and mitigated production incidents.", "accepted", "reasonably inferred"),
    ("CV", "Architecture", "Deployed a service.", "rejected", "generic"),
    ("JD", "Automation", "Maintain the CI jobs.", "rejected", "generic"),
    ("CV", "Stakeholder Management", "Implemented the scheduled delivery job and shipped patches.", "rejected", "project tasks"),
    ("CV", "Post-Mortem Analysis", "Participated in the on-call rotation and resolved production incidents.", "quarantined", "on-call"),
    ("CV", "Cloud Governance", "Standardized server configuration files and wrote automation playbooks.", "rejected", "configuration"),
    ("JD", "Cloud Cost Optimization", "Operate cloud infrastructure on AWS.", "rejected", "specialized claims"),
    ("JD", "Kubernetes Orchestration Internals", "Operate and maintain Kubernetes clusters on EKS.", "quarantined", "Kubernetes"),
    ("JD", "Video Transcoding", "Our video streaming platform serves customers. Build backend APIs.", "rejected", "video streaming"),
    ("CV", "Microservices Architecture Design", "Deployed and monitored microservices in production.", "rejected", "microservices"),
    ("CV", "PCI DSS Compliance", "Migrated a payment service and maintained checkout APIs.", "rejected", "standard"),
    ("CV", "Database Indexing", "Created indexes on database tables to speed up queries.", "accepted", "reasonably inferred"),
    ("JD", "Integration Testing", "Write integration tests for API endpoints.", "accepted", "reasonably inferred"),
    ("CV", "Code Coverage Analysis", "Raised line coverage to 85% by adding tests.", "rejected", "coverage"),
])
def test_regression_cases_matrix(side, label, evidence, decision, reason):
    candidate = ImplicitExtractedSkill(
        skill_id=skill_postprocessor.slugify_skill(label), label=label,
        category="Engineering Practice", basis="activity",
        evidences=[ImplicitEvidence(
            inferred_from_raw=evidence, snippets=[ImplicitEvidenceSnippet(text=evidence)],
            reasoning="Candidate may demonstrate " + label, llm_confidence_raw=0.85,
        )],
    )
    accepted, rejected, records = ImplicitEvidenceVerifier.verify_candidates([candidate], document_type=side)
    record, = records
    assert record.acceptance_decision == decision
    assert record.support_status == {
        "accepted": "supported", "quarantined": "plausible", "rejected": "unsupported",
    }[decision]
    assert record.is_accepted == (decision == "accepted")
    assert (len(accepted), len(rejected)) == ((1, 0) if decision == "accepted" else (0, 1))
    assert reason.casefold() in record.assessment_reason.casefold()


def test_compound_skill_decomposition_partial_support():
    """
    Test compound candidate: 'Incident Management & Post-Mortem Analysis'.
    Evidence supports Incident Management (on-call, outage triage), but NOT Post-Mortem Analysis.
    Should safely decompose: accept 'Incident Management', reject 'Post-Mortem Analysis'.
    """
    cand = ImplicitExtractedSkill(
        skill_id="incident-mgmt-post-mortem",
        label="Incident Management & Post-Mortem Analysis",
        category="Engineering Practice",
        basis="activity",
        evidences=[
            ImplicitEvidence(
                inferred_from_raw="Primary on-call engineer for tier-1 services, triaged outages and resolved production incidents.",
                snippets=[ImplicitEvidenceSnippet(text="Primary on-call engineer for tier-1 services, triaged outages and resolved production incidents.")],
                reasoning="Candidate resolved incidents and conducted incident management.",
                llm_confidence_raw=0.88,
            )
        ],
    )

    accepted, rejected, verifications = ImplicitEvidenceVerifier.verify_candidates([cand], document_type="CV")

    assert len(accepted) == 1
    assert len(rejected) == 0
    assert accepted[0].label == "Incident Management"
    assert accepted[0].skill_id == "incident-management"

    v = verifications[0]
    assert v.is_accepted is True
    assert v.proposed_label == "Incident Management"
    assert v.support_status == "supported"
    assert "decomposed" in v.assessment_reason.lower()
    assert "Post-Mortem Analysis" in str(v.original_evidence.get("decomposed_unsupported_parts"))


def test_protected_atomic_compound_skills_not_decomposed():
    """Verify established atomic phrases containing '&' or '/' are NEVER decomposed."""
    protected_labels = [
        "CI/CD",
        "Infrastructure as Code",
        "Site Reliability Engineering",
        "Identity & Access Management",
        "Search & Discovery",
    ]
    for label in protected_labels:
        decomposed = ImplicitEvidenceVerifier.decompose_compound_label(label)
        assert decomposed is None, f"Protected atomic skill '{label}' must not be decomposed"


def test_explicit_redundancy_variant_gating():
    """
    Phase 5: If candidate is a superficial variant of an explicit skill (e.g. 'Terraform proficiency'
    when 'Terraform' is explicit), it must be rejected as redundant.
    """
    explicit_mock = ExtractionResult(
        skills=[
            ExtractedSkill(
                skill_id="terraform",
                canonical_name="Terraform",
                surface_forms=["Terraform", "terraform"],
                category="Technology/Tool",
            )
        ],
        stats=ExtractionStats(total_mentions=0, unique_skills=1),
    )

    cand = ImplicitExtractedSkill(
        skill_id="terraform-proficiency",
        label="Terraform proficiency",
        category="Engineering Practice",
        basis="activity",
        evidences=[
            ImplicitEvidence(
                inferred_from_raw="Used Terraform to manage cloud infrastructure modules.",
                snippets=[ImplicitEvidenceSnippet(text="Used Terraform to manage cloud infrastructure modules.")],
                reasoning="Worked with Terraform, indicating Terraform proficiency.",
            )
        ],
    )

    accepted, rejected, verifications = ImplicitEvidenceVerifier.verify_candidates(
        [cand], explicit_result=explicit_mock, document_type="CV"
    )

    assert len(accepted) == 0
    assert len(rejected) == 1
    assert verifications[0].is_accepted is False
    assert verifications[0].support_status == "unsupported"
    assert "superficial variant" in verifications[0].assessment_reason.lower()


def test_distinct_implicit_competency_preserved_alongside_explicit():
    """
    Phase 5: Legitimate distinct competencies (e.g. 'Infrastructure Provisioning Automation'
    when 'Terraform' is explicit) must be preserved and accepted.
    """
    explicit_mock = ExtractionResult(
        skills=[
            ExtractedSkill(
                skill_id="terraform",
                canonical_name="Terraform",
                surface_forms=["Terraform", "terraform"],
                category="Technology/Tool",
            )
        ],
        stats=ExtractionStats(total_mentions=0, unique_skills=1),
    )

    cand = ImplicitExtractedSkill(
        skill_id="infra-provisioning-automation",
        label="Infrastructure Provisioning Automation",
        category="Engineering Practice",
        basis="activity",
        evidences=[
            ImplicitEvidence(
                inferred_from_raw="Built modular Terraform configurations automating staging and production VPC rollouts.",
                snippets=[ImplicitEvidenceSnippet(text="Built modular Terraform configurations automating staging and production VPC rollouts.")],
                reasoning="Candidate built automated provisioning pipelines using IaC.",
            )
        ],
    )

    accepted, rejected, verifications = ImplicitEvidenceVerifier.verify_candidates(
        [cand], explicit_result=explicit_mock, document_type="CV"
    )

    assert len(accepted) == 1
    assert len(rejected) == 0
    assert verifications[0].is_accepted is True
    assert verifications[0].support_status == "supported"


def test_3_state_entailment_contract():
    """Verify all required fields of Phase 4 3-state entailment model are populated."""
    cand = ImplicitExtractedSkill(
        skill_id="ci-rollback-automation",
        label="Release Automation",
        category="Engineering Practice",
        basis="activity",
        evidences=[
            ImplicitEvidence(
                inferred_from_raw="Engineered automated release pipelines with automated rollback hooks and canary deployments.",
                snippets=[ImplicitEvidenceSnippet(text="Engineered automated release pipelines with automated rollback hooks and canary deployments.", start=10, end=102)],
                reasoning="Automated release with rollback demonstrates release automation.",
                llm_confidence_raw=0.92,
            )
        ],
    )

    accepted, rejected, verifications = ImplicitEvidenceVerifier.verify_candidates([cand], document_type="CV")
    assert len(verifications) == 1
    v = verifications[0]

    assert v.skill_name == "Release Automation"
    assert v.document_type == "CV"
    assert "Engineered automated release" in v.source_evidence
    assert len(v.evidence_offsets) == 1
    assert v.evidence_offsets[0]["start"] == 10
    assert v.support_status == "supported"
    assert v.acceptance_decision == "accepted"
    assert v.confidence_raw == 0.92
    assert v.confidence_normalized == 0.85 or v.confidence_normalized == 0.90
    assert v.validator_version == "2.0.0"
