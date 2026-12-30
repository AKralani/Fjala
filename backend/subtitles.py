"""Conservative matching of SRT files with independent cue numbering."""
from bisect import bisect_left
from collections import defaultdict
import re


def times(doc):
    def ms(t):
        h, m, s, f = map(int, re.split("[:,.]", t))
        return ((h * 60 + m) * 60 + s) * 1000 + f

    result = []
    for m in doc.matches:
        fields = re.findall(r"\d+:\d+:\d+[,.]\d{3}", m[0].splitlines()[1])
        if len(fields) != 2 or ms(fields[1]) <= ms(fields[0]):
            raise ValueError(f"Invalid subtitle timing at cue {m[1]}.")
        result.append((ms(fields[0]), ms(fields[1])))
    return result


def align(primary, other):
    """Mutual best overlap, rejecting close ties and large boundary offsets."""
    a, b = times(primary), times(other)
    ordered = sorted((u,v,j) for j,(u,v) in enumerate(b))
    max_span = max((v-u for u,v in b), default=0)
    candidates = defaultdict(list)
    reverse = defaultdict(list)
    for i, (x,y) in enumerate(a):
        for k in range(bisect_left(ordered, (x-max_span,)), len(ordered)):
            u,v,j = ordered[k]
            if u >= y:
                break
            overlap = min(y,v) - max(x,u)
            if overlap > 0:
                score = 2*overlap/((y-x)+(v-u))
                candidates[i].append((score,j))
                reverse[j].append((score,i))
    accepted = {}
    for i, matches in candidates.items():
        score,j = max(matches)
        if score < .60 or abs(a[i][0]-b[j][0]) > 1200 or abs(a[i][1]-b[j][1]) > 1300:
            continue
        next_best = max([v for v,q in matches if q != j] + [v for v,p in reverse[j] if p != i], default=0)
        if next_best + .12 <= score:
            accepted[i] = (j, round(score,3))
    return accepted
