"""多机接力。枚举单笔和两笔互斥的交易，最多同时调动四架飞机。"""
from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True)
class Offer:
    owner: int
    tx: object

    @property
    def participants(self):
        return {self.owner, self.tx.helper}


def select_batch(eta, offers):
    """每个任务唯一归属。全队按最晚、次晚、其余完工时间依次决胜。"""
    def score(group):
        times = eta.copy()
        moves = 0
        for item in group:
            tx = item.tx
            times[item.owner] = tx.keep_plan.seconds
            times[tx.helper] = tx.help_plan.seconds
            moves += len(tx.take)
        return tuple(sorted(times.values(), reverse=True)), moves

    single = ((), score(()))
    for offer in offers:
        key = score((offer,))
        if key < single[1]:
            single = (offer,), key
    best = single
    for a, b in combinations(offers, 2):
        if a.tx.seq == b.tx.seq or a.participants & b.participants:
            continue
        key = score((a, b))
        if key < best[1]:
            best = (a, b), key
    return best[0], single[1][0], best[1][0]
