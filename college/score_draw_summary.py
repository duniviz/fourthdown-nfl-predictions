"""Compact exact summary of the same pregame score draws; no reconstruction."""
from collections import Counter
from statistics import median


def summary(scores):
    def mode(values):
        counts=Counter(values)
        high=max(counts.values())
        most=[v for v,n in counts.items() if n==high]
        return most[0] if len(most)==1 else None
    dimensions={"home":[h for h,a in scores],"away":[a for h,a in scores],
                "margin":[h-a for h,a in scores],"total":[h+a for h,a in scores]}
    return {"median":{k:median(v) for k,v in dimensions.items()},
            "mode":{k:mode(v) for k,v in dimensions.items()},
            "score_pair_mode":mode(scores)}
