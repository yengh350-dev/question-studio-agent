"""Formats shared by the original classroom task sets."""
def task(stem, answer, rubric, points=4, kind="short", lines=2):
    return dict(kind=kind, stem=stem, answer=str(answer), rubric=rubric, points=points, lines=lines)


def choice(rng, stem, correct, others, points=3):
    values = [str(value) for value in [correct, *others]]
    if len(values) != len(set(values)):
        raise ValueError(f"选项重复：{stem}")
    rng.shuffle(values)
    letter = "ABCD"[values.index(str(correct))]
    item = task(stem, letter, f"选 {letter}（{correct}）得 {points} 分。", points, "choice", 0)
    item["options"] = values
    return item


def section(title, instruction, items, stimulus=None):
    result = dict(title=title, instruction=instruction, items=items)
    if stimulus:
        result["stimulus"] = stimulus
    return result


def passage(title, text):
    return dict(type="passage", title=title, text=text)


def table(title, headers, rows):
    return dict(type="table", title=title, headers=headers, rows=[[str(x) for x in row] for row in rows])
