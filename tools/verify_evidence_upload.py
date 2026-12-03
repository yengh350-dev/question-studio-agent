"""Independently check the bundled upload lesson and strict draft evidence."""

from collections import Counter
from decimal import Decimal
from operator import ge, le
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine import generate
from evidence import material_index
from materials import source_points
from store import Store


def main():
    lesson = ROOT / "data" / "数字档案质检实训.md"
    with TemporaryDirectory(prefix="question-evidence-") as directory:
        store = Store(Path(directory) / "evidence.sqlite3")
        material = store.import_material(lesson.name, lesson.read_bytes())
        report = material_index(material)
        assert report["point_count"] == 17
        assert report["supported"] == report["claim_count"] == 12
        assert report["unique_claims"] == 11
        assert report["claim_types"] == {"threshold": 5, "definition": 2, "condition": 3, "sequence": 2}
        actual_pending = {item["label"] for item in report["items"] if item["claims"] == 0}
        assert actual_pending == {"实务讨论", "暂定比例", "多重界限", "例外与否定", "数值与单位"}
        assert {item["label"] for item in report["items"] if item["repeated"]} == {"页面采样量", "样本重申"}

        chapters = [chapter["id"] for chapter in material["chapters"]]
        points = source_points(material, chapters)
        request = {
            "chapter_ids": chapters, "count": 11, "mode": "local", "evidence_policy": "strict",
            "types": {"single": 3, "multiple": 3, "judge": 3, "brief": 2},
            "difficulty": {"easy": 3, "medium": 4, "hard": 4},
        }
        batch = generate(material, request)
        assert batch == generate(material, request)
        assert Counter(item["type"] for item in batch) == request["types"]
        assert Counter(item["difficulty"] for item in batch) == request["difficulty"]
        assert len({item["evidence"]["canonical_hash"] for item in batch}) == 11
        thresholds = {
            "页面采样量": (12, "页", ge), "缓存大小": (8, "GB", le),
            "等候时限": (25, "分钟", le), "双人抽查": (2, "人", ge),
        }
        for item in batch:
            proof = item["evidence"]
            point = points[item["point_id"]]
            source = point["quote"]
            assert proof["basis"] == "derived"
            assert proof["spans"][0]["text"] == item["quote"]
            for span in proof["spans"]:
                assert source[span["start"]:span["end"]] == span["text"]
            if point["label"] in thresholds:
                boundary, unit, comparison = thresholds[point["label"]]
                assert proof["checks"]
                for check in proof["checks"]:
                    text = check["case"]
                    assert text.endswith(unit)
                    reading = Decimal(text.removesuffix(unit))
                    assert check["matches"] == comparison(reading, boundary)

        before = store.questions(material_id=material["id"])
        store.create_questions(material, batch, preview=True)
        assert store.questions(material_id=material["id"]) == before
        pending = next(item for item in report["items"] if item["label"] == "暂定比例")
        pending_request = {
            "chapter_ids": [pending["chapter_id"]], "count": 1, "mode": "local",
            "types": {"single": 1}, "difficulty": {"hard": 1},
            "point_counts": {pending["id"]: 1},
        }
        fallback = generate(material, {**pending_request, "evidence_policy": "balanced"})
        assert fallback[0]["evidence"]["basis"] == "passage"
        try:
            generate(material, {**pending_request, "evidence_policy": "strict"})
        except ValueError:
            pass
        else:
            raise AssertionError("Strict generation accepted a tentative threshold")
        assert store.questions(material_id=material["id"]) == before
    print("PASS: 17 upload passages, 11 distinct explicit claims, five unsupported passages and 11 exact-span drafts.")


if __name__ == "__main__":
    main()
