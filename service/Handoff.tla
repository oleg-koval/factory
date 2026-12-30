-------------------------- MODULE Handoff --------------------------
EXTENDS Naturals
VARIABLES phase, hold, claims, prs
vars == <<phase,hold,claims,prs>>
Init == /\ phase = "work" /\ hold = FALSE /\ claims = 0 /\ prs = 0
Open == phase \in {"work","ready"}
Verify == /\ phase = "work" /\ phase' = "ready"
          /\ UNCHANGED <<hold,claims,prs>>
Claim == /\ phase = "ready" /\ ~hold /\ phase' = "claimed"
         /\ claims' = claims + 1 /\ UNCHANGED <<hold,prs>>
Publish == /\ phase = "claimed" /\ phase' = "published"
           /\ prs' = prs + 1 /\ UNCHANGED <<hold,claims>>
Stop == /\ phase \in {"work","claimed","published"} /\ phase' = "stopped"
        /\ UNCHANGED <<hold,claims,prs>>
Cancel == /\ Open /\ phase' = "cancelled" /\ UNCHANGED <<hold,claims,prs>>
Toggle == /\ Open /\ hold' = ~hold /\ UNCHANGED <<phase,claims,prs>>
Next == Verify \/ Claim \/ Publish \/ Stop \/ Cancel \/ Toggle
Spec == Init /\ [][Next]_vars /\ WF_vars(Verify) /\ WF_vars(Claim) /\ WF_vars(Publish)
Safe == /\ prs <= claims /\ claims <= 1
        /\ (phase = "cancelled" => claims = 0) /\ (hold => claims = 0)
Progress == (<>[](~hold)) => <>(phase \in {"published","cancelled","stopped"})
====================================================================
