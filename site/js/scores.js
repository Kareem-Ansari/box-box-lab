// Draws one table of model scores: a number per model and period, with a bar to compare them.
// Bars start at zero, so a small difference looks small.

import { element, shape } from "./dom.js";

// A score may be a range, such as "0.3745 to 0.3787": the bar shows its first number.
function bar(text, largest, use) {
  const picture = shape("svg", {
    viewBox: "0 0 100 4",
    preserveAspectRatio: "none",
    "aria-hidden": "true",
  });
  picture.append(
    shape("rect", { class: "track-line", width: 100, height: 4 }),
    shape("rect", {
      class: use ? "bar likely" : "bar tried",
      width: (100 * parseFloat(text)) / largest,
      height: 4,
    }),
  );
  return picture;
}

export function scoreTable({ caption, columns, rows }) {
  const scored = rows.flatMap((row) => row.values).filter((value) => value !== null);
  const largest = Math.max(...scored.map((value) => parseFloat(value)));
  const head = ["Model", ...columns.map((column) => column.label)].map((text) =>
    element("th", { scope: "col" }, text),
  );
  const body = rows.map(({ name, values, use = false }) =>
    element(
      "tr",
      use ? { class: "in-use" } : {},
      element("th", { scope: "row" }, name, use ? element("small", {}, "in use") : ""),
      ...values.map((value) =>
        value === null
          ? element("td", {}, "–")
          : element("td", {}, value, bar(value, largest, use)),
      ),
    ),
  );
  return element(
    "div",
    { class: "scroll" },
    element(
      "table",
      { class: "record scores" },
      element("caption", {}, caption),
      element("thead", {}, element("tr", {}, ...head)),
      element("tbody", {}, ...body),
    ),
  );
}
