/** Exact decimal-string presentation. No monetary amount passes through Number. */
export function money(value: string | number | null, currency = "USD"): string {
  const input = String(value).trim();
  const match = /^(-?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(input);
  if (!match) return "—";
  const negative = match[1] === "-";
  const digits = match[2] + (match[3] || "");
  const point = match[2].length + Number(match[4] || 0);
  if (Math.abs(point) > 1000) return "—";
  const expanded =
    point <= 0
      ? "0." + "0".repeat(-point) + digits
      : point >= digits.length
        ? digits + "0".repeat(point - digits.length)
        : digits.slice(0, point) + "." + digits.slice(point);
  const formatter = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
  });
  const scale = formatter.resolvedOptions().maximumFractionDigits ?? 2;
  const [whole, fraction = ""] = expanded.split(".");
  let scaled = BigInt(whole + fraction.padEnd(scale, "0").slice(0, scale));
  if (fraction.length > scale && fraction[scale] >= "5") scaled += 1n;
  const base = 10n ** BigInt(scale);
  const integer = new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 0,
  }).format(scaled / base);
  const decimal = (scaled % base).toString().padStart(scale, "0");
  return formatter
    .formatToParts(negative && scaled !== 0n ? -1 : 1)
    .map((part) =>
      part.type === "integer"
        ? integer
        : part.type === "fraction"
          ? decimal
          : part.value,
    )
    .join("");
}
export function nonzero(value: string): boolean {
  return !/^-?0*(?:\.0*)?(?:[eE][+-]?\d+)?$/.test(value);
}
