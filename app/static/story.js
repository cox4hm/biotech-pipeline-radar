/* "How a new treatment reaches patients, in 7 steps." Edit the wording freely. */
"use strict";

const STORY = [
  {
    title: "Scientists find a target",
    text: "It starts in the lab. Researchers find what goes wrong in a disease, such as a broken gene or an " +
      "overactive protein, and design something to fix it. They test it in cells and animals first, using the same " +
      "basic tools students use to make bacteria glow green with a jellyfish gene.",
    analogy: "Like building and testing a prototype before you show it to customers.",
    art: `<circle class="fill" cx="52" cy="52" r="30"/><circle class="ink" cx="52" cy="52" r="30"/>
          <path class="ink" d="M74 74l26 26"/><path class="ink" d="M40 44c8 10 16-10 24 0M40 60c8 10 16-10 24 0"/>
          <circle class="hot" cx="52" cy="52" r="5"/>`,
  },
  {
    title: "Permission to test in people",
    text: "Before anyone can take it, the developer sends the FDA an Investigational New Drug application with the " +
      "lab results and a plan for the first trial. If the FDA doesn't raise safety concerns within 30 days, " +
      "testing in people can begin.",
    analogy: "Like getting a learner's permit before you're allowed on the road.",
    art: `<rect class="fill" x="24" y="16" width="72" height="88" rx="8"/><rect class="ink" x="24" y="16" width="72" height="88" rx="8"/>
          <path class="ink" d="M38 40h44M38 56h44M38 72h20"/><path class="ink" d="M64 82l8 8 16-18"/>`,
  },
  {
    title: "Phase 1: Is it safe?",
    text: "A small group, often 20 to 100 people, gets the treatment. The main question is safety: what side " +
      "effects show up and what dose the body can handle. For gene therapies and cancer drugs, these are usually " +
      "patients rather than healthy volunteers.",
    analogy: "Like a soft opening for a restaurant: a few guests, watching closely for problems.",
    art: `<circle class="fill" cx="60" cy="40" r="14"/><circle class="ink" cx="60" cy="40" r="14"/>
          <path class="ink" d="M36 98c0-18 10-30 24-30s24 12 24 30"/><circle class="hot" cx="88" cy="30" r="7"/>`,
  },
  {
    title: "Phase 2: Does it work?",
    text: "Up to a few hundred patients with the disease. Researchers look for signs that it actually helps and " +
      "narrow down the best dose. Many treatments fail here, because working in mice doesn't guarantee working " +
      "in people.",
    analogy: "Like a pilot program: does the idea hold up with real users?",
    art: `<circle class="fill" cx="36" cy="46" r="11"/><circle class="ink" cx="36" cy="46" r="11"/>
          <circle class="fill" cx="84" cy="46" r="11"/><circle class="ink" cx="84" cy="46" r="11"/>
          <circle class="fill" cx="60" cy="38" r="11"/><circle class="ink" cx="60" cy="38" r="11"/>
          <path class="ink" d="M20 96c0-14 7-24 16-24M100 96c0-14-7-24-16-24M42 96c0-16 8-26 18-26s18 10 18 26"/>`,
  },
  {
    title: "Phase 3: Is it better than what we have?",
    text: "Hundreds to thousands of patients, often in many countries. The new treatment is compared with the " +
      "current standard of care or a placebo, often without patients or doctors knowing who got which. This is " +
      "the most expensive and slowest step, and the one the FDA leans on most.",
    analogy: "Like a blind taste test against the market leader.",
    art: `<rect class="fill" x="20" y="54" width="22" height="44" rx="3"/><rect class="ink" x="20" y="54" width="22" height="44" rx="3"/>
          <rect class="fill" x="49" y="34" width="22" height="64" rx="3"/><rect class="ink" x="49" y="34" width="22" height="64" rx="3"/>
          <rect class="hot" x="78" y="18" width="22" height="80" rx="3"/>`,
  },
  {
    title: "The FDA reviews everything",
    text: "The company submits all of its data in a new drug or biologics application. Once the FDA formally " +
      "accepts it, the agency aims to decide within about 10 months, or 6 months for priority review. Fewer than " +
      "1 in 10 drugs that start Phase 1 make it to approval.",
    analogy: "Like a final exam where the examiner gets to check all of your work.",
    art: `<path class="fill" d="M60 16l38 14v26c0 24-16 40-38 48-22-8-38-24-38-48V30z"/>
          <path class="ink" d="M60 16l38 14v26c0 24-16 40-38 48-22-8-38-24-38-48V30z"/><path class="ink" d="M44 60l12 12 22-24"/>`,
  },
  {
    title: "After approval: keeping it safe and in stock",
    text: "Approval isn't the finish. Doctors and patients report side effects, some companies run Phase 4 studies, " +
      "and factories have to keep making enough of it. When supply can't keep up, the FDA lists a shortage. When a " +
      "batch is unsafe or made wrong, it's recalled.",
    analogy: "Like a car that's been sold: there are still recalls, and sometimes there isn't enough stock.",
    art: `<rect class="fill" x="18" y="40" width="84" height="56" rx="6"/><rect class="ink" x="18" y="40" width="84" height="56" rx="6"/>
          <path class="ink" d="M18 56h84M46 24h28v16H46z"/><circle class="hot" cx="86" cy="76" r="8"/>`,
  },
];

const Story = (() => {
  let current = 0;
  const SHORT = ["Find a target", "Permission to test", "Is it safe?", "Does it work?", "Is it better?",
                 "FDA review", "After approval"];

  function render() {
    const s = STORY[current];
    const body = document.getElementById("story-body");
    body.innerHTML = `<svg viewBox="0 0 120 120" aria-hidden="true">${s.art}</svg><div></div>`;
    const box = body.lastElementChild;
    const h = document.createElement("h3");
    h.textContent = `Step ${current + 1}. ${s.title}`;
    const p = document.createElement("p");
    p.textContent = s.text;
    const a = document.createElement("p");
    a.className = "analogy";
    a.textContent = s.analogy;
    box.append(h, p, a);
    document.querySelectorAll("#story-track li").forEach((li, i) => {
      li.classList.toggle("current", i === current);
      li.classList.toggle("done", i < current);
      li.querySelector("button").setAttribute("aria-current", i === current ? "step" : "false");
    });
    document.getElementById("story-prev").disabled = current === 0;
    document.getElementById("story-next").textContent = current === STORY.length - 1 ? "See the diseases" : "Next step";
  }

  function go(i) { current = Math.max(0, Math.min(STORY.length - 1, i)); render(); }

  function init() {
    const track = document.getElementById("story-track");
    STORY.forEach((s, i) => {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.innerHTML = `<span class="num">${i + 1}</span><span class="t"></span>`;
      b.querySelector(".t").textContent = SHORT[i];
      b.setAttribute("aria-label", `Step ${i + 1}: ${s.title}`);
      b.addEventListener("click", () => go(i));
      li.appendChild(b);
      track.appendChild(li);
    });
    document.getElementById("story-prev").addEventListener("click", () => go(current - 1));
    document.getElementById("story-next").addEventListener("click", () => {
      if (current === STORY.length - 1) document.getElementById("explorer").scrollIntoView({ behavior: "smooth" });
      else go(current + 1);
    });
    render();
  }
  return { init };
})();
