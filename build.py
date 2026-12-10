"""Build the offline dashboard from the checked-in benchmark records."""

import argparse
import json
import math
import re
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from functools import partial
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GIB = 1024 ** 3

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
    ("mode", "Режим", "word"),
    ("resolution", "Размер кадра", "word"),
    ("steps", "Шаги", "num"),
]
COLUMNS = {
    "generation": [MODEL, ("warm", "Кадр, с", "num"), *IMAGE_COLUMNS, FORMAT,
                   LOADING, RAM, VRAM, WEIGHTS, TOTAL, SOURCE],
    "editing": [MODEL, ("warm", "Правка, с", "num"), *IMAGE_COLUMNS,
                ("task", "Тип правки", "word"), ("refs", "Реф.", "num"), FORMAT,
                LOADING, RAM, VRAM, WEIGHTS, TOTAL, SOURCE],
    "text": [MODEL, ("tps", "Ток/с", "num"), ("ttft", "TTFT, с", "num"), LOADING,
             ("prompt", "Токенов на входе", "num"), ("engine", "Движок", "word"),
             FORMAT, RAM, VRAM, WEIGHTS, TOTAL, SOURCE],
    "turbo": [MODEL, ("ratio", "Ускорение", "num"), ("base", "Без LoRA, с", "num"),
              ("turbo", "С LoRA, с", "num"), ("abSteps", "Шаги без / с", "num"),
              ("adapter", "Turbo LoRA", "word"), ("deltaRam", "Δ RAM, ГиБ", "num"),
              ("deltaVram", "Δ VRAM, ГиБ", "num"), SOURCE],
}


def h(value):
    return escape(str(value), quote=True)


class Locale:
    def __init__(self, language, terms=None):
        self.language = language
        self.terms = terms

    def __call__(self, phrase):
        return phrase if self.terms is None else self.terms[phrase]

    def number(self, value, places=2):
        result = f"{value:,.{places}f}"
        if places:
            result = result.rstrip("0").rstrip(".")
        return result if self.language == "en" else result.replace(",", "\u202f").replace(".", ",")

    def date(self, value):
        return value if self.language == "en" else date.fromisoformat(value).strftime("%d.%m.%Y")

    def missing(self):
        return f'<span class="dash" aria-label="{h(self("Нет замера"))}">—</span>'


def translated_records(data, translations):
    result = deepcopy(data)
    for section in ("sources", "models", "runs", "comparisons"):
        records = result[section]
        if isinstance(records, list):
            records = {record["id"]: record for record in records}
        for key, fields in translations.get(section, {}).items():
            for field, value in fields.items():
                assert isinstance(records[key][field], str) and isinstance(value, str), (key, field)
                records[key][field] = value
    return result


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
        for key in ("warm", "first", "single", "load", "modeSwitch", "tps", "ttft", "ramPeak", "vramPeak"):
            if key in run:
                assert math.isfinite(run[key]) and run[key] >= 0, (run_id, key)
        for phase in run.get("loadPhases", []):
            assert phase["label"] and math.isfinite(phase["seconds"]) and phase["seconds"] > 0, run_id
        if run["category"] != "text":
            assert run["mode"] in MODE and run["steps"] > 0, run_id
        assert sum(key in run for key in ("warm", "single", "timeRange")) <= 1, run_id
        if "timeRange" in run:
            lo, hi = run["timeRange"]
            assert 0 < lo <= hi, run_id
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


def measured(locale, value, sub=None, prefix="", suffix="", places=2):
    content = locale.missing() if value is None else h(f"{prefix}{locale.number(value, places)}{suffix}")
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


def memory(run, kind, locale):
    observed = run.get(f"{kind}Snapshot")
    scope = run.get(f"{kind}Scope")
    sub = scope
    if observed is not None and scope is None:
        tag = locale("снимок") if kind == "ram" else locale("после загрузки")
        sub = f"{locale.number(observed)} · {tag}"
    if kind == "vram" and scope is None:
        if "vramFreeLoaded" in run:
            sub = locale("Свободно {size} МиБ").format(size=locale.number(run["vramFreeLoaded"], 0))
        elif "vramReported" in run:
            sub = run["vramReported"]
    return measured(locale, run.get(f"{kind}Peak"), sub)


def source_cell(status, day, locale):
    return chip(locale(STATUS[status]), status) + secondary(locale.date(day))


def model_load(run, locale):
    phases = []
    for phase in run.get("loadPhases", []):
        prefix = "≈" if phase.get("approx") else ""
        value = f"{prefix}{locale.number(phase['seconds'])}"
        phases.append(f'<span class="load-phase">{h(value)}{secondary(locale(phase["label"]))}</span>')

    if "load" in run:
        prefix = "≈" if run.get("approxTime") else ""
        cell, sort_value = measured(locale, run["load"], locale("До готовности"), prefix=prefix)
        return cell + "".join(phases), sort_value
    if phases:
        return "".join(phases), ""
    return locale.missing(), ""


def render_run(run, data, locale):
    number = locale.number
    measure = partial(measured, locale)
    model = data["models"][run["model"]]
    row_id = run["id"]
    status = run.get("status", model["status"])
    weights, total = sizes(run, model)
    approx_size = "≈" if model.get("approxSize") or run.get("approxKit") else ""
    approx_time = "≈" if run.get("approxTime") else ""
    cols = {
        "model": (model_cell(row_id, model["name"], run["variant"]), model["name"]),
        "format": (h(model["format"]), model["format"]),
        "source": (source_cell(status, run["date"], locale), run["date"]),
        "loading": model_load(run, locale),
        "ram": memory(run, "ram", locale),
        "vram": memory(run, "vram", locale),
        "weights": measure(None if weights is None else weights / GIB,
                           model.get("reportedWeight"), prefix=approx_size),
        "total": measure(None if total is None else total / GIB, prefix=approx_size),
    }
    details = [
        description(locale("Дата замера"), locale.date(run["date"])),
        description(locale("Железо"), hardware(run, locale)),
    ]
    if run["category"] == "text":
        tokens = run["promptTokens"]
        token_range = tokens if isinstance(tokens, list) else [tokens]
        display_tokens = "–".join(number(token, 0) for token in token_range)
        ttft_range = run.get("ttftRange")
        ttft = measure(run.get("ttft"), places=3)
        if ttft_range:
            ttft = ("–".join(number(sec, 3) for sec in ttft_range), str(sum(ttft_range) / 2))
        cols.update({
            "tps": measure(run.get("tps"), prefix=approx_time),
            "ttft": ttft,
            "prompt": (h(display_tokens), str(token_range[0])),
            "engine": (h(run["engine"]), run["engine"]),
        })
        details.append(description(locale("Среда"), run["engine"]))
    else:
        mode = run["mode"]
        strength = f" · {locale('сила')} {number(run['strength'])}" if "strength" in run else ""
        timing = measure(run.get("warm"), run.get("timingLabel"))
        if "timeRange" in run:
            lo, hi = run["timeRange"]
            timing = (h(f"{number(lo)}–{number(hi)}") + secondary(run["timingLabel"]), str((lo + hi) / 2))
        elif "single" in run:
            timing = measure(run["single"], run.get("timingLabel", locale("отдельный прогон")),
                             prefix=approx_time)
        if "first" in run:
            first = locale("Первый кадр · {time} с").format(time=number(run["first"]))
            timing = (timing[0] + secondary(first), timing[1])
        cols.update({
            "warm": timing,
            "mode": (chip(locale(MODE[mode]), mode) + secondary(run.get("adapter", "") + strength),
                     locale(MODE[mode])),
            "resolution": (h(run["resolution"]), run["resolution"]) if "resolution" in run else (locale.missing(), ""),
            "steps": measure(run["steps"], f"CFG {number(run['cfg'])}" if "cfg" in run else ""),
            "task": (h(run.get("task", "")), run.get("task", "")),
            "refs": measure(run.get("references")),
        })
        details.append(description(locale("Среда"), "ComfyUI"))
    if "count" in run:
        details.append(description(locale("Запросов"), run["count"]))
    if "modeSwitch" in run:
        details.append(description(locale("Смена режима до готовности API"),
                                   number(run["modeSwitch"]) + " " + locale("с")))
    if "samples" in run:
        details.append(description(
            locale("Записанные проходы"), " / ".join(number(value, 3) for value in run["samples"]) + " " + locale("с")
        ))
    for kind, title in (("ram", "RAM"), ("vram", "VRAM")):
        if f"{kind}Snapshot" in run:
            details.append(description(f"{title} · {run[f'{kind}SnapshotLabel']}",
                                       number(run[f"{kind}Snapshot"]) + " " + locale("ГиБ")))
    if "vramFreeLoaded" in run:
        details.append(description(locale("Свободная VRAM после загрузки"),
                                   number(run["vramFreeLoaded"], 0) + " " + locale("МиБ по журналу Strata")))
    if model.get("parts") or run.get("extraParts"):
        parts = model.get("parts", []) + run.get("extraParts", [])
        details.append(description(locale("Дополнительные веса"), " · ".join(
            f"{name} ({number(size / GIB)} {locale('ГиБ')})" if size is not None else
            locale(name) for name, size in parts
        )))
    detail_html = (
        f'<dl class="details-facts">{"".join(details)}</dl><p>{h(run["note"])}</p>'
        f'{source_list(run["sources"] + model.get("sources", []), data["sources"])}'
    )
    mode_search = locale(MODE[run["mode"]]) if "mode" in run else ""
    search = " ".join([model["name"], model["format"], run["variant"], row_id, mode_search, run.get("adapter", "")])
    return render_rows(run["category"], run, cols, status, run.get("mode", ""), search, detail_html, locale)


def hardware(run, locale):
    return f"RTX 5070 Ti · i7-14700KF · {run['ramInstalled']} {locale('ГБ RAM')}"


def render_pair(pair, by_id, data, locale):
    number = locale.number
    measure = partial(measured, locale)
    base, turbo = (by_id[pair[key]] for key in ("base", "turbo"))
    model = data["models"][base["model"]]
    status = model["status"]
    ratio = base["warm"] / turbo["warm"]
    strength = f"{locale('сила')} {number(turbo['strength'])}" if "strength" in turbo else None

    def delta(kind):
        field = f"{kind}Peak"
        scope = f"{kind}Scope"
        if field not in base or field not in turbo or base.get(scope) != turbo.get(scope):
            return measure(None)
        change = turbo[field] - base[field]
        return measure(change, prefix="+" if change > 0 else "")

    cols = {
        "model": (model_cell(pair["id"], model["name"], pair["label"]), model["name"]),
        "ratio": (f'<span class="ratio">{number(ratio, 1)}×</span>', str(ratio)),
        "base": measure(base["warm"]),
        "turbo": measure(turbo["warm"]),
        "abSteps": (f"{base['steps']} / {turbo['steps']}", str(base["steps"])),
        "adapter": (h(turbo["adapter"]) + secondary(strength), turbo["adapter"]),
        "deltaRam": delta("ram"),
        "deltaVram": delta("vram"),
        "source": (source_cell(status, turbo["date"], locale), turbo["date"]),
    }
    details = "".join([
        description(locale("Кадр"), base["resolution"]),
        description(locale("Железо"), hardware(base, locale)),
        description(locale("Покрытие"), pair["coverage"]),
        description(locale("Формула"), locale("время без LoRA ÷ время с LoRA")),
    ])
    detail_html = (
        f'<dl class="details-facts">{details}</dl><p>{h(pair["note"])}</p>'
        f'{source_list(base["sources"] + turbo["sources"] + model.get("sources", []), data["sources"])}'
    )
    return render_rows("turbo", pair, cols, status, "lora",
                       f"{model['name']} {pair['label']} {turbo['adapter']}", detail_html, locale)


def render_rows(section, row, cells, status, mode, search, detail_html, locale):
    row_id = row["id"]
    columns = COLUMNS[section]
    rendered_cells = []
    for key, label, kind in columns:
        value, sort_value = cells[key]
        attr = f'class="col-{key} {kind}" data-value="{h(sort_value)}" data-label="{h(locale(label))}"'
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


def table(section, rows, locale):
    header = "".join(
        f'<th scope="col" class="col-{key} {kind}" data-kind="{kind}">'
        f'<button type="button" class="sort-button" data-column="{key}">{h(locale(label))}</button></th>'
        for key, label, kind in COLUMNS[section]
    )
    title = h(locale(SECTIONS[section]))
    return (
        f'<section class="table-panel" id="{section}" aria-label="{title}">'
        f'<div class="table-scroll" role="region" aria-label="{title}" tabindex="0">'
        f'<table><caption class="sr-only">{title}</caption><thead><tr>{header}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></section>'
    )


def hero_bars(runs, locale):
    chart_ids = (("moss-wide-50", "Без LoRA"), ("moss-wide-8", "DMD 8-step"),
                 ("moss-wide-4", "Turbo 4-step"))
    bars = []
    for run_id, label in chart_ids:
        run = runs[run_id]
        width = 100 * run["warm"] / 24
        step_label = locale("{n} шага" if run["steps"] == 4 else "{n} шагов").format(n=run["steps"])
        bars.append(
            f'<div class="chart-row {run["mode"]}">'
            f'<span class="chart-label">{locale(label)}<small>{step_label}</small></span>'
            f'<span class="chart-track" aria-hidden="true"><span style="width:{width:.4f}%"></span></span>'
            f'<span class="chart-number">{locale.number(run["warm"])}<small> {locale("с")}</small></span></div>'
        )
    return "".join(bars)


@dataclass(frozen=True)
class PlotRow:
    run_id: str
    label: str
    values: tuple[float, ...]
    detail: str = ""
    accent: bool = False


def plot(title, context, rows, unit, increment, locale, *, legend=(), note="", stacked=False, places=2):
    largest = max(sum(row.values) if stacked else max(row.values) for row in rows)
    step = max(increment, math.ceil(largest / (4 * increment)) * increment)
    ceiling = 4 * step
    ticks = [locale.number(step * index, 0) for index in range(5)]
    ticks[-1] += f" {unit}"
    legend_html = "".join(
        f'<span><i class="plot-fill series-{index}" aria-hidden="true"></i>{h(label)}</span>'
        for index, label in enumerate(legend)
    )
    rows_html = []
    for row in rows:
        bars = []
        values = (sum(row.values),) if stacked else row.values
        for index, value in enumerate(values):
            parts = row.values if stacked else (value,)
            segments = "".join(
                f'<i class="plot-fill series-{part_index if stacked else index + int(row.accent)}"'
                f' style="width:{part / ceiling:.5%}"></i>'
                for part_index, part in enumerate(parts)
            )
            detail = ""
            if stacked:
                detail = ", ".join(f"{label} {locale.number(part, places)} {unit}"
                                   for label, part in zip(legend, parts))
            elif legend:
                detail = legend[index]
            total = locale.number(value, places) + ("×" if unit == "×" else "")
            spoken_detail = f'<span class="sr-only"> {h(detail)}</span>' if detail else ""
            layout = " is-stacked" if stacked else ""
            bars.append(
                f'<div class="plot-bar{layout}" title="{h(detail)}">'
                f'<span class="plot-track" aria-hidden="true">{segments}</span>'
                f'<span class="plot-value">{total}{spoken_detail}</span>'
                '</div>'
            )
        label = f'<a class="plot-row-link" href="#{row.run_id}" data-row="{row.run_id}">{h(row.label)}{secondary(row.detail)}</a>'
        rows_html.append(f'<div class="plot-row">{label}<div class="plot-bars">{"".join(bars)}</div></div>')

    axis = "".join(f"<span>{h(tick)}</span>" for tick in ticks)
    return (
        f'<figure class="plot-card"><figcaption><h3>{h(title)}</h3><p>{h(context)}</p></figcaption>'
        + (f'<div class="plot-legend">{legend_html}</div>' if legend else "")
        + f'<div class="plot-rows">{"".join(rows_html)}</div>'
        + f'<div class="plot-axis" aria-hidden="true"><span></span><div>{axis}</div></div>'
        + (f'<p class="plot-note">{h(note)}</p>' if note else "")
        + '</figure>'
    )


def chart_decks(data, runs, locale):
    def name(run_id):
        return data["models"][runs[run_id]["model"]]["name"]

    seconds = locale("с")
    gibibytes = locale("ГиБ")
    start = ["anima-old-8", "nova-28", "krea-8"]
    disk = [
        ("anima-q4-8", "Q4_K_M"), ("moss-wide-8", "INT8 + 8-step LoRA"),
        ("krea-8", "FP8"), ("h3-int8-gen", "INT8 ConvRot"),
    ]
    disk_rows = []
    for run_id, detail in disk:
        run = runs[run_id]
        base, total = sizes(run, data["models"][run["model"]])
        disk_rows.append(PlotRow(run_id, name(run_id), (base / GIB, (total - base) / GIB), detail))

    edits = [
        ("q21-edit-25", "25 шагов · CFG 1"), ("q21-edit-40-c1", "40 шагов · CFG 1"),
        ("q21-edit-40-c3", "40 шагов · CFG 3"), ("q21-edit-4", "Viggle · 4 шага"),
    ]
    flash = [
        ("flash-nov-code", "Код"), ("flash-nov-story", "Рассказ"),
        ("flash-nov-long", "Длинный контекст"),
    ]
    qwen4 = [
        ("qwen4-q5-code", "Q5 · Strata", locale("8K · без черновика")),
        ("qwen4-nvfp4-code-nodraft", "NVFP4 · Basalt", locale("8K · без черновика")),
        ("qwen4-nvfp4-code", "NVFP4 · Basalt", "8K · DFlash 2"),
        ("qwen4-nvfp4-code-256k", "NVFP4 · Basalt", "256K · DFlash 2"),
    ]
    labels = {
        "moss-4-ab": "MOSS · 4 шага", "moss-8-ab": "MOSS · 8 шагов",
        "q21-gen-ab": "Qwen 2.1 · генерация", "q21-edit-ab": "Qwen 2.1 · правки",
        "anima-ab": "Hassaku Anima · 8 шагов",
    }
    ratios = sorted(
        (PlotRow(pair["id"], locale(labels[pair["id"]]),
                 (runs[pair["base"]]["warm"] / runs[pair["turbo"]]["warm"],), accent=True)
         for pair in data["comparisons"] if pair["id"] in labels),
        key=lambda row: row.values[0], reverse=True,
    )
    decks = {
        "generation": [
            plot(locale("Первый и прогретый кадр"),
                 f"{locale('Около 1 Мп')} · {locale.date(runs[start[0]]['date'])}",
                 [PlotRow(run_id, name(run_id), (runs[run_id]["first"], runs[run_id]["warm"])) for run_id in start],
                 seconds, 2, locale, legend=(locale("Первый кадр"), locale("После прогрева")),
                 note=locale("Первый кадр включает загрузку весов и рендер.")),
            plot(locale("Размер сборки на диске"), locale("Генерация · четыре установленных сборки"),
                 disk_rows, gibibytes, 5, locale, stacked=True,
                 legend=(locale("Основные веса"), locale("Остальные файлы")),
                 note=locale("В комплект входят нужные энкодеры, VAE и LoRA.")),
        ],
        "editing": [
            plot(locale("Qwen-Image 2.1 · время правки"),
                 locale("Один набор задач и один референс · около 1 Мп"),
                 [PlotRow(run_id, locale(label), (runs[run_id]["warm"],), accent=runs[run_id]["mode"] == "lora")
                  for run_id, label in edits],
                 seconds, 5, locale, note=locale("Сравниваются прогретые прогоны. Turbo LoRA использовалась в режиме Viggle.")),
        ],
        "text": [
            plot("Qwen4-35B-A3B", locale("TypeScript · одинаковый вход, 58 токенов · медиана трёх прогонов"),
                 [PlotRow(run_id, label, (runs[run_id]["tps"],), detail) for run_id, label, detail in qwen4],
                 locale("ток/с"), 25, locale, places=0,
                 note=locale("256K — размер окна. Вход во всех четырёх строках короткий.")),
            plot("Qwen3.8-Flash-Next IQ3_S",
                 locale("Скорость декода в трёх задачах · по 384 выходных токена"),
                 [PlotRow(run_id, locale(label), (runs[run_id]["tps"],),
                          locale("{n} токенов на входе").format(n=locale.number(runs[run_id]["promptTokens"], 0)))
                  for run_id, label in flash],
                 locale("ток/с"), 5, locale),
            plot("Inkling 2 Mini SQ-10", locale("Пиковая память при коротком и длинном входе"),
                 [PlotRow(run_id, locale("{n} токенов").format(n=locale.number(runs[run_id]["promptTokens"], 0)),
                          (runs[run_id]["ramPeak"], runs[run_id]["vramPeak"]))
                  for run_id in ("inkling-short", "inkling-long")],
                 gibibytes, 1, locale, legend=(locale("RAM"), locale("VRAM")),
                 note=locale("RAM процесса, VRAM сверх фона карты.")),
        ],
        "turbo": [
            plot(locale("Во сколько раз быстрее с Turbo LoRA"),
                 locale("Для каждой пары свой контроль без LoRA"),
                 ratios, "×", 1, locale, places=1,
                 note=locale("Каждая полоса сравнивает два пресета одной модели. Шаги, CFG и сэмплер могут различаться.")),
        ],
    }
    return "".join(
        f'<div class="plot-deck" data-plots="{section}">{"".join(cards)}</div>'
        for section, cards in decks.items()
    )


def build(data, locale):
    run_by_id = validation(data)
    grouped = {section: [] for section in SECTIONS}
    for run in data["runs"]:
        grouped[run["category"]].append(render_run(run, data, locale))
    for pair in data["comparisons"]:
        grouped["turbo"].append(render_pair(pair, run_by_id, data, locale))

    variants = len(data["runs"])
    archive = sum(
        run.get("status", data["models"][run["model"]]["status"]) == "archive" for run in data["runs"]
    )
    nav = "".join(
        f'<a class="tab" href="#{section}" data-tab="{section}">{h(locale(label))}'
        f'<span>{len(grouped[section])}</span></a>'
        for section, label in SECTIONS.items()
    )
    substitutions = {
        "css": (ROOT / "src/style.css").read_text(encoding="utf-8"),
        "js": (ROOT / "src/app.js").read_text(encoding="utf-8"),
        "lang": locale.language,
        "otherfile": "index.en.html" if locale.language == "ru" else "index.html",
        "otherlang": "en" if locale.language == "ru" else "ru",
        "otherlabel": "English" if locale.language == "ru" else "Русский",
        "date": f'<time datetime="{data["asOf"]}">{locale.date(data["asOf"])}</time>',
        "bars": hero_bars(run_by_id, locale),
        "ratio": locale.number(run_by_id["moss-wide-50"]["warm"] / run_by_id["moss-wide-4"]["warm"], 1) + "×",
        "mossrange": "–".join(locale.number(value) for value in run_by_id["moss-8-working"]["timeRange"]),
        "variants": str(variants),
        "archive": str(archive),
        "pairs": str(len(data["comparisons"])),
        "nav": nav,
        "plots": chart_decks(data, run_by_id, locale),
        "tables": "".join(table(section, rows, locale) for section, rows in grouped.items()),
    }
    template = (ROOT / "src/page.template").read_text(encoding="utf-8")
    template = re.sub(r"\[\[([^\]]+)\]\]", lambda match: h(locale(match.group(1))), template)
    return re.sub(r"\{\{([a-z]+)\}\}", lambda match: substitutions[match.group(1)], template)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify both HTML files match the source")
    args = parser.parse_args()
    data = json.loads((ROOT / "benchmarks.json").read_text(encoding="utf-8"))
    en = json.loads((ROOT / "src/en.json").read_text(encoding="utf-8"))
    reports = [
        ("index.html", build(data, Locale("ru"))),
        ("index.en.html", build(translated_records(data, en), Locale("en", en["terms"]))),
    ]
    for name, html in reports:
        target = ROOT / name
        if args.check:
            if not target.exists() or target.read_bytes() != html.encode("utf-8"):
                raise SystemExit(f"{name} is out of date. Run python build.py.")
        else:
            target.write_text(html, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
