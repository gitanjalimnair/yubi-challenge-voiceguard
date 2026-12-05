"""Audits ONE conversation: validate -> normalize -> run all rules -> decide."""
from __future__ import annotations

import hashlib
import json

from pydantic import ValidationError

from .models import AuditResult, Conversation, Decision, ProcessingError, Violation
from .normalize import PreparedConversation
from .policy import Policy, default_policy
from .rules import RULES


def _hash(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8", "surrogatepass"))
        h.update(b"\x00")
    return h.hexdigest()[:20]


def decide(violations: list[Violation], policy: Policy) -> Decision:
    """Decision = the strictest decision implied by any violation (monotone)."""
    decision = Decision.PASS
    for v in violations:
        d = policy.severity_to_decision[v.severity]
        if d.rank > decision.rank:
            decision = d
    return decision


def audit_conversation(conv: Conversation, policy: Policy | None = None) -> AuditResult:
    policy = policy or default_policy()
    missing = set(policy.rules) ^ set(RULES)
    if missing:
        raise RuntimeError(f"policy and rule registry disagree on: {sorted(missing)}")

    prepared = PreparedConversation(conv)
    violations: list[Violation] = []
    for rule_id, check in RULES.items():
        evidence = check(prepared, policy)
        if evidence:
            violations.append(Violation(
                rule_id=rule_id,
                severity=policy.severity(rule_id),
                description=policy.rules[rule_id]["description"],
                evidence=evidence,
            ))

    decision = decide(violations, policy)
    max_sev = max((v.severity for v in violations), key=lambda s: s.rank, default=None)
    # Canonical form of the VALIDATED input: key order / whitespace in the raw
    # JSON do not change the id, but any change in content or policy does.
    # Turns are sorted so the same call delivered in a different order gets the same id.
    dump = conv.model_dump(mode="json")
    dump["turns"].sort(key=lambda t: (t["seq"], t["speaker"], t["text"]))
    canonical = json.dumps(dump, sort_keys=True, ensure_ascii=False)
    return AuditResult(
        audit_id=_hash(policy.version, canonical),
        conversation_id=conv.conversation_id,
        policy_version=policy.version,
        decision=decision,
        max_severity=max_sev,
        violations=violations,
    )


def audit_raw(line: str, line_number: int, policy: Policy | None = None) -> AuditResult | ProcessingError:
    """Audit one raw JSON line. NEVER raises: any failure becomes an error record."""
    policy = policy or default_policy()
    conv_id = None
    try:
        data = json.loads(line)
        if isinstance(data, dict):  # keep the id for the error record if we can find one
            conv_id = next((data[k] for k in ("conversation_id", "id", "call_id")
                            if isinstance(data.get(k), str)), None)
        conv = Conversation.model_validate(data)
        return audit_conversation(conv, policy)
    except ValidationError as exc:
        etype = "ValidationError"
        msg = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        etype = type(exc).__name__
        msg = str(exc).splitlines()[0][:300] if str(exc) else etype
    except Exception as exc:  # noqa: BLE001 - isolation is the whole point here
        etype = "InternalError:" + type(exc).__name__
        msg = str(exc)[:300]
    return ProcessingError(
        audit_id=_hash(policy.version, "error", line),
        line_number=line_number,
        conversation_id=conv_id,
        policy_version=policy.version,
        error_type=etype,
        message=msg,
    )