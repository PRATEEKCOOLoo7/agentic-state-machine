import pytest
from engine.states import State, AgentRole, Guard, Transition, SideEffect
from engine.machine import StateMachine


class TestGuards:
    def test_gte(self):
        g = Guard("score", ">=", 60)
        assert g.evaluate({"score": 60})
        assert g.evaluate({"score": 80})
        assert not g.evaluate({"score": 59})

    def test_eq(self):
        g = Guard("active", "==", True)
        assert g.evaluate({"active": True})
        assert not g.evaluate({"active": False})

    def test_lt(self):
        g = Guard("health", "<", 40)
        assert g.evaluate({"health": 30})
        assert not g.evaluate({"health": 50})

    def test_missing_field(self):
        g = Guard("nonexistent", ">=", 10)
        assert not g.evaluate({"other": 20})

    def test_in_operator(self):
        g = Guard("status", "in", ["active", "pending"])
        assert g.evaluate({"status": "active"})
        assert not g.evaluate({"status": "closed"})


class TestStateMachine:
    def setup_method(self):
        self.sm = StateMachine()

    def test_create_entity(self):
        e = self.sm.create_entity("c1", State.CONTACT_RAW, {"name": "Test"})
        assert e.id == "c1"
        assert e.state == State.CONTACT_RAW
        assert e.data["name"] == "Test"

    def test_successful_transition(self):
        self.sm.create_entity("c1", State.CONTACT_RAW, {"has_email": True})
        r = self.sm.propose("c1", "engage_contact", AgentRole.RESEARCH)
        assert r.accepted
        assert r.to_state == State.CONTACT_ENGAGED
        assert self.sm.get_entity("c1").state == State.CONTACT_ENGAGED

    def test_wrong_state_rejected(self):
        self.sm.create_entity("c1", State.CONTACT_RAW, {"has_email": True})
        # Try to warm a raw contact (needs to be engaged first)
        r = self.sm.propose("c1", "warm_contact", AgentRole.SCORING, {"engagement_score": 50})
        assert not r.accepted
        assert "wrong_state" in r.rejection_reason

    def test_unauthorized_agent_rejected(self):
        self.sm.create_entity("c1", State.CONTACT_WARM, {
            "has_email": True, "engagement_score": 75,
        })
        # Content agent not allowed to qualify
        r = self.sm.propose("c1", "qualify_to_mql", AgentRole.CONTENT, {"engagement_score": 75})
        assert not r.accepted
        assert "unauthorized" in r.rejection_reason

    def test_guard_failure_rejected(self):
        self.sm.create_entity("c1", State.CONTACT_ENGAGED, {"engagement_score": 20})
        r = self.sm.propose("c1", "warm_contact", AgentRole.SCORING, {"engagement_score": 20})
        assert not r.accepted
        assert "guard_failed" in r.rejection_reason

    def test_full_contact_to_mql_journey(self):
        self.sm.create_entity("c1", State.CONTACT_RAW, {"has_email": True})

        # Step 1: engage
        r1 = self.sm.propose("c1", "engage_contact", AgentRole.RESEARCH)
        assert r1.accepted

        # Step 2: warm
        r2 = self.sm.propose("c1", "warm_contact", AgentRole.SCORING, {"engagement_score": 55})
        assert r2.accepted

        # Step 3: qualify to MQL
        r3 = self.sm.propose("c1", "qualify_to_mql", AgentRole.SCORING, {"engagement_score": 75})
        assert r3.accepted
        assert self.sm.get_entity("c1").state == State.LEAD_MQL

    def test_entity_not_found(self):
        r = self.sm.propose("nonexistent", "engage_contact", AgentRole.RESEARCH)
        assert not r.accepted
        assert "entity_not_found" in r.rejection_reason

    def test_unknown_transition(self):
        self.sm.create_entity("c1", State.CONTACT_RAW)
        r = self.sm.propose("c1", "fake_transition", AgentRole.RESEARCH)
        assert not r.accepted
        assert "unknown_transition" in r.rejection_reason

    def test_side_effects_logged(self):
        self.sm.create_entity("c1", State.CONTACT_RAW, {"has_email": True})
        r = self.sm.propose("c1", "engage_contact", AgentRole.RESEARCH)
        assert r.accepted
        assert len(r.side_effects_fired) > 0

    def test_audit_trail(self):
        self.sm.create_entity("c1", State.CONTACT_RAW, {"has_email": True})
        self.sm.propose("c1", "engage_contact", AgentRole.RESEARCH)
        self.sm.propose("c1", "warm_contact", AgentRole.SCORING, {"engagement_score": 50})

        history = self.sm.get_history("c1")
        assert len(history) == 2
        assert history[0].accepted  # engage succeeded
        assert history[1].accepted  # warm succeeded

    def test_rejected_transitions_in_audit(self):
        self.sm.create_entity("c1", State.CONTACT_RAW, {"has_email": True})
        self.sm.propose("c1", "warm_contact", AgentRole.SCORING)  # wrong state

        history = self.sm.get_history("c1")
        assert len(history) == 1
        assert not history[0].accepted

    def test_available_transitions(self):
        self.sm.create_entity("c1", State.CONTACT_RAW)
        available = self.sm.get_available_transitions("c1")
        assert "engage_contact" in available
        assert "qualify_to_mql" not in available

    def test_context_merges_with_entity_data(self):
        self.sm.create_entity("c1", State.CONTACT_ENGAGED, {"has_email": True})
        # Entity has no engagement_score, but context provides it
        r = self.sm.propose("c1", "warm_contact", AgentRole.SCORING, {"engagement_score": 50})
        assert r.accepted

    def test_customer_at_risk_flow(self):
        self.sm.create_entity("cust1", State.CUSTOMER_ACTIVE, {"health_score": 30})
        r = self.sm.propose("cust1", "flag_at_risk", AgentRole.SCORING)
        assert r.accepted
        assert self.sm.get_entity("cust1").state == State.CUSTOMER_AT_RISK

        # Recover
        r2 = self.sm.propose("cust1", "recover_customer", AgentRole.SCORING, {"health_score": 60})
        assert r2.accepted
        assert self.sm.get_entity("cust1").state == State.CUSTOMER_ACTIVE

    def test_dormancy_and_reactivation(self):
        self.sm.create_entity("c1", State.CONTACT_ENGAGED, {"days_inactive": 45})
        r = self.sm.propose("c1", "go_dormant", AgentRole.SYSTEM)
        assert r.accepted
        assert self.sm.get_entity("c1").state == State.DORMANT

        r2 = self.sm.propose("c1", "reactivate", AgentRole.SYSTEM, {"new_activity": True})
        assert r2.accepted
        assert self.sm.get_entity("c1").state == State.CONTACT_ENGAGED

    def test_stats(self):
        self.sm.create_entity("c1", State.CONTACT_RAW, {"has_email": True})
        self.sm.propose("c1", "engage_contact", AgentRole.RESEARCH)
        self.sm.propose("c1", "qualify_to_mql", AgentRole.SCORING)  # wrong state

        stats = self.sm.stats
        assert stats["entities"] == 1
        assert stats["accepted"] == 1
        assert stats["rejected"] == 1
