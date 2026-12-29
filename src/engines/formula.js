/**
 * A very small expression evaluator, in the spirit of Seamly2D's formula engine.
 *
 * Seamly2D / Valentina keep geometry as *formulas* over a measurement set plus
 * increments (`#ease`). That is the whole reason a `.val` file is not just a pile of
 * coordinates: change `chest` in the companion `.smis` and the draft re-flows.
 *
 * This evaluator handles the subset the atelier writes and reads back:
 * numbers, measurement names, `#increment`, `+ - * / ^`, parentheses, unary minus,
 * and the handful of functions Seamly exposes (`min`, `max`, `abs`, `round`, `sqrt`).
 * It is deliberately tiny — no `eval`, no `Function`, nothing to smuggle into the page.
 */

const FUNCTIONS = {
  min: (...a) => Math.min(...a),
  max: (...a) => Math.max(...a),
  abs: (a) => Math.abs(a),
  round: (a, p = 0) => {
    const k = 10 ** p;
    return Math.round(a * k) / k;
  },
  ceil: (a) => Math.ceil(a),
  floor: (a) => Math.floor(a),
  sqrt: (a) => Math.sqrt(Math.abs(a)),
  // Seamly's trigonometry is in degrees, like the rest of a pattern table.
  sin: (a) => Math.sin((a * Math.PI) / 180),
  cos: (a) => Math.cos((a * Math.PI) / 180),
  tan: (a) => Math.tan((a * Math.PI) / 180),
  asin: (a) => (Math.asin(a) * 180) / Math.PI,
  acos: (a) => (Math.acos(a) * 180) / Math.PI,
  atan: (a) => (Math.atan(a) * 180) / Math.PI,
  // Valentina spells the circle constant `pi`, `PI` and, from C, `M_PI`.
  pi: () => Math.PI,
  PI: () => Math.PI,
  M_PI: () => Math.PI,
};

export class FormulaError extends Error {}

function tokenize(source) {
  const tokens = [];
  let i = 0;
  const s = String(source);
  while (i < s.length) {
    const ch = s[i];
    if (ch === " " || ch === "\t" || ch === "\n" || ch === "\r") {
      i += 1;
      continue;
    }
    if (/[0-9.]/.test(ch)) {
      let j = i;
      while (j < s.length && /[0-9.]/.test(s[j])) j += 1;
      const value = Number(s.slice(i, j));
      if (!Number.isFinite(value)) throw new FormulaError(`bad number near "${s.slice(i, j)}"`);
      tokens.push({ type: "num", value });
      i = j;
      continue;
    }
    if (ch === "#") {
      let j = i + 1;
      while (j < s.length && /[A-Za-z0-9_]/.test(s[j])) j += 1;
      tokens.push({ type: "var", name: s.slice(i + 1, j) });
      i = j;
      continue;
    }
    if (/[A-Za-z_]/.test(ch)) {
      let j = i;
      while (j < s.length && /[A-Za-z0-9_]/.test(s[j])) j += 1;
      tokens.push({ type: "name", name: s.slice(i, j) });
      i = j;
      continue;
    }
    if ("+-*/^(),".includes(ch)) {
      tokens.push({ type: ch });
      i += 1;
      continue;
    }
    throw new FormulaError(`unexpected character "${ch}"`);
  }
  return tokens;
}

/**
 * Evaluates one formula.
 * @param {string} source - e.g. `chest/4 + #ease/2`
 * @param {object} scope - measurement names as keys, increments under `scope.increments`
 * @returns {number}
 */
export function evaluate(source, scope = {}) {
  if (typeof source === "number") return source;
  if (source === null || source === undefined || source === "") return 0;
  const tokens = tokenize(source);
  let pos = 0;
  const peek = () => tokens[pos];
  const take = (type) => {
    const t = tokens[pos];
    if (!t || (type && t.type !== type)) throw new FormulaError(`expected ${type ?? "token"} in "${source}"`);
    pos += 1;
    return t;
  };

  function primary() {
    const t = peek();
    if (!t) throw new FormulaError(`unexpected end of "${source}"`);
    if (t.type === "num") {
      pos += 1;
      return t.value;
    }
    if (t.type === "var") {
      pos += 1;
      const value = scope?.increments?.[t.name];
      if (typeof value !== "number") throw new FormulaError(`unknown increment #${t.name}`);
      return value;
    }
    if (t.type === "name") {
      pos += 1;
      if (peek()?.type === "(") {
        const fn = FUNCTIONS[t.name];
        if (!fn) throw new FormulaError(`unknown function ${t.name}()`);
        take("(");
        const args = [];
        if (peek()?.type !== ")") {
          args.push(expression());
          while (peek()?.type === ",") {
            take(",");
            args.push(expression());
          }
        }
        take(")");
        return fn(...args);
      }
      const value = scope?.[t.name] ?? scope?.increments?.[t.name];
      if (typeof value !== "number") throw new FormulaError(`unknown measurement ${t.name}`);
      return value;
    }
    if (t.type === "(") {
      take("(");
      const value = expression();
      take(")");
      return value;
    }
    if (t.type === "-") {
      take("-");
      return -primary();
    }
    if (t.type === "+") {
      take("+");
      return primary();
    }
    throw new FormulaError(`unexpected token in "${source}"`);
  }

  function power() {
    const base = primary();
    if (peek()?.type === "^") {
      take("^");
      return base ** power();
    }
    return base;
  }

  function term() {
    let value = power();
    for (;;) {
      const t = peek();
      if (t?.type === "*") {
        take("*");
        value *= power();
      } else if (t?.type === "/") {
        take("/");
        const d = power();
        value = d === 0 ? 0 : value / d;
      } else return value;
    }
  }

  function expression() {
    let value = term();
    for (;;) {
      const t = peek();
      if (t?.type === "+") {
        take("+");
        value += term();
      } else if (t?.type === "-") {
        take("-");
        value -= term();
      } else return value;
    }
  }

  const result = expression();
  if (pos !== tokens.length) throw new FormulaError(`trailing tokens in "${source}"`);
  if (!Number.isFinite(result)) throw new FormulaError(`non-finite result for "${source}"`);
  return result;
}

/** Shortest exact-enough decimal the `.val` writer will emit. */
export const num = (v) => {
  const rounded = Math.round(v * 1000) / 1000;
  return String(Number.isFinite(rounded) ? rounded : 0);
};
