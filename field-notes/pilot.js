const campaign = new URLSearchParams(location.search).get("from");
const join = document.querySelector("#join-channel");
if (["mastodon", "pinterest", "community"].includes(campaign)) {
  join.href = join.dataset[campaign];
}

const calculator = document.querySelector("#cost-calculator");
if (calculator) {
  const usd = new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", maximumFractionDigits: 6,
  });
  const updateCost = () => {
    const output = calculator.querySelector("output");
    if (!calculator.checkValidity()) {
      output.textContent = "Enter token counts within the ranges shown in the fields.";
      return;
    }
    const inputTokens = calculator.elements.input.valueAsNumber;
    const outputTokens = calculator.elements.output.valueAsNumber;
    const sol = (2 * inputTokens + 10 * outputTokens) / 1_000_000;
    output.textContent = `Sol: ${usd.format(sol)} · Astra: ${usd.format(4 * sol)} per request.`;
  };
  calculator.addEventListener("input", updateCost);
  calculator.addEventListener("submit", (event) => event.preventDefault());
  updateCost();
}

const playoff = document.querySelector("#playoff-calculator");
if (playoff) {
  const updatePlayoff = () => {
    const results = new FormData(playoff);
    // Both sides of the Buffalo–Green Bay game share one input.
    results.set("GB", { W: "L", L: "W", T: "T", "": "" }[results.get("BUF")]);
    const nfcWest = [{ SF: "W" }, { SF: "T", SEA: "LT" }];
    const milestones = {
      "Buffalo berth": [{ BUF: "W", CIN: "L", CLE: "L" }],
      "San Francisco berth": [
        ...nfcWest, { GB: "L" }, { SF: "T", GB: "T" },
        { SF: "T", CHI: "L", MIN: "L", DET: "LT" },
      ],
      "San Francisco division title": nfcWest,
    };
    const evaluate = (paths) => {
      let pending = false;
      for (const path of paths) {
        const conditions = Object.entries(path);
        if (conditions.every(([team, valid]) => results.get(team) && valid.includes(results.get(team)))) {
          return "clinched";
        }
        if (conditions.every(([team, valid]) => !results.get(team) || valid.includes(results.get(team)))) {
          pending = true;
        }
      }
      return pending ? "depends on remaining results" : "no clinch this week";
    };
    playoff.querySelector("output").textContent = Object.entries(milestones)
      .map(([name, paths]) => `${name}: ${evaluate(paths)}.`).join(" ");
  };
  playoff.addEventListener("change", updatePlayoff);
  playoff.addEventListener("submit", (event) => event.preventDefault());
  updatePlayoff();
}
