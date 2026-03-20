"""Revenue lifecycle states and transition definitions.

The state machine models the full revenue journey:
Contact → Lead → Opportunity → Customer
with sub-states, dormancy paths, and at-risk flagging.

Each transition has:
- Guard conditions that must be true
- Agent permissions (who can propose it)
- Side effects that fire on success
"""

from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


class State(str, Enum):
    # Contact states
    CONTACT_RAW = "contact.raw"
    CONTACT_ENGAGED = "contact.engaged"
    CONTACT_WARM = "contact.warm"

    # Lead states
    LEAD_MQL = "lead.mql"
    LEAD_SQL = "lead.sql"

    # Opportunity states
    OPP_DISCOVERY = "opp.discovery"
    OPP_PROPOSAL = "opp.proposal"
    OPP_NEGOTIATION = "opp.negotiation"
    OPP_CLOSED_WON = "opp.closed_won"
    OPP_CLOSED_LOST = "opp.closed_lost"

    # Customer states
    CUSTOMER_ONBOARDING = "customer.onboarding"
    CUSTOMER_ACTIVE = "customer.active"
    CUSTOMER_AT_RISK = "customer.at_risk"
    CUSTOMER_CHURNED = "customer.churned"

    # Dormant
    DORMANT = "dormant"


class AgentRole(str, Enum):
    RESEARCH = "research"
    SCORING = "scoring"
    OUTREACH = "outreach"
    ANALYSIS = "analysis"
    CONTENT = "content"
    SYSTEM = "system"  # automated/scheduled transitions


@dataclass
class Guard:
    """A condition that must be true for a transition to fire."""
    field: str
    operator: str  # >=, <=, ==, !=, >, <, in, not_in
    value: Any
    description: str = ""

    def evaluate(self, context: dict[str, Any]) -> bool:
        actual = context.get(self.field)
        if actual is None:
            return False

        ops = {
            ">=": lambda a, b: a >= b,
            "<=": lambda a, b: a <= b,
            "==": lambda a, b: a == b,
            "!=": lambda a, b: a != b,
            ">": lambda a, b: a > b,
            "<": lambda a, b: a < b,
            "in": lambda a, b: a in b,
            "not_in": lambda a, b: a not in b,
        }
        op_fn = ops.get(self.operator)
        if not op_fn:
            return False
        try:
            return op_fn(actual, self.value)
        except (TypeError, ValueError):
            return False


@dataclass
class SideEffect:
    """Action triggered after a successful transition."""
    action: str  # notify_agent, update_crm, log_event, assign_owner
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Transition:
    name: str
    source: State
    target: State
    guards: list[Guard] = field(default_factory=list)
    allowed_agents: list[AgentRole] = field(default_factory=list)
    side_effects: list[SideEffect] = field(default_factory=list)
    reversible: bool = False
    description: str = ""


# === Revenue lifecycle transition definitions ===

TRANSITIONS = [
    # Contact progression
    Transition(
        name="engage_contact",
        source=State.CONTACT_RAW, target=State.CONTACT_ENGAGED,
        guards=[
            Guard("has_email", "==", True, "Must have valid email"),
        ],
        allowed_agents=[AgentRole.RESEARCH, AgentRole.SCORING, AgentRole.SYSTEM],
        side_effects=[
            SideEffect("log_event", {"event": "contact_engaged"}),
        ],
        description="Raw contact becomes engaged after first interaction",
    ),
    Transition(
        name="warm_contact",
        source=State.CONTACT_ENGAGED, target=State.CONTACT_WARM,
        guards=[
            Guard("engagement_score", ">=", 40, "Minimum engagement threshold"),
        ],
        allowed_agents=[AgentRole.SCORING, AgentRole.SYSTEM],
        side_effects=[
            SideEffect("notify_agent", {"agent": "outreach", "message": "Contact warmed up"}),
        ],
        description="Engaged contact becomes warm based on engagement score",
    ),

    # Contact → Lead conversion
    Transition(
        name="qualify_to_mql",
        source=State.CONTACT_WARM, target=State.LEAD_MQL,
        guards=[
            Guard("engagement_score", ">=", 60, "High engagement required"),
            Guard("has_email", "==", True),
        ],
        allowed_agents=[AgentRole.SCORING, AgentRole.RESEARCH],
        side_effects=[
            SideEffect("update_crm", {"field": "lifecycle_stage", "value": "mql"}),
            SideEffect("notify_agent", {"agent": "outreach", "message": "New MQL"}),
            SideEffect("log_event", {"event": "mql_conversion"}),
        ],
        description="Warm contact qualifies as Marketing Qualified Lead",
    ),
    Transition(
        name="qualify_to_sql",
        source=State.LEAD_MQL, target=State.LEAD_SQL,
        guards=[
            Guard("bant_score", ">=", 60, "BANT qualification threshold"),
            Guard("has_meeting", "==", True, "Must have scheduled meeting"),
        ],
        allowed_agents=[AgentRole.ANALYSIS, AgentRole.SCORING],
        side_effects=[
            SideEffect("update_crm", {"field": "lifecycle_stage", "value": "sql"}),
            SideEffect("assign_owner", {"role": "account_executive"}),
            SideEffect("log_event", {"event": "sql_conversion"}),
        ],
        description="MQL becomes Sales Qualified Lead after BANT qualification",
    ),

    # Lead → Opportunity
    Transition(
        name="create_opportunity",
        source=State.LEAD_SQL, target=State.OPP_DISCOVERY,
        guards=[
            Guard("bant_score", ">=", 70),
            Guard("has_meeting", "==", True),
        ],
        allowed_agents=[AgentRole.ANALYSIS],
        side_effects=[
            SideEffect("update_crm", {"field": "lifecycle_stage", "value": "opportunity"}),
            SideEffect("log_event", {"event": "opportunity_created"}),
        ],
    ),
    Transition(
        name="send_proposal",
        source=State.OPP_DISCOVERY, target=State.OPP_PROPOSAL,
        guards=[
            Guard("discovery_complete", "==", True),
            Guard("budget_confirmed", "==", True),
        ],
        allowed_agents=[AgentRole.ANALYSIS, AgentRole.OUTREACH],
        side_effects=[
            SideEffect("log_event", {"event": "proposal_sent"}),
        ],
    ),
    Transition(
        name="enter_negotiation",
        source=State.OPP_PROPOSAL, target=State.OPP_NEGOTIATION,
        guards=[
            Guard("proposal_reviewed", "==", True),
        ],
        allowed_agents=[AgentRole.ANALYSIS],
    ),
    Transition(
        name="close_won",
        source=State.OPP_NEGOTIATION, target=State.OPP_CLOSED_WON,
        guards=[
            Guard("contract_signed", "==", True),
        ],
        allowed_agents=[AgentRole.ANALYSIS, AgentRole.SYSTEM],
        side_effects=[
            SideEffect("update_crm", {"field": "lifecycle_stage", "value": "customer"}),
            SideEffect("notify_agent", {"agent": "content", "message": "New customer onboarding"}),
            SideEffect("log_event", {"event": "deal_closed_won"}),
        ],
    ),
    Transition(
        name="close_lost",
        source=State.OPP_NEGOTIATION, target=State.OPP_CLOSED_LOST,
        guards=[],  # Can always mark as lost
        allowed_agents=[AgentRole.ANALYSIS, AgentRole.SYSTEM],
        side_effects=[
            SideEffect("log_event", {"event": "deal_closed_lost"}),
        ],
    ),

    # Won → Customer
    Transition(
        name="start_onboarding",
        source=State.OPP_CLOSED_WON, target=State.CUSTOMER_ONBOARDING,
        guards=[],
        allowed_agents=[AgentRole.SYSTEM],
        side_effects=[
            SideEffect("log_event", {"event": "onboarding_started"}),
        ],
    ),
    Transition(
        name="activate_customer",
        source=State.CUSTOMER_ONBOARDING, target=State.CUSTOMER_ACTIVE,
        guards=[
            Guard("onboarding_complete", "==", True),
        ],
        allowed_agents=[AgentRole.SYSTEM],
    ),
    Transition(
        name="flag_at_risk",
        source=State.CUSTOMER_ACTIVE, target=State.CUSTOMER_AT_RISK,
        guards=[
            Guard("health_score", "<", 40),
        ],
        allowed_agents=[AgentRole.SCORING, AgentRole.SYSTEM],
        reversible=True,
        side_effects=[
            SideEffect("notify_agent", {"agent": "outreach", "message": "Customer at risk"}),
            SideEffect("log_event", {"event": "customer_flagged_at_risk"}),
        ],
    ),
    Transition(
        name="recover_customer",
        source=State.CUSTOMER_AT_RISK, target=State.CUSTOMER_ACTIVE,
        guards=[
            Guard("health_score", ">=", 50),
        ],
        allowed_agents=[AgentRole.SCORING, AgentRole.SYSTEM],
        side_effects=[
            SideEffect("log_event", {"event": "customer_recovered"}),
        ],
    ),

    # Dormancy
    Transition(
        name="go_dormant",
        source=State.CONTACT_ENGAGED, target=State.DORMANT,
        guards=[
            Guard("days_inactive", ">=", 30),
        ],
        allowed_agents=[AgentRole.SYSTEM, AgentRole.SCORING],
        reversible=True,
        side_effects=[
            SideEffect("log_event", {"event": "contact_went_dormant"}),
        ],
    ),
    Transition(
        name="reactivate",
        source=State.DORMANT, target=State.CONTACT_ENGAGED,
        guards=[
            Guard("new_activity", "==", True),
        ],
        allowed_agents=[AgentRole.SYSTEM, AgentRole.SCORING],
        side_effects=[
            SideEffect("log_event", {"event": "contact_reactivated"}),
        ],
    ),
]
