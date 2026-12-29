------------------------------ MODULE Queue ------------------------------
EXTENDS Naturals
CONSTANT Jobs
VARIABLES state, starts
vars == <<state, starts>>
Init == /\ state = [j \in Jobs |-> "new"]
        /\ starts = [j \in Jobs |-> 0]
Submit(j) == /\ state[j] = "new"
             /\ state' = [state EXCEPT ![j] = "queued"]
             /\ UNCHANGED starts
Claim(j) == /\ state[j] = "queued"
            /\ \A k \in Jobs : state[k] # "running"
            /\ state' = [state EXCEPT ![j] = "running"]
            /\ starts' = [starts EXCEPT ![j] = @ + 1]
Stop(j) == /\ state[j] = "running"
           /\ \E status \in {"finished", "interrupted"} :
                state' = [state EXCEPT ![j] = status]
           /\ UNCHANGED starts
Advance == \E j \in Jobs : Claim(j) \/ Stop(j)
Next == Advance \/ (\E j \in Jobs : Submit(j))
Spec == Init /\ [][Next]_vars /\ WF_vars(Advance)
Exclusive == \A i,j \in Jobs : (state[i] = "running" /\ state[j] = "running") => i = j
NoReplay == \A j \in Jobs : starts[j] <= 1
Drains == \A j \in Jobs : (state[j] = "queued") ~> (state[j] \in {"finished","interrupted"})
=============================================================================
