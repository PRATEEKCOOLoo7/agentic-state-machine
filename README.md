# Agentic State Machine

A state machine engine for revenue lifecycle management where AI agents operate within strict transition logic. Agents can read from and write to the state machine, but cannot violate transition rules — ensuring autonomous AI actions remain predictable and auditable.

Designed for the Contact → Lead → Opportunity → Customer lifecycle that governs how revenue happens.

## Why State Machines for Agents?

Agents that "do whatever seems right" are terrifying in revenue workflows. An agent that skips qualification and sends a proposal to an unvetted contact wastes sales time and damages brand trust.

A state machine constrains agent behavior:
- **Agents propose transitions** (e.g., "promote Contact to Lead")
- **The state machine validates** the transition against rules
- **If valid**: execute transition, update state, notify downstream agents
- **If invalid**: reject, log, alert — the agent doesn't get to bypass the process

This gives you autonomous agents that are fast AND predictable.

## Lifecycle States

```
┌──────────┐    qualify     ┌──────────┐    convert    ┌──────────────┐
│ CONTACT  │───────────────▶│   LEAD   │──────────────▶│ OPPORTUNITY  │
│          │                │          │               │              │
│ • Raw    │                │ • MQL    │               │ • Discovery  │
│ • Engaged│                │ • SQL    │               │ • Proposal   │
│ • Warm   │                │ • BANT   │               │ • Negotiation│
└──────┬───┘                └──────┬───┘               │ • Closed Won │
       │                           │                   │ • Closed Lost│
       │        ┌──────────┐       │                   └──────┬───────┘
       │        │ DORMANT  │◀──────┘                          │
       └───────▶│          │         nurture                  │
    disengage   └──────────┘                                  │
                                                              ▼
                                                    ┌──────────────┐
                                                    │   CUSTOMER   │
                                                    │              │
                                                    │ • Onboarding │
                                                    │ • Active     │
                                                    │ • At Risk    │
                                                    │ • Churned    │
                                                    └──────────────┘
```

## Transition Rules

Each transition has:
- **Guard conditions**: Must be true before the transition fires (e.g., BANT score > 70)
- **Agent permissions**: Which agents can propose this transition
- **Side effects**: Actions triggered on transition (notify agent, update CRM, log event)
- **Rollback rules**: Under what conditions a transition can be reversed

```python
transitions = [
    Transition(
        name="qualify_contact",
        source=State.CONTACT_ENGAGED,
        target=State.LEAD_MQL,
        guards=[
            Guard("engagement_score", operator=">=", value=60),
            Guard("has_email", operator="==", value=True),
        ],
        allowed_agents=[AgentRole.RESEARCH, AgentRole.SCORING],
        side_effects=[
            SideEffect("notify", agent=AgentRole.OUTREACH),
            SideEffect("update_crm", field="lifecycle_stage"),
            SideEffect("log_event", event_type="qualification"),
        ],
    ),
    Transition(
        name="convert_to_opportunity",
        source=State.LEAD_SQL,
        target=State.OPP_DISCOVERY,
        guards=[
            Guard("bant_score", operator=">=", value=70),
            Guard("has_meeting_scheduled", operator="==", value=True),
        ],
        allowed_agents=[AgentRole.ANALYSIS],
        side_effects=[
            SideEffect("notify", agent=AgentRole.OUTREACH),
            SideEffect("assign_owner", role="account_executive"),
        ],
    ),
]
```

## Key Features

- **Strict Transition Logic**: Agents propose, the state machine decides. No agent can bypass guard conditions.
- **Agent Permission Model**: Each transition specifies which agents are authorized to propose it. A content agent can't promote a Contact to Lead.
- **Guard Conditions**: Configurable predicates (score thresholds, field presence, time-based) that must pass before any transition.
- **Side Effects Engine**: Transitions trigger downstream actions — notify agents, update CRM, log events, assign owners.
- **Audit Trail**: Every state change is logged with: who proposed it, what guards were evaluated, what side effects fired, and timestamp.
- **Proactive Triggers**: The state machine can evaluate transitions on a schedule — if a Contact's score crosses a threshold overnight, it auto-promotes without waiting for an agent to ask.
- **Rollback Support**: Configurable rollback rules for when transitions need to be reversed (e.g., lead disqualified after conversion).

## Project Structure

```
agentic-state-machine/
├── README.md
├── requirements.txt
├── engine/
│   ├── __init__.py
│   ├── state_machine.py        # Core state machine engine
│   ├── transition.py           # Transition definitions with guards
│   ├── guard.py                # Guard condition evaluator
│   ├── side_effects.py         # Post-transition action dispatcher
│   └── audit.py                # Immutable audit trail
├── lifecycle/
│   ├── __init__.py
│   ├── states.py               # Contact/Lead/Opp/Customer states
│   ├── revenue_lifecycle.py    # Full revenue lifecycle configuration
│   └── scoring_integration.py  # Hook scoring engine into guards
├── agents/
│   ├── __init__.py
│   ├── agent_interface.py      # Interface agents use to propose transitions
│   └── permissions.py          # Agent role → allowed transition mapping
├── proactive/
│   ├── __init__.py
│   ├── scheduler.py            # Cron-based transition evaluator
│   └── threshold_monitor.py    # Score threshold → auto-transition
├── tests/
│   ├── test_state_machine.py   # Core transition logic
│   ├── test_guards.py          # Guard condition evaluation
│   ├── test_permissions.py     # Agent authorization
│   ├── test_side_effects.py    # Post-transition actions
│   └── test_proactive.py       # Scheduled auto-transitions
└── examples/
    └── revenue_pipeline.py     # Full working example
```

## Usage

```python
from engine import StateMachine
from lifecycle import RevenueLifecycle, State
from agents import AgentRole

# Initialize with revenue lifecycle config
sm = StateMachine(RevenueLifecycle())

# Create a new contact
contact = sm.create_entity(
    entity_id="contact_123",
    initial_state=State.CONTACT_RAW,
    data={"email": "sarah@acme.com", "company": "Acme Corp"},
)

# Agent proposes a transition
result = sm.propose_transition(
    entity_id="contact_123",
    transition="qualify_contact",
    proposed_by=AgentRole.SCORING,
    context={"engagement_score": 75, "has_email": True},
)

print(f"Transition: {'ACCEPTED' if result.accepted else 'REJECTED'}")
print(f"New state: {result.new_state}")
print(f"Guards evaluated: {result.guard_results}")
print(f"Side effects fired: {result.side_effects_fired}")

# Try an unauthorized transition
result = sm.propose_transition(
    entity_id="contact_123",
    transition="convert_to_opportunity",
    proposed_by=AgentRole.CONTENT,  # Content agent not authorized
    context={"bant_score": 80},
)
print(f"Transition: {result.accepted}")  # False — unauthorized
print(f"Reason: {result.rejection_reason}")  # "Agent CONTENT not authorized"
```

## Design Decisions

- **State machine, not workflow engine**: Workflow engines (Temporal, Airflow) are great for sequential tasks. Revenue lifecycles aren't sequential — a Lead can go back to Contact, an Opportunity can re-enter Discovery. State machines handle bidirectional transitions natively.

- **Guards over rules engines**: Guard conditions are simple, composable predicates. No need for a full rules engine (Drools, etc.) when the transition logic is well-defined. Guards are also trivially testable.

- **Agent-proposes, machine-decides**: This pattern gives agents autonomy (they decide *when* to propose) while maintaining governance (the machine decides *whether* to approve). It's the same separation of concerns as Git's commit-then-push model.

- **Immutable audit trail**: Every transition attempt (accepted or rejected) is logged. In regulated industries, you need to show *why* a Contact became a Lead and *who* (or what agent) initiated it.

## Inspired By

The Contact-Lead-Opportunity lifecycle engine concept — the idea that revenue operations need a state machine, not a pipeline, because real sales journeys aren't linear. Agents should operate within this structure, not around it.

