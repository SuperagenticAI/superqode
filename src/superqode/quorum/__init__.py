"""SuperQode Quorum: zero-harness native-CLI peer review + SuperGauge verification loop."""

from .adapters import (
    BLOCKED_API_KEY_ENV_VARS,
    DetectedCLI,
    detect_exposed_api_keys,
    detect_native_clis,
    has_model_diversity,
    invoke_native_cli,
    subscription_only_env,
)
from .author import ProposedFile, TestProposal, approve_proposal, author_blind_tests
from .ballot import Ballot, BlockingIssue, QuorumDecision, evaluate_quorum, parse_ballot_from_text
from .engine import QuorumRunResult, capture_git_diff, run_quorum_review, run_quorum_verify
from .scaffold import DoctorCheck, run_doctor, scaffold_qa_stack
from .spec import QuorumSpec, load_quorum_spec, render_starter_quorum_yaml

__all__ = [
    "BLOCKED_API_KEY_ENV_VARS",
    "Ballot",
    "BlockingIssue",
    "DetectedCLI",
    "DoctorCheck",
    "ProposedFile",
    "QuorumDecision",
    "QuorumRunResult",
    "QuorumSpec",
    "TestProposal",
    "approve_proposal",
    "author_blind_tests",
    "capture_git_diff",
    "detect_exposed_api_keys",
    "detect_native_clis",
    "evaluate_quorum",
    "has_model_diversity",
    "invoke_native_cli",
    "load_quorum_spec",
    "parse_ballot_from_text",
    "render_starter_quorum_yaml",
    "run_doctor",
    "run_quorum_review",
    "run_quorum_verify",
    "scaffold_qa_stack",
    "subscription_only_env",
]
