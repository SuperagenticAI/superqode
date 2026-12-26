"""One-time candidate-bound release signatures, independent of client labels."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from superqode.workorders.models import WorkOrderStatus
from superqode.workorders.store import _require_factory_verification
from .runtime import _pinned_plan, factory_store, validate_factory_order
from .verification import prepare_verified_candidate
from .snapshot import canonical, digest
from superqode.gauge.signing import (
    embed_signature,
    release_record,
    signing_bytes,
    verify_p256,
    verify_record,
)

MESSAGE_FORMAT = "supergauge-aqr-signing-bytes"

DOMAIN = "superqode.factory.delivery-authorization/1"
DEFAULT_GAUGE_POLICY = {"level": "L2", "require_ship": True}


def gauge_policy(plan):
    policy = plan.snapshot.payload["definition"]["governance"].get("release_gauge") or {}
    return {**DEFAULT_GAUGE_POLICY, **policy, "require_ship": True}


def gauge_evidence(order, plan, candidate, verification_id):
    """The SuperGauge record for this verification, checked against the release profile."""
    from superqode.gauge import highest_level, record_factory_digest, release_check

    policy = gauge_policy(plan)
    artifact = next(
        (
            a
            for a in reversed(order.artifacts)
            if a.kind == "factory_quality_record"
            and a.metadata.get("verification_artifact_id") == verification_id
        ),
        None,
    )
    record = None
    problems = []
    if artifact is not None:
        if artifact.digest != digest(artifact.content):
            problems.append("SuperGauge record digest changed")
        else:
            record = json.loads(artifact.content)
            from .protection import provenance, WORKER_BOUNDARY

            assurance = record.get("assurance", {})
            integrity = assurance.get("integrity") or {}
            worker_boundary = integrity.get("worker_boundary") or (
                assurance.get("evaluator_provenance") or {}
            ).get("worker_boundary")
            if assurance.get("evaluator_independent") and (
                worker_boundary != WORKER_BOUNDARY or not provenance(order)["evaluators_hidden"]
            ):
                problems.append(
                    "Factory worker boundary evidence is missing; prepare a fresh isolated trial"
                )
    problems.extend(
        release_check(
            record,
            level=policy["level"],
            require_ship=policy["require_ship"],
            factory_digest=plan.snapshot.digest,
            candidate_id=candidate.artifact_id if candidate else "",
            candidate_digest=candidate.digest if candidate else "",
        )
    )
    decision = (record or {}).get("decision") or {}
    subject = (record or {}).get("subject") or {}
    bound_factory_digest = record_factory_digest(record)
    return {
        "artifact": artifact,
        "summary": {
            "record_id": (record or {}).get("record_id"),
            "record_digest": artifact.digest if artifact else None,
            "verdict": decision.get("verdict", "missing"),
            "reasons": decision.get("reasons", []),
            "required_level": policy["level"],
            "require_ship": policy["require_ship"],
            "highest_level": highest_level(record) if record else None,
            "binding": {
                "factory_digest": bound_factory_digest,
                "candidate_id": (subject.get("candidate") or {}).get("id"),
                "candidate_digest": (subject.get("candidate") or {}).get("digest"),
                "harness_digest": subject.get("harness_digest"),
            },
            "bound_to_current": record is not None
            and bound_factory_digest == plan.snapshot.digest
            and candidate is not None
            and str((subject.get("candidate") or {}).get("digest") or "").removeprefix("sha256:")
            == str(candidate.digest).removeprefix("sha256:"),
            "problems": problems,
        },
        "problems": problems,
    }


def release_context(order):
    from .maintenance import assert_enabled

    assert_enabled(order.repository)
    plan = _pinned_plan(order)
    policy = plan.snapshot.payload["definition"]["governance"].get("release_authority")
    if not policy:
        raise ValueError("Configure pinned release_authority keys before approving delivery")
    receipt = order.metadata.get("factory_verification", {})
    candidate = next(
        (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"), None
    )
    if candidate is None:
        raise ValueError("Prepare the verified factory candidate before approval")
    _require_factory_verification(order, candidate.artifact_id)
    evidence = next(a for a in order.artifacts if a.artifact_id == receipt["artifact_id"])
    gauge = gauge_evidence(order, plan, candidate, evidence.artifact_id)
    if gauge["problems"]:
        raise ValueError("SuperGauge blocks release: " + "; ".join(gauge["problems"][:6]))
    context = {
        "domain": DOMAIN,
        "action": "apply-verified-change",
        "repository": order.repository,
        "work_order_id": order.work_order_id,
        "factory_digest": plan.snapshot.digest,
        "candidate_id": candidate.artifact_id,
        "candidate_digest": candidate.digest,
        "candidate_tree": candidate.metadata["candidate_tree"],
        "target_tree": candidate.metadata["target_tree"],
        "expected_tree": candidate.metadata["expected_tree"],
        "verification_id": evidence.artifact_id,
        "verification_digest": evidence.digest,
        "gauge_record_id": gauge["summary"]["record_id"],
        "gauge_record_digest": gauge["artifact"].digest,
    }
    # The trusted release service supplies this path, never the worker snapshot.
    if "SUPERQODE_ACCEPTANCE_DIR" in os.environ:
        from superqode.gauge.acceptance import certificate_digest

        directory = os.environ["SUPERQODE_ACCEPTANCE_DIR"]
        if not Path(directory).is_absolute():
            raise ValueError("Independent acceptance requires an absolute directory")
        context["acceptance_digest"] = certificate_digest(
            Path(directory), json.loads(gauge["artifact"].content), "sg/software-factory"
        )
    return policy, context


def release_status(reference, *, root="."):
    """What the release decision needs, without changing anything.

    ``ready_for_signature`` never approves a release: a pinned human signer must
    still sign the exact candidate.
    """
    from .maintenance import assert_enabled

    store = factory_store(root, read_only=True)
    order = store.get(reference)
    blockers = []
    plan = None
    try:
        assert_enabled(order.repository)
    except ValueError as exc:
        blockers.append(str(exc))
    try:
        plan = _pinned_plan(order)
    except (ValueError, OSError) as exc:
        blockers.append(str(exc))
    authority = (
        plan.snapshot.payload["definition"]["governance"].get("release_authority") if plan else None
    )
    if plan and not authority:
        blockers.append("Configure pinned release_authority keys before approving delivery")
    candidate = next(
        (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"), None
    )
    receipt = order.metadata.get("factory_verification", {})
    if candidate is None:
        blockers.append("No candidate yet: finish the workflow tasks and run verification")
    state = receipt.get("state", "missing")
    if state != "passed":
        blockers.append(
            "Protected verification has not passed for this candidate"
            if state != "missing"
            else "Protected verification has not run"
        )
    elif (
        candidate is not None
        and receipt.get("binding", {}).get("candidate_id") != candidate.artifact_id
    ):
        blockers.append("Verification is stale: the candidate changed after it ran")
    gauge = None
    if plan is not None:
        gauge = gauge_evidence(order, plan, candidate, receipt.get("artifact_id", ""))
        blockers.extend(p for p in gauge["problems"] if p not in blockers)
    release = order.metadata.get("factory_release", {})
    return {
        "format": "superqode.factory-release-status/1",
        "run": order.work_order_id,
        "status": order.status.value,
        "verification": state,
        "candidate": {
            "id": candidate.artifact_id if candidate else None,
            "digest": candidate.digest if candidate else None,
        },
        "gauge": gauge["summary"] if gauge else None,
        "signers": sorted((authority or {}).get("keys", {})),
        "blockers": blockers,
        "ready_for_signature": not blockers,
        "human_required": True,
        "authorized": bool(release.get("signature"))
        and bool(order.decision)
        and order.decision.verdict == "accepted",
        "applied": order.status == WorkOrderStatus.MERGED,
        "signed_record": bool(release.get("record")),
    }


def _gauge_record(order, payload):
    """The unsigned SuperGauge record a release challenge was issued for."""
    artifact = next(
        (
            a
            for a in reversed(order.artifacts)
            if a.kind == "factory_quality_record" and a.digest == payload.get("gauge_record_digest")
        ),
        None,
    )
    if artifact is None or artifact.digest != digest(artifact.content):
        raise ValueError("SuperGauge record for this release challenge is missing or changed")
    return json.loads(artifact.content)


def authenticate(order, payload, signature, *, fresh=True):
    """Verify a release signature; return the actor and the signed record.

    Current challenges ask the signer to sign the canonical bytes of the final
    SuperGauge record, so the returned record carries a checker-verifiable
    ``decision.signature``. A challenge issued before that change was signed
    over the challenge payload itself; it still authorizes, and the signed
    record is None.
    """
    policy, expected = release_context(order)
    if any(payload.get(key) != value for key, value in expected.items()):
        raise ValueError("Release challenge no longer matches the verified candidate")
    if set(payload) != set(expected) | {"id", "key_id", "issued_at", "expires_at"}:
        raise ValueError("Release challenge has unsupported fields")
    issued, expires = payload.get("issued_at"), payload.get("expires_at")
    if (
        not isinstance(issued, (int, float))
        or not isinstance(expires, (int, float))
        or not 0 < expires - issued <= policy.get("challenge_ttl_seconds", 120)
        or (fresh and (issued > time.time() + 5 or expires < time.time()))
    ):
        raise ValueError("Release challenge expired or has invalid timing")
    signer = policy["keys"].get(payload.get("key_id"))
    if signer is None:
        raise ValueError("Release signer is not authorized by the pinned factory policy")
    try:
        raw_signature = base64.b64decode(signature, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("Release signature is invalid") from exc
    if len(raw_signature) > 128:
        raise ValueError("Release signature is invalid")
    actor = "p256:" + payload["key_id"]
    final = release_record(_gauge_record(order, payload), payload, signer["public_key"])
    if verify_p256(signing_bytes(final), raw_signature, signer["public_key"]):
        signed = embed_signature(final, raw_signature)
        errors = verify_record(signed, signer["public_key"])
        if errors:
            raise ValueError(
                "Release signature does not verify with the pinned checker: " + "; ".join(errors)
            )
        return actor, signed
    try:
        public = base64.b64decode(signer["public_key"], validate=True)
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
        key.verify(raw_signature, canonical(payload).encode(), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise ValueError("Release signature is invalid") from exc
    return actor, None


def verify_signature(order, payload, signature, *, fresh=True):
    return authenticate(order, payload, signature, fresh=fresh)[0]


def signed_record_for(order, artifact):
    """The signed release record for this verification record, if one exists."""
    if artifact is None:
        return None
    release = order.metadata.get("factory_release", {})
    record = release.get("record")
    if not record or release.get("payload", {}).get("gauge_record_digest") != artifact.digest:
        return None
    return record


def issue_challenge(reference, *, root=".", key_id):
    store = factory_store(root)
    order = store.get(reference)
    validate_factory_order(order, store=store)
    if not store.policy_decision(reference, phase="completion").allowed:
        raise ValueError("Factory budget or policy does not permit approval")
    if order.status != WorkOrderStatus.READY_TO_MERGE:
        prepare_verified_candidate(store, reference, actor="release-review")
        order = store.get(reference)
    policy, context = release_context(order)
    if key_id not in policy["keys"]:
        raise ValueError("Choose a signer declared in the pinned release authority")
    now = time.time()
    payload = {
        **context,
        "id": "release_" + uuid4().hex,
        "key_id": key_id,
        "issued_at": now,
        "expires_at": now + policy.get("challenge_ttl_seconds", 120),
    }
    store.issue_factory_release_challenge(reference, payload)
    record = release_record(
        _gauge_record(order, payload), payload, policy["keys"][key_id]["public_key"]
    )
    message = signing_bytes(record)
    return {
        "challenge": payload,
        "message": base64.b64encode(message).decode(),
        "message_digest": "sha256:" + hashlib.sha256(message).hexdigest(),
        "message_format": MESSAGE_FORMAT,
        "record": record,
    }


def authorize_release(reference, proof, *, root="."):
    store = factory_store(root)
    row = store.factory_release_challenge(proof.get("challenge_id", ""))
    if row["work_order_id"] != store.get(reference).work_order_id:
        raise ValueError("Release challenge belongs to another factory run")
    if not row["used"]:
        validate_factory_order(store.get(reference), store=store)
    return store.authorize_factory_release(
        reference, challenge_id=row["id"], signature=proof.get("signature", "")
    )


def require_authorization(order):
    from .maintenance import assert_enabled

    assert_enabled(order.repository)
    authorization = order.metadata.get("factory_release", {})
    recovering = order.status == WorkOrderStatus.MERGING
    if (
        not order.decision
        or order.decision.verdict != "accepted"
        or not authorization.get("payload")
        or not authorization.get("signature")
    ):
        raise ValueError("Factory release authorization requires a signed candidate approval")
    actor = verify_signature(
        order, authorization["payload"], authorization["signature"], fresh=not recovering
    )
    if order.decision.actor != actor:
        raise ValueError("Release decision does not match its authenticated signer")
    if (
        recovering
        and order.metadata.get("merge_intent", {}).get("authorization_id")
        != authorization["payload"]["id"]
    ):
        raise ValueError("Merge recovery does not match its persisted release authorization")
    return actor


def apply_approved(reference, *, root=".", candidate_id, candidate_digest):
    from superqode.workorders.integration import merge_integration

    store = factory_store(root)
    order = store.get(reference)
    authorization = order.metadata.get("factory_release", {}).get("payload", {})
    if (
        authorization.get("candidate_id") != candidate_id
        or authorization.get("candidate_digest") != candidate_digest
    ):
        raise ValueError("Inspected candidate does not match the authorized change")
    if order.status == WorkOrderStatus.MERGED:
        return order
    return merge_integration(
        store,
        reference,
        expected_candidate_id=candidate_id,
        expected_candidate_digest=candidate_digest,
    )
