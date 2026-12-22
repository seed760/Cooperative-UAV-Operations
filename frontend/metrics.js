export const metrics = {
  auc_c: { label: "AUC_c", unit: "人", direction: 1 },
  t_first: { label: "首确认时间", unit: "秒", direction: -1 },
  confirmed: { label: "最终确认人数", unit: "人", direction: 1 }
};

export function pairRows(rows) {
  const maps = new Map();
  for (const row of rows) {
    const { seed, policy } = row;
    if (!Number.isInteger(seed) || !["region", "nearest"].includes(policy)) continue;
    if (!maps.has(seed)) maps.set(seed, { seed });
    const pair = maps.get(seed);
    if (pair[policy]) throw new Error(`种子 ${seed} 的 ${policy} 记录重复。`);
    pair[policy] = row;
  }
  return [...maps.values()].filter(p => p.region && p.nearest).sort((a, b) => a.seed - b.seed);
}

// 正值始终表示 A2 占优。每项的两侧均值只用同一组有效种子。
export function compare(pairs, key) {
  let a = 0, b = 0, count = 0;
  const deltas = pairs.map(({ region, nearest }) => {
    if (!Number.isFinite(region[key]) || !Number.isFinite(nearest[key])) return null;
    a += region[key];
    b += nearest[key];
    count++;
    return (region[key] - nearest[key]) * metrics[key].direction;
  });
  return {
    count, deltas,
    region: count ? a / count : null,
    nearest: count ? b / count : null,
    delta: count ? (a - b) / count * metrics[key].direction : null
  };
}
