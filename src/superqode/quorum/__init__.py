"""SuperQode Quorum: zero-harness native-CLI peer review + SuperGauge verification loop."""

from .adapters import DetectedCLI, detect_native_clis, has_model_diversity, invoke_native_cli
from .author import ProposedFile, TestProposal, approve_proposal, author_blind_tests
from .ballot import Ballot, BlockingIssue, QuorumDecision, evaluate_quorum, parse_ballot_from_text
from .engine import QuorumRunResult, capture_git_diff, run_quorum_review, run_quorum_verify
from .scaffold import DoctorCheck, run_doctor, scaffold_qa_stack
from .spec import QuorumSpec, load_quorum_spec, render_starter_quorum_yaml

__all__ = [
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
]
