"""
narrative.py
------------
Turns the structured recommendation trace (site characterization + ranked
candidates + score breakdowns) into a short, plain-language explanation a
farmer or extension officer can actually read - the "synthesis" step that
makes this feel like reasoning rather than a spreadsheet dump.

Two modes:
  - LLM mode (if ANTHROPIC_API_KEY is set): calls Claude to write the
    narrative from the structured data. The prompt explicitly constrains
    the model to the given numbers so it explains rather than invents.
  - Template mode (default / no key configured): deterministic
    string-templated summary built from the same structured data. Less
    fluent, but zero-dependency and fully offline - keeps the app usable
    out of the box.
"""
import os

SYSTEM_PROMPT = """You are an agricultural advisory assistant. You will be given
structured output from a crop-suitability analysis for a specific plot of
land in Rajasthan, India: a 10-year climate/vegetation trend summary and a
ranked list of candidate crops with numeric score breakdowns.

Write a short (150-220 word) plain-language explanation for a farmer or
agricultural extension officer, covering:
- what the 10-year trend for this plot actually shows (rainfall, temperature, vegetation)
- the top recommended crop and WHY, referencing the specific numbers given
- one honest caveat or trade-off (e.g. lower yield confidence, market risk for a new cash crop)
- whether staying with the traditional crop remains reasonable, if applicable

Only use the numbers provided - do not invent statistics. Do not add
generic farming advice unrelated to the data given. Plain text, no headers."""


def generate_narrative(recommendation: dict) -> dict:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if api_key:
        try:
            return {"narrative": _generate_with_claude(recommendation, api_key), "mode": "llm"}
        except Exception as e:  # network/key issues -> fall back rather than fail the request
            return {"narrative": _generate_template(recommendation), "mode": "template",
                    "llm_error": str(e)}
    return {"narrative": _generate_template(recommendation), "mode": "template"}


def _generate_with_claude(recommendation: dict, api_key: str) -> str:
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=500,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": str(recommendation)}],
    )
    return "".join(block.text for block in msg.content if block.type == "text")


def _generate_template(rec: dict) -> str:
    site = rec["site_characterization"]
    top = rec["top_recommendation"]
    trad = rec.get("best_traditional_option")

    lines = []
    lines.append(
        f"Over {site['years_analyzed']}, this plot averaged {site['mean_annual_rainfall_mm']} mm "
        f"of annual rainfall and {site['mean_temp_c']}°C mean temperature. "
        f"The rainfall trend is '{site['rainfall_trend']}' "
        f"({site['rainfall_sen_slope_mm_per_year']} mm/year), and vegetation greenness (NDVI) trend is "
        f"'{site['vegetation_trend']}'."
    )

    if site["is_drying"]:
        lines.append("Both rainfall and soil moisture indicators point to a drying trajectory for this plot.")

    lines.append(
        f"\nTop recommendation: {top['name']} ({top['category'].replace('_',' ')}), "
        f"composite suitability score {top['composite_score_0_1']}/1.0 — driven mainly by "
        f"climate fit ({top['score_breakdown']['climate_fit']}) and "
        f"trend resilience ({top['score_breakdown']['trend_resilience']}). "
        f"Estimated relative yield index: {top['yield_estimate']['relative_yield_index_0_100']}/100 "
        f"(confidence: {top['yield_estimate']['confidence']})."
    )

    if top.get("origin_note"):
        lines.append(f"This crop is proven under similar climate conditions: {top['origin_note']}.")

    if rec["switch_recommended"] and trad:
        lines.append(
            f"\nThis plot's trend and score profile favor a switch away from the traditional option "
            f"({trad['name']}, score {trad['composite_score_0_1']}). Caveat: yield confidence for "
            f"{top['name']} is '{top['yield_estimate']['confidence']}' — validate with a small trial plot "
            f"before full conversion, and check local market access for the new crop."
        )
    elif trad:
        lines.append(
            f"\nThe traditional option ({trad['name']}, score {trad['composite_score_0_1']}) remains "
            f"competitive and is not clearly outperformed here — continuing with it is a reasonable, "
            f"lower-risk choice unless market prices favor switching."
        )

    return " ".join(lines)
