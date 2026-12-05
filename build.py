"""Build the offline dashboard from the checked-in benchmark records."""

import argparse
import json
import math
import re
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GIB = 1024 ** 3
MISSING = '<span class="dash" aria-label="Нет замера">—</span>'

SECTIONS = {
    "generation": "Генерация картинок",
    "editing": "Редактирование",
    "text": "Текстовые модели",
    "turbo": "Turbo LoRA A/B",
}
STATUS = {"local": "На диске", "archive": "Архив"}
MODE = {"base": "Без Turbo LoRA", "built-in": "Turbo в модели", "lora": "С Turbo LoRA"}

MODEL = ("model", "Модель", "name")
FORMAT = ("format", "Формат и квант", "word")
LOADING = ("loading", "Загрузка, с", "num")
RAM = ("ram", "Пик RAM, ГиБ", "num")
VRAM = ("vram", "Пик VRAM, ГиБ", "num")
WEIGHTS = ("weights", "Веса, ГиБ", "num")
TOTAL = ("total", "Комплект, ГиБ", "num")
SOURCE = ("source", "Источник", "word")
IMAGE_COLUMNS = [
    ("mode", "Ускорение", "word"),
    ("resolution", "Размер кадра", "word"),
    ("steps", "Шаги", "num"),
]
COLUMNS = {
    "generation": [MODEL, ("warm", "Кадр, с", "num"), *IMAGE_COLUMNS, FORMAT,
                   LOADING, RAM, VRAM, WEIGHTS, TOTAL, SOURCE],
    "editing": [MODEL, ("warm", "Правка, с", "num"), *IMAGE_COLUMNS,
                ("task", "Тип правки", "word"), ("refs", "Реф.", "num"), FORMAT,
                LOADING, RAM, VRAM, WEIGHTS, TOTAL, SOURCE],
    "text": [MODEL, ("tps", "Ток/с", "num"), ("ttft", "TTFT, с", "num"),
             ("prompt", "Токенов на входе", "num"), ("engine", "Движок", "word"),
             FORMAT, LOADING, RAM, VRAM, WEIGHTS, TOTAL, SOURCE],
    "turbo": [MODEL, ("ratio", "Ускорение", "num"), ("base", "Без LoRA, с", "num"),
              ("turbo", "С LoRA, с", "num"), ("abSteps", "Шаги без / с", "num"),
              ("adapter", "Turbo LoRA", "word"), ("deltaRam", "Δ RAM, ГиБ", "num"),
              ("deltaVram", "Δ VRAM, ГиБ", "num"), SOURCE],
}


def h(value):
    return escape(str(value), quote=True)


def number(value, places=2):
    return (
        f"{value:,.{places}f}".rstrip("0").rstrip(".")
        if places else f"{value:,.0f}"
    ).replace(",", "\u202f").replace(".", ",")


def dated(value):
    return date.fromisoformat(value).strftime("%d.%m.%Y")


def validation(data):
    ids = set()
    runs = {}
    for run in data["runs"]:
        run_id = run["id"]
        assert re.fullmatch(r"[a-z0-9-]+", run_id) and run_id not in ids, run_id
        ids.add(run_id)
        runs[run_id] = run
        model = data["models"][run["model"]]
        assert run.get("status", model["status"]) in STATUS, run_id
        assert run["category"] in {"generation", "editing", "text"}, run_id
        assert run["sources"], run_id
        for source in run["sources"] + model.get("sources", []):
            assert source in data["sources"], source
        assert date.fromisoformat(run["date"]) <= date.fromisoformat(data["asOf"]), run_id
        for key in ("warm", "first", "single", "load", "tps", "ttft", "ramPeak", "vramPeak"):
            if key in run:
                assert math.isfinite(run[key]) and run[key] >= 0, (run_id, key)
        if run["category"] != "text":
            assert run["mode"] in MODE and run["steps"] > 0, run_id
        assert not ("warm" in run and "single" in run), run_id
        if run.get("mode") == "lora":
            assert run.get("adapter"), run_id
        if "ramPeak" in run:
            assert run.get("ramScope"), run_id
        if "vramPeak" in run:
            assert run.get("vramScope"), run_id

    for pair in data["comparisons"]:
        assert re.fullmatch(r"[a-z0-9-]+", pair["id"]) and pair["id"] not in ids
        ids.add(pair["id"])
        base, turbo = (runs[pair[key]] for key in ("base", "turbo"))
        for key in ("model", "category", "resolution", "ramInstalled"):
            assert base[key] == turbo[key], (pair["id"], key)
        assert base["mode"] == "base" and turbo["mode"] == "lora", pair["id"]
        assert base["warm"] > 0 and turbo["warm"] > 0, pair["id"]
    return runs


def secondary(copy):
    return f'<small>{h(copy)}</small>' if copy else ""


def measured(value, sub=None, prefix="", suffix="", places=2):
    content = MISSING if value is None else h(f"{prefix}{number(value, places)}{suffix}")
    return (content + secondary(sub), "" if value is None else str(value))


def chip(value, kind):
    return f'<span class="chip chip-{h(kind)}">{h(value)}</span>'


def description(label, value):
    return f"<div><dt>{h(label)}</dt><dd>{h(value)}</dd></div>"


def source_list(keys, sources):
    cards = []
    for key in dict.fromkeys(keys):
        source = sources[key]
        if source.get("url"):
            title = f'<a href="{h(source["url"])}" target="_blank" rel="noopener">{h(source["title"])} ↗</a>'
        else:
            title = f'<strong>{h(source["title"])}</strong>'
        file = f'<code>{h(source["file"])}</code>' if source.get("file") else ""
        cards.append(f'<li>{title}{file}<p>{h(source["note"])}</p></li>')
    return f'<ul class="source-list">{"".join(cards)}</ul>'


def sizes(run, model):
    weights = model.get("weights")
    parts = model.get("parts")
    if weights is None or parts is None:
        return weights, None
    sizes_by_part = {part: amount for part, amount in parts + run.get("extraParts", [])}
    total = None if None in sizes_by_part.values() else weights + sum(sizes_by_part.values())
    return weights, total


def model_cell(row_id, model, variant):
    title = f'<strong>{h(model)}</strong>{secondary(variant)}'
    details_id = f"detail-{row_id}"
    return (
        f'<button class="model-toggle" type="button" aria-expanded="false" aria-controls="{details_id}">'
        f'<span>{title}</span><span class="chevron" aria-hidden="true"></span></button>'
    )


def memory(run, kind):
    observed = run.get(f"{kind}Snapshot")
    scope = run.get(f"{kind}Scope")
    sub = scope if scope else None
    if observed is not None and scope is None:
        tag = "снимок" if kind == "ram" else "после загрузки"
        sub = f"{number(observed)} · {tag}"
    if kind == "vram" and scope is None:
        if "vramFreeLoaded" in run:
            sub = f"Свободно {number(run['vramFreeLoaded'], 0)} МиБ"
        elif "vramReported" in run:
            sub = run["vramReported"]
    return measured(run.get(f"{kind}Peak"), sub)


def source_cell(status, day):
    return chip(STATUS[status], status) + secondary(dated(day))


def render_run(run, data):
    model = data["models"][run["model"]]
    row_id = run["id"]
    status = run.get("status", model["status"])
    weights, total = sizes(run, model)
    approx_size = "≈" if model.get("approxSize") or run.get("approxKit") else ""
    approx_time = "≈" if run.get("approxTime") else ""
    loading = f"Кадр целиком · {number(run['first'])} с" if "first" in run else run.get("loadStage")
    cols = {
        "model": (model_cell(row_id, model["name"], run["variant"]), model["name"]),
        "format": (h(model["format"]), model["format"]),
        "source": (source_cell(status, run["date"]), run["date"]),
        "loading": measured(run.get("load"), loading, prefix=approx_time),
        "ram": memory(run, "ram"),
        "vram": memory(run, "vram"),
        "weights": measured(None if weights is None else weights / GIB,
                            model.get("reportedWeight"), prefix=approx_size),
        "total": measured(None if total is None else total / GIB, prefix=approx_size),
    }
    details = [
        description("Дата замера", dated(run["date"])),
        description("Железо", f"RTX 5070 Ti · i7-14700KF · {run['ramInstalled']} ГБ RAM"),
    ]
    if run["category"] == "text":
        tokens = run["promptTokens"]
        token_range = tokens if isinstance(tokens, list) else [tokens]
        display_tokens = "–".join(number(token, 0) for token in token_range)
        ttft_range = run.get("ttftRange")
        ttft = measured(run.get("ttft"), places=3)
        if ttft_range:
            ttft = ("–".join(number(sec, 3) for sec in ttft_range), str(sum(ttft_range) / 2))
        cols.update({
            "tps": measured(run.get("tps"), prefix=approx_time),
            "ttft": ttft,
            "prompt": (h(display_tokens), str(token_range[0])),
            "engine": (h(run["engine"]), run["engine"]),
        })
        details.append(description("Среда", run["engine"]))
    else:
        mode = run["mode"]
        strength = f" · сила {number(run['strength'])}" if "strength" in run else ""
        single = MISSING
        if "single" in run:
            single = h(f"{approx_time}{number(run['single'])}") + secondary("отдельный прогон")
        warm = measured(run.get("warm"))
        if "single" in run:
            warm = (single, str(run["single"]))
        cols.update({
            "warm": warm,
            "mode": (chip(MODE[mode], mode) + secondary(run.get("adapter", "") + strength),
                     MODE[mode]),
            "resolution": (h(run["resolution"]), run["resolution"]) if "resolution" in run else (MISSING, ""),
            "steps": measured(run["steps"], f"CFG {number(run['cfg'])}" if "cfg" in run else ""),
            "task": (h(run.get("task", "")), run.get("task", "")),
            "refs": measured(run.get("references")),
        })
        details.append(description("Среда", "ComfyUI"))
    if "count" in run:
        details.append(description("Запросов", run["count"]))
    if "samples" in run:
        details.append(description(
            "Записанные проходы", " / ".join(number(value, 3) for value in run["samples"]) + " с"
        ))
    for kind, title in (("ram", "RAM"), ("vram", "VRAM")):
        if f"{kind}Snapshot" in run:
            details.append(description(f"{title} · {run[f'{kind}SnapshotLabel']}",
                                       number(run[f"{kind}Snapshot"]) + " ГиБ"))
    if "vramFreeLoaded" in run:
        details.append(description("Свободная VRAM после загрузки",
                                   number(run["vramFreeLoaded"], 0) + " МиБ по журналу Strata"))
    if model.get("parts") or run.get("extraParts"):
        parts = model.get("parts", []) + run.get("extraParts", [])
        details.append(description("Дополнительные веса", " · ".join(
            f"{name} ({number(size / GIB)} ГиБ)" if size is not None else name for name, size in parts
        )))
    detail_html = (
        f'<dl class="details-facts">{"".join(details)}</dl><p>{h(run["note"])}</p>'
        f'{source_list(run["sources"] + model.get("sources", []), data["sources"])}'
    )
    search = " ".join([model["name"], model["format"], run["variant"], row_id,
                       MODE.get(run.get("mode"), ""), run.get("adapter", "")])
    return render_rows(run["category"], run, cols, status, run.get("mode", ""), search, detail_html)


def render_pair(pair, by_id, data):
    base, turbo = (by_id[pair[key]] for key in ("base", "turbo"))
    model = data["models"][base["model"]]
    status = model["status"]
    ratio = base["warm"] / turbo["warm"]
    strength = f"сила {number(turbo['strength'])}" if "strength" in turbo else None

    def delta(kind):
        field = f"{kind}Peak"
        scope = f"{kind}Scope"
        if field not in base or field not in turbo or base.get(scope) != turbo.get(scope):
            return measured(None)
        change = turbo[field] - base[field]
        return measured(change, prefix="+" if change > 0 else "")

    cols = {
        "model": (model_cell(pair["id"], model["name"], pair["label"]), model["name"]),
        "ratio": (f'<span class="ratio">{number(ratio, 1)}×</span>', str(ratio)),
        "base": measured(base["warm"]),
        "turbo": measured(turbo["warm"]),
        "abSteps": (f"{base['steps']} / {turbo['steps']}", str(base["steps"])),
        "adapter": (h(turbo["adapter"]) + secondary(strength), turbo["adapter"]),
        "deltaRam": delta("ram"),
        "deltaVram": delta("vram"),
        "source": (source_cell(status, turbo["date"]), turbo["date"]),
    }
    details = "".join([
        description("Кадр", base["resolution"]),
        description("Железо", f"RTX 5070 Ti · i7-14700KF · {base['ramInstalled']} ГБ RAM"),
        description("Покрытие", pair["coverage"]),
        description("Формула", "время без LoRA ÷ время с LoRA"),
    ])
    detail_html = (
        f'<dl class="details-facts">{details}</dl><p>{h(pair["note"])}</p>'
        f'{source_list(base["sources"] + turbo["sources"] + model.get("sources", []), data["sources"])}'
    )
    return render_rows("turbo", pair, cols, status, "lora",
                       f"{model['name']} {pair['label']} {turbo['adapter']}", detail_html)


def render_rows(section, row, cells, status, mode, search, detail_html):
    row_id = row["id"]
    columns = COLUMNS[section]
    rendered_cells = []
    for key, label, kind in columns:
        value, sort_value = cells[key]
        attr = f'class="col-{key} {kind}" data-value="{h(sort_value)}" data-label="{h(label)}"'
        if key == "model":
            rendered_cells.append(f'<th scope="row" {attr}>{value}</th>')
        else:
            rendered_cells.append(f"<td {attr}>{value}</td>")
    return (
        f'<tr class="record" id="{row_id}" data-status="{status}" data-mode="{mode}" data-search="{h(search)}">'
        + "".join(rendered_cells)
        + f'</tr><tr class="detail" id="detail-{row_id}" hidden>'
        f'<td colspan="{len(columns)}"><div class="detail-content">{detail_html}</div></td></tr>'
    )


def table(section, rows):
    header = "".join(
        f'<th scope="col" class="col-{key} {kind}" data-kind="{kind}">'
        f'<button type="button" class="sort-button" data-column="{key}">{h(label)}</button></th>'
        for key, label, kind in COLUMNS[section]
    )
    return (
        f'<section class="table-panel" id="{section}" aria-label="{SECTIONS[section]}">'
        f'<div class="table-scroll" role="region" aria-label="{SECTIONS[section]}" tabindex="0">'
        f'<table><caption class="sr-only">{SECTIONS[section]}</caption><thead><tr>{header}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></section>'
    )


def hero_bars(runs):
    chart_ids = (("moss-wide-50", "Без LoRA"), ("moss-wide-8", "DMD 8-step"),
                 ("moss-wide-4", "Turbo 4-step"))
    bars = []
    for run_id, label in chart_ids:
        run = runs[run_id]
        width = 100 * run["warm"] / 24
        bars.append(
            f'<div class="chart-row {run["mode"]}">'
            f'<span class="chart-label">{label}<small>{run["steps"]} {"шага" if run["steps"] == 4 else "шагов"}</small></span>'
            f'<span class="chart-track" aria-hidden="true"><span style="width:{width:.4f}%"></span></span>'
            f'<span class="chart-number">{number(run["warm"])}<small> с</small></span></div>'
        )
    return "".join(bars)


def build(data):
    run_by_id = validation(data)
    grouped = {section: [] for section in SECTIONS}
    for run in data["runs"]:
        grouped[run["category"]].append(render_run(run, data))
    for pair in data["comparisons"]:
        grouped["turbo"].append(render_pair(pair, run_by_id, data))

    variants = len(data["runs"])
    archive = sum(
        run.get("status", data["models"][run["model"]]["status"]) == "archive" for run in data["runs"]
    )
    nav = "".join(
        f'<a class="tab" href="#{section}" data-tab="{section}">{label}'
        f'<span>{len(grouped[section])}</span></a>'
        for section, label in SECTIONS.items()
    )
    substitutions = {
        "css": (ROOT / "src/style.css").read_text(encoding="utf-8"),
        "js": (ROOT / "src/app.js").read_text(encoding="utf-8"),
        "date": f'<time datetime="{data["asOf"]}">{dated(data["asOf"])}</time>',
        "bars": hero_bars(run_by_id),
        "ratio": number(run_by_id["moss-wide-50"]["warm"] / run_by_id["moss-wide-4"]["warm"], 1) + "×",
        "variants": str(variants),
        "archive": str(archive),
        "pairs": str(len(data["comparisons"])),
        "nav": nav,
        "tables": "".join(table(section, rows) for section, rows in grouped.items()),
    }
    template = (ROOT / "src/page.template").read_text(encoding="utf-8")
    return re.sub(r"\{\{([a-z]+)\}\}", lambda match: substitutions[match.group(1)], template)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify index.html matches the source")
    args = parser.parse_args()
    data = json.loads((ROOT / "benchmarks.json").read_text(encoding="utf-8"))
    html = build(data)
    target = ROOT / "index.html"
    if args.check:
        if not target.exists() or target.read_bytes() != html.encode("utf-8"):
            raise SystemExit("index.html is out of date. Run python build.py.")
    else:
        target.write_text(html, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
