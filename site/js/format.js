// [3, 4, 5, 9] -> "3–5, 9"
export function spans(laps) {
  const groups = [];
  for (const lap of laps) {
    const last = groups.at(-1);
    if (last && lap === last[1] + 1) last[1] = lap;
    else groups.push([lap, lap]);
  }
  return groups.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(", ");
}

// A share as a percentage, never rounding a real chance to "never" or "certain".
export function percent(share) {
  if (share > 0 && share < 0.01) return "under 1%";
  if (share < 1 && share > 0.99) return "over 99%";
  return `${Math.round(share * 100)}%`;
}

// What a lead over the simple guess, with its 95% range, lets us say: words and a CSS class.
export function verdict({ low, high }) {
  if (low > 0) return ["Clearly ahead", "ahead"];
  if (high < 0) return ["Clearly behind", "behind"];
  return ["Could be luck", "unsure"];
}
