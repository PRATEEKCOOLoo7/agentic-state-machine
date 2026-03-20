"""Core state machine engine.

Agents propose transitions. The machine validates guards and
permissions, then either accepts or rejects. Every attempt
(accepted or rejected) is logged in an immutable audit trail.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from engine.states import State, AgentRole, Transition, Guard, SideEffect, TRANSITIONS

log = logging.getLogger(__name__)


@dataclass
class Entity:
    """A contact/lead/opportunity tracked by the state machine."""
    id: str
    state: State
    data: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""


@dataclass
class TransitionResult:
    accepted: bool
    entity_id: str
    transition_name: str
    from_state: State
    to_state: Optional[State]
    proposed_by: AgentRole
    guard_results: dict[str, bool] = field(default_factory=dict)
    rejection_reason: str = ""
    side_effects_fired: list[str] = field(default_factory=list)
    timestamp: str = ""


@dataclass
class AuditEntry:
    entity_id: str
    transition: str
    accepted: bool
    from_state: str
    to_state: str
    proposed_by: str
    reason: str
    timestamp: str


class StateMachine:
    """Revenue lifecycle state machine.
    
    Core API:
        create_entity(id, initial_state, data) → Entity
        propose(entity_id, transition_name, agent, context) → TransitionResult
        get_entity(id) → Entity
        get_history(entity_id) → list[AuditEntry]
    """

    def __init__(self, transitions: list[Transition] = None):
        self._transitions = {t.name: t for t in (transitions or TRANSITIONS)}
        self._entities: dict[str, Entity] = {}
        self._audit: list[AuditEntry] = []
        self._side_effect_log: list[dict] = []

    def create_entity(self, entity_id: str, initial_state: State,
                      data: dict[str, Any] = None) -> Entity:
        now = datetime.utcnow().isoformat()
        entity = Entity(
            id=entity_id, state=initial_state,
            data=data or {}, created_at=now, updated_at=now,
        )
        self._entities[entity_id] = entity
        log.info(f"entity created: {entity_id} state={initial_state.value}")
        return entity

    def get_entity(self, entity_id: str) -> Optional[Entity]:
        return self._entities.get(entity_id)

    def propose(self, entity_id: str, transition_name: str,
                proposed_by: AgentRole,
                context: dict[str, Any] = None) -> TransitionResult:
        """Propose a state transition for an entity.
        
        The machine evaluates:
        1. Does the entity exist?
        2. Is the entity in the correct source state?
        3. Is the agent authorized?
        4. Do all guard conditions pass?
        
        If all pass → transition executes, side effects fire.
        If any fail → transition rejected, reason logged.
        """
        now = datetime.utcnow().isoformat()
        context = context or {}

        entity = self._entities.get(entity_id)
        if not entity:
            return self._reject(entity_id, transition_name, State.CONTACT_RAW,
                                proposed_by, "entity_not_found", now)

        transition = self._transitions.get(transition_name)
        if not transition:
            return self._reject(entity_id, transition_name, entity.state,
                                proposed_by, f"unknown_transition: {transition_name}", now)

        # Check source state
        if entity.state != transition.source:
            return self._reject(
                entity_id, transition_name, entity.state, proposed_by,
                f"wrong_state: entity is {entity.state.value}, "
                f"transition requires {transition.source.value}", now,
            )

        # Check agent authorization
        if transition.allowed_agents and proposed_by not in transition.allowed_agents:
            return self._reject(
                entity_id, transition_name, entity.state, proposed_by,
                f"unauthorized: {proposed_by.value} not in {[a.value for a in transition.allowed_agents]}", now,
            )

        # Evaluate guards
        merged_ctx = {**entity.data, **context}
        guard_results = {}
        for guard in transition.guards:
            passed = guard.evaluate(merged_ctx)
            guard_results[f"{guard.field} {guard.operator} {guard.value}"] = passed
            if not passed:
                return self._reject(
                    entity_id, transition_name, entity.state, proposed_by,
                    f"guard_failed: {guard.field} {guard.operator} {guard.value} "
                    f"(actual: {merged_ctx.get(guard.field)})", now,
                    guard_results=guard_results,
                )

        # All checks passed — execute transition
        old_state = entity.state
        entity.state = transition.target
        entity.data.update(context)
        entity.updated_at = now

        # Fire side effects
        effects_fired = []
        for effect in transition.side_effects:
            self._fire_side_effect(entity_id, effect)
            effects_fired.append(f"{effect.action}:{effect.params}")

        # Audit log
        self._audit.append(AuditEntry(
            entity_id=entity_id, transition=transition_name,
            accepted=True, from_state=old_state.value,
            to_state=transition.target.value,
            proposed_by=proposed_by.value, reason="", timestamp=now,
        ))

        log.info(
            f"TRANSITION: {entity_id} {old_state.value} → {transition.target.value} "
            f"by {proposed_by.value} (guards: {len(guard_results)} passed)"
        )

        return TransitionResult(
            accepted=True, entity_id=entity_id,
            transition_name=transition_name,
            from_state=old_state, to_state=transition.target,
            proposed_by=proposed_by,
            guard_results=guard_results,
            side_effects_fired=effects_fired,
            timestamp=now,
        )

    def get_history(self, entity_id: str) -> list[AuditEntry]:
        return [a for a in self._audit if a.entity_id == entity_id]

    def get_available_transitions(self, entity_id: str) -> list[str]:
        """List transitions available from the entity's current state."""
        entity = self._entities.get(entity_id)
        if not entity:
            return []
        return [
            t.name for t in self._transitions.values()
            if t.source == entity.state
        ]

    def _reject(self, entity_id, transition_name, current_state,
                proposed_by, reason, timestamp,
                guard_results=None) -> TransitionResult:
        self._audit.append(AuditEntry(
            entity_id=entity_id, transition=transition_name,
            accepted=False, from_state=current_state.value,
            to_state="", proposed_by=proposed_by.value,
            reason=reason, timestamp=timestamp,
        ))
        log.warning(f"REJECTED: {entity_id} {transition_name} — {reason}")

        return TransitionResult(
            accepted=False, entity_id=entity_id,
            transition_name=transition_name,
            from_state=current_state, to_state=None,
            proposed_by=proposed_by,
            guard_results=guard_results or {},
            rejection_reason=reason,
            timestamp=timestamp,
        )

    def _fire_side_effect(self, entity_id: str, effect: SideEffect):
        """Execute a side effect. In production these would call
        external services (CRM API, agent bus, event stream)."""
        self._side_effect_log.append({
            "entity": entity_id,
            "action": effect.action,
            "params": effect.params,
            "ts": datetime.utcnow().isoformat(),
        })
        log.debug(f"side_effect: {effect.action} for {entity_id}")

    @property
    def stats(self) -> dict:
        accepted = sum(1 for a in self._audit if a.accepted)
        rejected = sum(1 for a in self._audit if not a.accepted)
        return {
            "entities": len(self._entities),
            "transitions_attempted": len(self._audit),
            "accepted": accepted,
            "rejected": rejected,
            "acceptance_rate": round(accepted / len(self._audit), 3) if self._audit else 0,
            "side_effects_fired": len(self._side_effect_log),
        }
