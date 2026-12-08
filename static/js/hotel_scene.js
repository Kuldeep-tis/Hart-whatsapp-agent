/*
 * Guest page scene (templates/hotel_building.html):
 *   - types the hotel's name onto the building's sign, letter by letter
 *   - switches hotel as soon as one is picked in the header
 * The birds and the window lights are pure CSS (static/css/main.css).
 */
(() => {
  "use strict";

  document.querySelectorAll("[data-auto-submit]").forEach((select) => {
    select.addEventListener("change", () => select.form.submit());
  });

  const sign = document.querySelector("[data-sign]");
  if (!sign) return;

  // The sign's plaque, in the SVG's own units (see the viewBox in hotel_building.html).
  const PLAQUE = { centerX: 300, centerY: 240, maxWidth: 300 };
  const ONE_LINE_SIZE = 30;
  const TWO_LINE_SIZE = 20;
  const SPLIT_AFTER_CHARS = 20;   // longer names go on two lines
  const LETTER_SPACING_EM = 0.14; // must match .sign-text in main.css

  const name = sign.dataset.text.trim();
  const lineEls = [...sign.querySelectorAll(".sign-text")];
  const caret = sign.querySelector(".sign-caret");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  fontsReady().then(() => {
    const lines = layOut(splitIntoLines(name));
    if (!lines) return;   // the building is not shown (e.g. hidden by CSS): keep the plain name
    if (reduceMotion) {
      lines.forEach((line) => { line.el.textContent = line.text; });
      sign.classList.add("is-lit");
      return;
    }
    typeIn(lines);
  });

  function fontsReady() {
    if (!document.fonts) return Promise.resolve();
    return document.fonts.load(`600 ${ONE_LINE_SIZE}px "Cormorant Garamond"`)
      .catch(() => {})
      .then(() => document.fonts.ready);
  }

  /** One line, or two split at the space nearest the middle. */
  function splitIntoLines(text) {
    if (text.length <= SPLIT_AFTER_CHARS || !text.includes(" ")) return [text];
    const middle = text.length / 2;
    let best = -1;
    for (let i = 0; i < text.length; i++) {
      if (text[i] === " " && (best < 0 || Math.abs(i - middle) < Math.abs(best - middle))) best = i;
    }
    return [text.slice(0, best), text.slice(best + 1)];
  }

  /** Size and place each line so the name fits the plaque, centered. Returns null if nothing is rendered. */
  function layOut(texts) {
    let size = texts.length === 1 ? ONE_LINE_SIZE : TWO_LINE_SIZE;
    const widths = measure(texts, size);
    const widest = Math.max(...widths);
    if (!widest) return null;
    if (widest > PLAQUE.maxWidth) {
      size *= PLAQUE.maxWidth / widest;
      widths.splice(0, widths.length, ...measure(texts, size));
    }

    const offsets = texts.length === 1 ? [0] : [-0.6 * size, 0.6 * size];
    const trailingSpace = LETTER_SPACING_EM * size;   // letter-spacing also follows the last letter
    lineEls.forEach((el) => { el.textContent = ""; });
    return texts.map((text, i) => {
      const el = lineEls[i];
      const line = {
        el, text, size,
        x: PLAQUE.centerX - (widths[i] - trailingSpace) / 2,
        y: PLAQUE.centerY + offsets[i],
      };
      el.setAttribute("text-anchor", "start");
      el.setAttribute("x", line.x);
      el.setAttribute("y", line.y);
      return line;
    });
  }

  function measure(texts, size) {
    return texts.map((text, i) => {
      const el = lineEls[i];
      el.style.fontSize = `${size}px`;
      el.setAttribute("text-anchor", "start");
      el.textContent = text;
      return el.getComputedTextLength();
    });
  }

  async function typeIn(lines) {
    caret.setAttribute("height", lines[0].size * 0.9);
    caret.classList.add("is-typing");
    await wait(700);

    for (const line of lines) {
      for (let i = 1; i <= line.text.length; i++) {
        line.el.textContent = line.text.slice(0, i);
        placeCaret(line);
        await wait(70 + Math.random() * 70);
      }
    }

    caret.classList.replace("is-typing", "is-resting");
    sign.classList.add("is-lit");
    await wait(2600);
    caret.classList.add("is-done");
  }

  function placeCaret(line) {
    caret.setAttribute("x", line.x + line.el.getComputedTextLength() + 1);
    caret.setAttribute("y", line.y - line.size * 0.45);
  }

  function wait(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }
})();
