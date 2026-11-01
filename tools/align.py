"""Ставит время строкам песни по словам Whisper.

  python3 tools/align.py lyrics.txt result.json "Название" > songs/<slug>/song.json

lyrics.txt — точный текст, строка песни = строка файла. Разметка:
  [Verse 1] / [Chorus] / [Bridge]  — начало части, подписывается над строкой
  [Whistle] и другие [...]          — ремарка без слов («свист»), время ставится между соседями
  (Крюк)                            — кто поёт следующие строки
  пустая строка                     — просто отступ
result.json — выход ~/projects/transcribe (word_timestamps=True), лучше по вокальной дорожке.
Строки, у которых первое слово не нашлось, получают "unsure": true — их проверить на слух
(на странице с ?edit — кнопка «поставить сюда»).
"""
import difflib, json, re, sys

PARTS = {"verse": "Куплет", "chorus": "Припев", "bridge": "Бридж", "intro": "Вступление",
         "outro": "Концовка", "pre-chorus": "Перед припевом"}
NOTES = {"whistle": "свист"}


def tokens(s):
    """Слова без знаков; «тик-так» → «тик», «так» — Whisper режет по дефису."""
    return re.findall(r"\w+", s.lower().replace("ё", "е"))


def parse(path):
    lines, part, who, gap = [], None, None, False
    for raw in open(path, encoding="utf-8"):
        text = raw.strip()
        if not text:
            gap = bool(lines)
            continue
        if m := re.fullmatch(r"\[(.+?)\]", text):
            name, *num = m.group(1).split()
            key = name.lower()
            if key in PARTS:
                part = " ".join([PARTS[key], *num])
                who = None
            else:
                lines.append({"text": NOTES.get(key, m.group(1).lower()), "note": True})
            continue
        if m := re.fullmatch(r"\((.+?)\)", text):
            who = m.group(1)
            continue
        line = {"text": text}
        if part:
            line["part"], part = part, None
        elif gap:
            line["gap"] = True
        if who:
            line["who"] = who
        lines.append(line)
        gap = False
    return lines


def main(lyrics_path, whisper_path, title):
    lines = parse(lyrics_path)

    heard = [(tok, w["start"])
             for seg in json.load(open(whisper_path, encoding="utf-8")) for w in seg["words"]
             for tok in tokens(w["w"])]

    sung, owner = [], []  # слова текста и номер строки каждого слова
    for i, l in enumerate(lines):
        if l.get("note"):
            continue
        for tok in tokens(l["text"]):
            sung.append(tok)
            owner.append(i)

    # сопоставление слово-в-слово; первое найденное слово строки даёт её время
    hit = {}
    sm = difflib.SequenceMatcher(None, sung, [h[0] for h in heard], autojunk=False)
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            hit[a + k] = heard[b + k][1]

    first = {}
    for k, i in enumerate(owner):
        first.setdefault(i, k)
    for i, l in enumerate(lines):
        k0 = first.get(i)
        if k0 is not None and k0 in hit:
            l["t"] = hit[k0]
            continue
        l["unsure"] = True
        ks = [k for k, o in enumerate(owner) if o == i and k in hit]
        l["t"] = hit[ks[0]] if ks else None

    # строки совсем без совпадений — между соседями, если порядок позволяет
    for i, l in enumerate(lines):
        if l["t"] is None:
            prev = next((x["t"] for x in reversed(lines[:i]) if x["t"] is not None), None)
            nxt = next((x["t"] for x in lines[i + 1:] if x["t"] is not None), None)
            if prev is not None and nxt is not None:
                l["t"] = round((prev + nxt) / 2, 1)
    for l in lines:
        if l["t"] is not None:
            l["t"] = round(l["t"], 1)

    json.dump({"title": title, "lines": lines}, sys.stdout, ensure_ascii=False, indent=1)
    print()
    bad = [l for l in lines if l.get("unsure") and not l.get("note")]
    print(f"строк: {len(lines)}, проверить: {len(bad)}", file=sys.stderr)


if __name__ == "__main__":
    main(*sys.argv[1:4])
