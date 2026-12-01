export function money(value) {
  const n = Number(value || 0);
  return n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
}

export function feetIn(inches) {
  if (inches == null || Number.isNaN(Number(inches))) return "";
  const sign = inches < 0 ? "-" : "";
  let n = Math.abs(Number(inches));
  let ft = Math.floor(n / 12 + 1e-6);
  let inch = n - ft * 12;
  inch = Math.round(inch * 8) / 8;
  if (inch >= 11.999) {
    ft += 1;
    inch = 0;
  }
  const whole = Math.floor(inch + 1e-6);
  const eighths = Math.round((inch - whole) * 8);
  const names = ["", "1/8", "1/4", "3/8", "1/2", "5/8", "3/4", "7/8"];
  const frac = names[eighths] || "";
  const inchText = frac ? (whole ? `${whole} ${frac}` : frac) : String(whole);
  return `${sign}${ft}'-${inchText}"`;
}

export function tradeLabel(trade) {
  return { kitchen: "Kitchen", bath: "Bath", deck: "Deck", roof: "Roof", house: "Full house" }[trade] || trade;
}
