"""Agentic State Machine — Demo

Simulates a contact progressing through the full revenue lifecycle
with agents proposing transitions that the state machine validates.

Shows:
- Guard conditions blocking premature transitions
- Agent permission enforcement
- Side effects firing on successful transitions
- Full audit trail
"""

import logging
from engine.states import State, AgentRole
from engine.machine import StateMachine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)


def main():
    sm = StateMachine()

    print(f"\n{'='*65}")
    print("  Agentic State Machine — Revenue Lifecycle Demo")
    print(f"{'='*65}")

    # Create a new contact
    sm.create_entity("contact_sarah", State.CONTACT_RAW, {
        "name": "Sarah Chen", "company": "Acme Corp",
        "email": "sarah@acme.com", "has_email": True,
    })

    scenarios = [
        # 1. Engage the contact (should succeed)
        {
            "desc": "Research agent engages raw contact",
            "entity": "contact_sarah",
            "transition": "engage_contact",
            "agent": AgentRole.RESEARCH,
            "context": {},
        },
        # 2. Try to qualify without enough engagement (should fail)
        {
            "desc": "Scoring agent tries to qualify with low engagement",
            "entity": "contact_sarah",
            "transition": "qualify_to_mql",
            "agent": AgentRole.SCORING,
            "context": {"engagement_score": 30},
        },
        # 3. Warm up the contact (should succeed)
        {
            "desc": "Scoring agent warms contact (score above 40)",
            "entity": "contact_sarah",
            "transition": "warm_contact",
            "agent": AgentRole.SCORING,
            "context": {"engagement_score": 55},
        },
        # 4. Content agent tries to qualify (unauthorized)
        {
            "desc": "Content agent tries to qualify (not authorized)",
            "entity": "contact_sarah",
            "transition": "qualify_to_mql",
            "agent": AgentRole.CONTENT,
            "context": {"engagement_score": 75},
        },
        # 5. Scoring agent qualifies to MQL (should succeed)
        {
            "desc": "Scoring agent qualifies warm contact to MQL",
            "entity": "contact_sarah",
            "transition": "qualify_to_mql",
            "agent": AgentRole.SCORING,
            "context": {"engagement_score": 75},
        },
        # 6. Try SQL without meeting (should fail guard)
        {
            "desc": "Analysis agent tries SQL without meeting scheduled",
            "entity": "contact_sarah",
            "transition": "qualify_to_sql",
            "agent": AgentRole.ANALYSIS,
            "context": {"bant_score": 72, "has_meeting": False},
        },
        # 7. Qualify to SQL with meeting (should succeed)
        {
            "desc": "Analysis agent qualifies MQL to SQL (BANT + meeting)",
            "entity": "contact_sarah",
            "transition": "qualify_to_sql",
            "agent": AgentRole.ANALYSIS,
            "context": {"bant_score": 72, "has_meeting": True},
        },
        # 8. Create opportunity
        {
            "desc": "Analysis agent creates opportunity from SQL",
            "entity": "contact_sarah",
            "transition": "create_opportunity",
            "agent": AgentRole.ANALYSIS,
            "context": {"bant_score": 78, "has_meeting": True},
        },
    ]

    for i, s in enumerate(scenarios, 1):
        print(f"\n{'─'*65}")
        print(f"  Step {i}: {s['desc']}")
        print(f"{'─'*65}")

        result = sm.propose(
            entity_id=s["entity"],
            transition_name=s["transition"],
            proposed_by=s["agent"],
            context=s["context"],
        )

        if result.accepted:
            print(f"  ✓ ACCEPTED: {result.from_state.value} → {result.to_state.value}")
            if result.side_effects_fired:
                for ef in result.side_effects_fired:
                    print(f"    Side effect: {ef}")
        else:
            print(f"  ✗ REJECTED: {result.rejection_reason}")

        if result.guard_results:
            for guard, passed in result.guard_results.items():
                icon = "✓" if passed else "✗"
                print(f"    Guard {icon}: {guard}")

    # Show final state
    entity = sm.get_entity("contact_sarah")
    print(f"\n{'='*65}")
    print(f"  Final State: {entity.state.value}")
    print(f"  Available transitions: {sm.get_available_transitions('contact_sarah')}")
    print(f"\n  Audit Trail:")
    for entry in sm.get_history("contact_sarah"):
        icon = "✓" if entry.accepted else "✗"
        target = f" → {entry.to_state}" if entry.accepted else ""
        reason = f" ({entry.reason})" if entry.reason else ""
        print(f"    {icon} {entry.transition}: {entry.from_state}{target} by {entry.proposed_by}{reason}")

    print(f"\n  Stats: {sm.stats}")
    print(f"{'='*65}\n")


if __name__ == "__main__":
    main()
